import math
from datetime import datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.constants import (
    BLOOD_COMPONENTS,
    BLOOD_GROUPS,
    ROLE_BLOOD_BANK,
    ROLE_HOSPITAL,
    ROLE_NGO,
)
from app.database import get_db
from app.models.coordination import BloodAvailability, BloodRequest, BloodRequestResponse
from app.models.organization import Organization
from app.security import get_current_organization
from app.services.audit_service import record_audit_event
from app.services.notification_service import notify_organization

router = APIRouter(prefix="/api/blood-bank", tags=["Blood bank coordination"])


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.asin(math.sqrt(a)), 1)


def compute_freshness(record: BloodAvailability, org: Organization | None) -> str:
    if record.is_synthetic:
        return "SYNTHETIC_DEMO"
    if record.source_label == "NGO_LEAD_UNVERIFIED":
        return "NGO_LEAD_UNVERIFIED"
    if org is None or not org.is_verified or org.role != ROLE_BLOOD_BANK:
        return "UNVERIFIED"
    updated = record.last_updated_at or record.created_at
    if updated is None:
        return "STALE"
    age_hours = (_now() - updated.replace(tzinfo=None)).total_seconds() / 3600.0
    if age_hours <= 6:
        return "LIVE"
    if age_hours <= 24:
        return "RECENTLY_UPDATED"
    return "STALE"


class BloodAvailabilityUpsert(BaseModel):
    blood_group: Literal["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"]
    component_type: Literal[
        "WHOLE_BLOOD",
        "PACKED_RED_CELLS",
        "FRESH_FROZEN_PLASMA",
        "PLATELETS",
        "CRYOPRECIPITATE",
    ]
    available_units: int = Field(ge=0, le=100000)
    location: Optional[str] = Field(default=None, max_length=150)
    city: Optional[str] = Field(default=None, max_length=100)
    notes: Optional[str] = Field(default=None, max_length=500)


class BloodRequestCreate(BaseModel):
    blood_group: Literal["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"]
    component_type: Literal[
        "WHOLE_BLOOD",
        "PACKED_RED_CELLS",
        "FRESH_FROZEN_PLASMA",
        "PLATELETS",
        "CRYOPRECIPITATE",
    ]
    required_units: int = Field(gt=0, le=1000)
    urgency: Literal["LOW", "NORMAL", "HIGH", "CRITICAL"] = "HIGH"
    required_by: Optional[datetime] = None
    location: Optional[str] = Field(default=None, max_length=150)
    city: Optional[str] = Field(default=None, max_length=100)
    contact_name: Optional[str] = Field(default=None, max_length=120)
    contact_phone: Optional[str] = Field(default=None, max_length=30)
    notes: Optional[str] = Field(default=None, max_length=1000)


class BloodRequestRespondPayload(BaseModel):
    response_status: Literal["CAN_SUPPLY", "PARTIAL", "UNAVAILABLE"]
    offered_units: int = Field(default=0, ge=0, le=1000)
    contact_name: Optional[str] = Field(default=None, max_length=120)
    contact_phone: Optional[str] = Field(default=None, max_length=30)
    notes: Optional[str] = Field(default=None, max_length=500)


class BloodRequestStatusUpdate(BaseModel):
    status: Literal["OPEN", "RESPONDED", "FULFILLED", "CANCELLED"]


@router.get("/reference")
def get_blood_bank_reference():
    return {
        "blood_groups": list(BLOOD_GROUPS),
        "components": list(BLOOD_COMPONENTS),
        "safety_notice": (
            "MedConnect lists facility-reported availability only. It does NOT "
            "determine blood compatibility, approve transfusions, or authorize "
            "blood release. Qualified medical and blood-bank professionals must "
            "perform cross-matching and follow regulatory procedures."
        ),
        "official_portal": {
            "name": "e-RaktKosh (MoHFW / Government of India)",
            "url": "https://eraktkosh.mohfw.gov.in/",
            "integration_note": (
                "No unauthorized scraping is performed. Official integration "
                "requires permitted government API access and institutional authorization."
            ),
        },
    }


@router.post("/availability", status_code=201)
def upsert_blood_availability(
    payload: BloodAvailabilityUpsert,
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    """STRICT RBAC: Only VERIFIED BLOOD_BANK organizations can publish confirmed blood stock."""
    if organization.role != ROLE_BLOOD_BANK:
        raise HTTPException(
            status_code=403,
            detail="Only verified blood banks can publish or modify confirmed blood availability.",
        )
    if not organization.is_verified or not organization.is_active:
        raise HTTPException(
            status_code=403,
            detail="Blood-bank verification is required before publishing confirmed stock availability.",
        )

    existing = db.query(BloodAvailability).filter(
        BloodAvailability.organization_id == organization.id,
        BloodAvailability.blood_group == payload.blood_group,
        BloodAvailability.component_type == payload.component_type,
        BloodAvailability.is_synthetic.is_(False),
        BloodAvailability.source_label == "ORGANIZATION_ENTRY",
    ).first()

    now = _now()
    if existing:
        existing.available_units = payload.available_units
        existing.location = payload.location or organization.location
        existing.city = payload.city or organization.city
        existing.state = organization.state
        existing.notes = payload.notes
        existing.last_updated_at = now
        record = existing
    else:
        record = BloodAvailability(
            organization_id=organization.id,
            blood_group=payload.blood_group,
            component_type=payload.component_type,
            available_units=payload.available_units,
            location=payload.location or organization.location,
            city=payload.city or organization.city,
            state=organization.state,
            is_synthetic=False,
            source_label="ORGANIZATION_ENTRY",
            notes=payload.notes,
            last_updated_at=now,
        )
        db.add(record)

    db.flush()
    record_audit_event(
        db,
        action="BLOOD_AVAILABILITY_UPDATED",
        entity_type="blood_availability",
        entity_id=record.id,
        organization_id=organization.id,
        actor_type="ORGANIZATION",
        actor_id=organization.id,
        actor_role=organization.role,
        summary=f"Updated {payload.blood_group} {payload.component_type} to {payload.available_units} units",
    )
    db.commit()
    db.refresh(record)
    return {
        "id": record.id,
        "blood_group": record.blood_group,
        "component_type": record.component_type,
        "available_units": record.available_units,
        "freshness": compute_freshness(record, organization),
        "last_updated_at": record.last_updated_at,
    }


@router.post("/leads", status_code=201)
def submit_ngo_blood_lead(
    payload: BloodAvailabilityUpsert,
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    """NGOs may submit unverified availability leads ONLY — never confirmed blood-bank stock."""
    if organization.role != ROLE_NGO:
        raise HTTPException(status_code=403, detail="Only NGOs submit unverified availability leads.")

    lead = BloodAvailability(
        organization_id=organization.id,
        blood_group=payload.blood_group,
        component_type=payload.component_type,
        available_units=payload.available_units,
        location=payload.location or organization.location,
        city=payload.city or organization.city,
        state=organization.state,
        is_synthetic=False,
        source_label="NGO_LEAD_UNVERIFIED",
        notes=payload.notes or "NGO-reported availability lead requiring blood-bank verification.",
        last_updated_at=_now(),
    )
    db.add(lead)
    db.flush()
    record_audit_event(
        db,
        action="NGO_BLOOD_LEAD_SUBMITTED",
        entity_type="blood_availability",
        entity_id=lead.id,
        organization_id=organization.id,
        actor_type="ORGANIZATION",
        actor_id=organization.id,
        actor_role=organization.role,
        summary=f"NGO lead reported for {payload.blood_group} {payload.component_type} (unverified)",
    )
    db.commit()
    db.refresh(lead)
    return {
        "id": lead.id,
        "blood_group": lead.blood_group,
        "component_type": lead.component_type,
        "available_units": lead.available_units,
        "source_label": lead.source_label,
        "freshness": "NGO_LEAD_UNVERIFIED",
        "confirmed": False,
    }


@router.delete("/availability/{record_id}")
def remove_blood_availability(
    record_id: int,
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    rec = db.query(BloodAvailability).filter(BloodAvailability.id == record_id).first()
    if rec is None:
        raise HTTPException(status_code=404, detail="Availability record not found.")
    if rec.organization_id != organization.id:
        raise HTTPException(status_code=403, detail="You can only remove your own facility's records.")
    db.delete(rec)
    record_audit_event(
        db,
        action="BLOOD_AVAILABILITY_REMOVED",
        entity_type="blood_availability",
        entity_id=record_id,
        organization_id=organization.id,
        actor_type="ORGANIZATION",
        actor_id=organization.id,
        actor_role=organization.role,
        summary=f"Removed blood availability record #{record_id}",
    )
    db.commit()
    return {"removed": True, "id": record_id}


@router.get("/availability")
def search_blood_availability(
    blood_group: str | None = Query(default=None, max_length=10),
    component_type: str | None = Query(default=None, max_length=40),
    city: str | None = Query(default=None, max_length=100),
    min_units: int = Query(default=0, ge=0),
    lat: float | None = Query(default=None, ge=-90, le=90),
    lon: float | None = Query(default=None, ge=-180, le=180),
    max_distance_km: float | None = Query(default=None, gt=0),
    freshness: str | None = Query(default=None, max_length=30),
    verified_only: bool = Query(default=False),
    include_stale: bool = Query(default=True),
    include_leads: bool = Query(default=True),
    include_synthetic: bool = Query(default=False),
    db: Session = Depends(get_db),
    current_org: Organization = Depends(get_current_organization),
):
    del current_org
    query = db.query(BloodAvailability, Organization).join(
        Organization, BloodAvailability.organization_id == Organization.id
    )
    if blood_group:
        query = query.filter(BloodAvailability.blood_group == blood_group.strip().upper())
    if component_type:
        query = query.filter(BloodAvailability.component_type == component_type.strip().upper())
    if city:
        pattern = f"%{city.strip().lower()}%"
        query = query.filter(
            or_(
                func.lower(func.coalesce(BloodAvailability.city, "")).like(pattern),
                func.lower(func.coalesce(BloodAvailability.location, "")).like(pattern),
            )
        )
    if min_units > 0:
        query = query.filter(BloodAvailability.available_units >= min_units)
    if not include_synthetic:
        query = query.filter(BloodAvailability.is_synthetic.is_(False))
    if not include_leads:
        query = query.filter(BloodAvailability.source_label != "NGO_LEAD_UNVERIFIED")
    if verified_only:
        query = query.filter(
            Organization.is_verified.is_(True),
            Organization.role == ROLE_BLOOD_BANK,
            BloodAvailability.source_label != "NGO_LEAD_UNVERIFIED",
            BloodAvailability.is_synthetic.is_(False),
        )

    rows = query.order_by(BloodAvailability.last_updated_at.desc()).all()
    results = []
    for rec, org in rows:
        item_freshness = compute_freshness(rec, org)
        if not include_stale and item_freshness == "STALE":
            continue
        if freshness and item_freshness != freshness.strip().upper():
            continue

        distance_km = None
        if lat is not None and lon is not None and org.latitude is not None and org.longitude is not None:
            distance_km = _haversine_km(lat, lon, org.latitude, org.longitude)
            if max_distance_km is not None and distance_km > max_distance_km:
                continue

        is_confirmed_bb = (
            org.is_verified
            and org.role == ROLE_BLOOD_BANK
            and not rec.is_synthetic
            and rec.source_label != "NGO_LEAD_UNVERIFIED"
        )
        results.append(
            {
                "id": rec.id,
                "organization_id": org.id,
                "organization_name": org.name,
                "organization_role": org.role,
                "facility_verified": bool(org.is_verified),
                "is_confirmed_blood_bank_stock": is_confirmed_bb,
                "blood_group": rec.blood_group,
                "component_type": rec.component_type,
                "available_units": rec.available_units,
                "location": rec.location or org.location,
                "city": rec.city or org.city,
                "state": rec.state or org.state,
                "distance_km": distance_km,
                "contact_phone": org.phone if org.is_verified else None,
                "contact_email": org.contact_email if org.is_verified else None,
                "is_synthetic": rec.is_synthetic,
                "source_label": rec.source_label,
                "freshness": item_freshness,
                "last_updated_at": rec.last_updated_at,
                "notes": rec.notes,
            }
        )

    if lat is not None and lon is not None:
        results.sort(key=lambda x: (x["distance_km"] is None, x["distance_km"] or 999999))

    return {
        "total": len(results),
        "safety_notice": (
            "Availability reflects facility-reported data and freshness timestamps. "
            "No compatibility or transfusion authorization is performed by MedConnect."
        ),
        "message": (
            "No confirmed availability matched your filters."
            if not results
            else None
        ),
        "records": results,
    }


@router.post("/requests", status_code=201)
def create_blood_request(
    payload: BloodRequestCreate,
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    if organization.role not in {ROLE_HOSPITAL, ROLE_BLOOD_BANK, ROLE_NGO}:
        raise HTTPException(
            status_code=403,
            detail="Only hospitals, blood banks, or NGOs (community requirements) can submit blood requests.",
        )

    req = BloodRequest(
        requesting_organization_id=organization.id,
        blood_group=payload.blood_group,
        component_type=payload.component_type,
        required_units=payload.required_units,
        urgency=payload.urgency,
        required_by=payload.required_by,
        location=payload.location or organization.location,
        city=payload.city or organization.city,
        contact_name=payload.contact_name or organization.contact_person_name,
        contact_phone=payload.contact_phone or organization.phone,
        status="OPEN",
        notes=payload.notes,
    )
    db.add(req)
    db.flush()
    record_audit_event(
        db,
        action="BLOOD_REQUEST_CREATED",
        entity_type="blood_request",
        entity_id=req.id,
        organization_id=organization.id,
        actor_type="ORGANIZATION",
        actor_id=organization.id,
        actor_role=organization.role,
        summary=f"Blood request for {req.required_units} units of {req.blood_group} {req.component_type}",
    )
    db.commit()
    db.refresh(req)
    return {
        "id": req.id,
        "blood_group": req.blood_group,
        "component_type": req.component_type,
        "required_units": req.required_units,
        "urgency": req.urgency,
        "status": req.status,
        "created_at": req.created_at,
    }


@router.get("/requests")
def list_blood_requests(
    status: str | None = Query(default=None, max_length=30),
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    if organization.role not in {ROLE_HOSPITAL, ROLE_BLOOD_BANK, ROLE_NGO}:
        raise HTTPException(status_code=403, detail="Blood coordination requests are not available for this role.")

    query = db.query(BloodRequest, Organization).join(
        Organization, BloodRequest.requesting_organization_id == Organization.id
    )
    if organization.role != ROLE_BLOOD_BANK:
        query = query.filter(BloodRequest.requesting_organization_id == organization.id)
    if status:
        query = query.filter(BloodRequest.status == status.strip().upper())

    rows = query.order_by(BloodRequest.id.desc()).all()
    req_ids = [r.id for r, _ in rows]
    responses = (
        db.query(BloodRequestResponse, Organization)
        .join(Organization, BloodRequestResponse.blood_bank_id == Organization.id)
        .filter(BloodRequestResponse.request_id.in_(req_ids))
        .order_by(BloodRequestResponse.id.desc())
        .all()
    ) if req_ids else []
    resp_map: dict[int, list] = {}
    for resp, bb in responses:
        resp_map.setdefault(resp.request_id, []).append(
            {
                "id": resp.id,
                "blood_bank_id": bb.id,
                "blood_bank_name": bb.name,
                "response_status": resp.response_status,
                "offered_units": resp.offered_units,
                "contact_name": resp.contact_name or bb.contact_person_name,
                "contact_phone": resp.contact_phone or bb.phone,
                "notes": resp.notes,
                "created_at": resp.created_at,
            }
        )

    is_blood_bank = organization.role == ROLE_BLOOD_BANK
    return {
        "total": len(rows),
        "requests": [
            {
                "id": r.id,
                "requesting_organization_id": org.id,
                "requesting_organization_name": org.name,
                "requesting_organization_role": org.role,
                "blood_group": r.blood_group,
                "component_type": r.component_type,
                "required_units": r.required_units,
                "urgency": r.urgency,
                "required_by": r.required_by,
                "location": r.location,
                "city": r.city,
                "contact_name": r.contact_name if (is_blood_bank or org.id == organization.id) else None,
                "contact_phone": r.contact_phone if (is_blood_bank or org.id == organization.id) else None,
                "status": r.status,
                "notes": r.notes,
                "responses": resp_map.get(r.id, []),
                "created_at": r.created_at,
            }
            for r, org in rows
        ],
    }


@router.post("/requests/{request_id}/respond", status_code=201)
def respond_to_blood_request(
    request_id: int,
    payload: BloodRequestRespondPayload,
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    if organization.role != ROLE_BLOOD_BANK or not organization.is_verified:
        raise HTTPException(
            status_code=403,
            detail="Only verified blood banks can respond to emergency blood requests.",
        )
    req = db.query(BloodRequest).filter(BloodRequest.id == request_id).first()
    if req is None:
        raise HTTPException(status_code=404, detail="Blood request not found.")

    resp = BloodRequestResponse(
        request_id=req.id,
        blood_bank_id=organization.id,
        response_status=payload.response_status,
        offered_units=payload.offered_units,
        contact_name=payload.contact_name or organization.contact_person_name,
        contact_phone=payload.contact_phone or organization.phone,
        notes=payload.notes,
    )
    db.add(resp)
    if payload.response_status in {"CAN_SUPPLY", "PARTIAL"} and req.status == "OPEN":
        req.status = "RESPONDED"
    db.flush()
    notify_organization(
        db,
        organization_id=req.requesting_organization_id,
        event_type="BLOOD_REQUEST_RESPONSE",
        title=f"Blood bank response on request #{req.id}",
        body=f"{organization.name}: {payload.response_status} ({payload.offered_units} units).",
        entity_type="blood_request",
        entity_id=req.id,
    )
    record_audit_event(
        db,
        action="BLOOD_REQUEST_RESPONDED",
        entity_type="blood_request",
        entity_id=req.id,
        organization_id=organization.id,
        actor_type="ORGANIZATION",
        actor_id=organization.id,
        actor_role=organization.role,
        summary=f"Responded {payload.response_status} ({payload.offered_units} units) to blood request #{req.id}",
    )
    db.commit()
    db.refresh(resp)
    return {
        "response_id": resp.id,
        "request_id": req.id,
        "response_status": resp.response_status,
        "offered_units": resp.offered_units,
        "request_status": req.status,
    }


@router.patch("/requests/{request_id}/status")
def update_blood_request_status(
    request_id: int,
    payload: BloodRequestStatusUpdate,
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    req = db.query(BloodRequest).filter(BloodRequest.id == request_id).first()
    if req is None:
        raise HTTPException(status_code=404, detail="Blood request not found.")
    if req.requesting_organization_id != organization.id and organization.role != ROLE_BLOOD_BANK:
        raise HTTPException(status_code=403, detail="Not authorized to update this blood request.")
    req.status = payload.status
    db.commit()
    return {"id": req.id, "status": req.status}
