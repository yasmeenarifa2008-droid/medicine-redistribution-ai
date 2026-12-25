import math
from datetime import datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.constants import ROLE_HOSPITAL
from app.database import get_db
from app.models.organization import Organization
from app.models.oxygen import (
    OxygenAvailability,
    OxygenMessage,
    OxygenOffer,
    OxygenRequest,
    OxygenTransfer,
)
from app.security import get_current_organization
from app.services.audit_service import record_audit_event
from app.services.notification_service import notify_organization

router = APIRouter(prefix="/api/oxygen", tags=["Hospital Oxygen Resource Exchange"])

ACTIVE_OFFER_STATUSES = ("APPROVED", "DISPATCHED", "IN_TRANSIT", "RECEIVED", "COMPLETED", "DISPUTED")
PENDING_OFFER_STATUSES = ("AWAITING_APPROVAL",)


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _lock_for_update(query, db: Session):
    """Apply SELECT ... FOR UPDATE row locking on PostgreSQL (no-op on SQLite)."""
    dialect = db.bind.dialect.name if db.bind is not None else "sqlite"
    if dialect != "sqlite":
        return query.with_for_update()
    return query


def _norm(val: str | None) -> str:
    return " ".join(str(val or "").strip().casefold().split())


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (
        math.sin(math.radians(lat2 - lat1) / 2) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    )
    return round(2 * r * math.asin(math.sqrt(a)), 1)


def _require_hospital(org: Organization, require_verified: bool = False) -> None:
    if (org.role or "").upper() != ROLE_HOSPITAL:
        raise HTTPException(
            status_code=403,
            detail="Medical oxygen cylinder exchange is strictly restricted to Hospital accounts.",
        )
    if require_verified and (not org.is_verified or not org.is_active):
        raise HTTPException(
            status_code=403,
            detail="Hospital verification is required to publish confirmed oxygen availability or participate in transfers.",
        )


def compute_oxygen_freshness(avail: OxygenAvailability, hosp: Organization | None) -> str:
    if avail.is_synthetic:
        return "SYNTHETIC_DEMO"
    if avail.availability_status == "UNAVAILABLE":
        return "UNAVAILABLE"
    if hosp is None or not hosp.is_verified or hosp.role != ROLE_HOSPITAL:
        return "UNVERIFIED"
    ts = avail.last_updated_at or avail.created_at
    if ts is None:
        return "STALE"
    age_hours = (_now() - ts.replace(tzinfo=None)).total_seconds() / 3600.0
    if age_hours <= 6:
        return "LIVE"
    if age_hours <= 24:
        return "RECENTLY_UPDATED"
    return "STALE"


def _unreserved_qty(avail: OxygenAvailability, fill_req: str) -> int:
    if fill_req.upper() == "EMPTY":
        return max(0, avail.empty_quantity - (avail.reserved_empty_quantity or 0))
    return max(0, avail.filled_quantity - (avail.reserved_filled_quantity or 0))


def _post_ox_event(
    db: Session,
    *,
    request_id: int,
    body: str,
    sender_hospital_id: int | None = None,
    transfer_id: int | None = None,
    message_type: str = "SYSTEM",
) -> None:
    db.add(
        OxygenMessage(
            request_id=request_id,
            transfer_id=transfer_id,
            sender_hospital_id=sender_hospital_id,
            message_type=message_type,
            body=body,
        )
    )


def _compute_ox_quantities(db: Session, req: OxygenRequest) -> dict:
    offers = db.query(OxygenOffer).filter(OxygenOffer.request_id == req.id).all()
    active = [o for o in offers if o.status in ACTIVE_OFFER_STATUSES]
    allocated = sum(o.offered_quantity for o in active)
    transfers = db.query(OxygenTransfer).filter(OxygenTransfer.request_id == req.id).all()
    dispatched = sum(t.dispatched_quantity for t in transfers)
    received = sum(t.received_quantity for t in transfers)
    remaining = max(0, req.required_quantity - allocated)
    return {
        "required_quantity": req.required_quantity,
        "allocated_quantity": allocated,
        "dispatched_quantity": dispatched,
        "received_quantity": received,
        "remaining_quantity": remaining,
        "pending_offers_count": sum(1 for o in offers if o.status in PENDING_OFFER_STATUSES),
    }


def _sync_ox_request_status(db: Session, req: OxygenRequest) -> str:
    if req.status in {"CANCELLED", "EXPIRED"}:
        return req.status
    offers = db.query(OxygenOffer).filter(OxygenOffer.request_id == req.id).all()
    active = [o for o in offers if o.status in ACTIVE_OFFER_STATUSES]
    allocated = sum(o.offered_quantity for o in active)
    req.allocated_quantity = allocated
    if not active:
        req.status = "OPEN"
    elif allocated >= req.required_quantity and all(o.status == "COMPLETED" for o in active):
        req.status = "COMPLETED"
    elif allocated >= req.required_quantity:
        req.status = "FULLY_ALLOCATED"
    else:
        req.status = "PARTIALLY_ALLOCATED"
    req.updated_at = _now()
    return req.status


# ---- Schemas ----

class OxygenAvailabilityCreate(BaseModel):
    cylinder_capacity: str = Field(min_length=2, max_length=60)
    cylinder_specification: str = Field(min_length=2, max_length=120)
    filled_quantity: int = Field(ge=0, le=100000)
    empty_quantity: int = Field(default=0, ge=0, le=100000)
    location: Optional[str] = Field(default=None, max_length=150)
    city: Optional[str] = Field(default=None, max_length=100)
    notes: Optional[str] = Field(default=None, max_length=500)


class OxygenAvailabilityPatch(BaseModel):
    filled_quantity: Optional[int] = Field(default=None, ge=0, le=100000)
    empty_quantity: Optional[int] = Field(default=None, ge=0, le=100000)
    availability_status: Optional[Literal["AVAILABLE", "UNAVAILABLE"]] = None
    notes: Optional[str] = Field(default=None, max_length=500)


class OxygenRequestCreate(BaseModel):
    cylinder_capacity: str = Field(min_length=2, max_length=60)
    cylinder_specification: str = Field(min_length=2, max_length=120)
    fill_requirement: Literal["FILLED", "EMPTY"] = "FILLED"
    required_quantity: int = Field(gt=0, le=10000)
    urgency: Literal["LOW", "NORMAL", "HIGH", "CRITICAL"] = "HIGH"
    location: Optional[str] = Field(default=None, max_length=150)
    city: Optional[str] = Field(default=None, max_length=100)
    required_by: Optional[datetime] = None
    transport_preference: Literal["PICKUP", "TRANSPORT_COORDINATION"] = "PICKUP"
    notes: Optional[str] = Field(default=None, max_length=1000)


class OxygenOfferCreate(BaseModel):
    availability_id: int = Field(gt=0)
    offered_quantity: int = Field(gt=0)
    notes: Optional[str] = Field(default=None, max_length=500)


class OxygenDispatchPayload(BaseModel):
    dispatched_quantity: int = Field(gt=0)
    handover_reference: Optional[str] = Field(default=None, max_length=120)
    notes: Optional[str] = Field(default=None, max_length=500)


class OxygenReceiptPayload(BaseModel):
    received_quantity: int = Field(ge=0)
    damaged_quantity: int = Field(default=0, ge=0)
    missing_quantity: int = Field(default=0, ge=0)
    discrepancy_notes: Optional[str] = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def ensure_nonzero(self):
        if self.received_quantity + self.damaged_quantity + self.missing_quantity <= 0:
            raise ValueError("Account for at least one cylinder as received, damaged, or missing.")
        return self


class OxygenMessageCreate(BaseModel):
    body: str = Field(min_length=1, max_length=2000)
    transfer_id: Optional[int] = Field(default=None, gt=0)


# ---- Availability Endpoints ----

@router.post("/availability", status_code=201)
def publish_oxygen_availability(
    payload: OxygenAvailabilityCreate,
    db: Session = Depends(get_db),
    hospital: Organization = Depends(get_current_organization),
):
    _require_hospital(hospital, require_verified=True)
    rec = OxygenAvailability(
        hospital_organization_id=hospital.id,
        cylinder_capacity=payload.cylinder_capacity.strip(),
        cylinder_specification=payload.cylinder_specification.strip(),
        filled_quantity=payload.filled_quantity,
        empty_quantity=payload.empty_quantity,
        reserved_filled_quantity=0,
        reserved_empty_quantity=0,
        availability_status="AVAILABLE",
        location=payload.location or hospital.location,
        city=payload.city or hospital.city,
        state=hospital.state,
        notes=payload.notes,
        is_synthetic=False,
        last_updated_at=_now(),
    )
    db.add(rec)
    db.flush()
    record_audit_event(
        db,
        action="OXYGEN_AVAILABILITY_PUBLISHED",
        entity_type="oxygen_availability",
        entity_id=rec.id,
        organization_id=hospital.id,
        actor_type="ORGANIZATION",
        actor_id=hospital.id,
        actor_role=hospital.role,
        summary=f"Published {rec.cylinder_capacity} ({rec.filled_quantity} filled, {rec.empty_quantity} empty)",
    )
    db.commit()
    db.refresh(rec)
    return {
        "id": rec.id,
        "cylinder_capacity": rec.cylinder_capacity,
        "cylinder_specification": rec.cylinder_specification,
        "filled_quantity": rec.filled_quantity,
        "empty_quantity": rec.empty_quantity,
        "availability_status": rec.availability_status,
        "freshness": compute_oxygen_freshness(rec, hospital),
        "last_updated_at": rec.last_updated_at,
    }


@router.patch("/availability/{availability_id}")
def update_oxygen_availability(
    availability_id: int,
    payload: OxygenAvailabilityPatch,
    db: Session = Depends(get_db),
    hospital: Organization = Depends(get_current_organization),
):
    _require_hospital(hospital, require_verified=True)
    rec = db.query(OxygenAvailability).filter(OxygenAvailability.id == availability_id).first()
    if rec is None:
        raise HTTPException(status_code=404, detail="Oxygen availability record not found.")
    if rec.hospital_organization_id != hospital.id:
        raise HTTPException(status_code=403, detail="You can only modify your own hospital's oxygen records.")

    if payload.filled_quantity is not None:
        if payload.filled_quantity < rec.reserved_filled_quantity:
            raise HTTPException(status_code=409, detail="Filled quantity cannot be below reserved filled quantity.")
        rec.filled_quantity = payload.filled_quantity
    if payload.empty_quantity is not None:
        if payload.empty_quantity < rec.reserved_empty_quantity:
            raise HTTPException(status_code=409, detail="Empty quantity cannot be below reserved empty quantity.")
        rec.empty_quantity = payload.empty_quantity
    if payload.availability_status is not None:
        rec.availability_status = payload.availability_status
    if payload.notes is not None:
        rec.notes = payload.notes
    rec.last_updated_at = _now()
    db.commit()
    db.refresh(rec)
    return {
        "id": rec.id,
        "filled_quantity": rec.filled_quantity,
        "empty_quantity": rec.empty_quantity,
        "availability_status": rec.availability_status,
        "freshness": compute_oxygen_freshness(rec, hospital),
        "last_updated_at": rec.last_updated_at,
    }


@router.delete("/availability/{availability_id}")
def delete_oxygen_availability(
    availability_id: int,
    db: Session = Depends(get_db),
    hospital: Organization = Depends(get_current_organization),
):
    _require_hospital(hospital, require_verified=True)
    rec = db.query(OxygenAvailability).filter(OxygenAvailability.id == availability_id).first()
    if rec is None:
        raise HTTPException(status_code=404, detail="Oxygen availability record not found.")
    if rec.hospital_organization_id != hospital.id:
        raise HTTPException(status_code=403, detail="You can only remove your own hospital's oxygen records.")
    if rec.reserved_filled_quantity > 0 or rec.reserved_empty_quantity > 0:
        raise HTTPException(status_code=409, detail="Cannot remove record with active reserved cylinders.")
    db.delete(rec)
    db.commit()
    return {"removed": True, "id": availability_id}


@router.get("/availability")
def list_oxygen_availability(
    capacity: str | None = Query(default=None, max_length=60),
    specification: str | None = Query(default=None, max_length=120),
    city: str | None = Query(default=None, max_length=100),
    lat: float | None = Query(default=None, ge=-90, le=90),
    lon: float | None = Query(default=None, ge=-180, le=180),
    max_distance_km: float | None = Query(default=None, gt=0),
    include_stale: bool = Query(default=False),
    mine_only: bool = Query(default=False),
    db: Session = Depends(get_db),
    hospital: Organization = Depends(get_current_organization),
):
    _require_hospital(hospital)
    query = db.query(OxygenAvailability, Organization).join(
        Organization, OxygenAvailability.hospital_organization_id == Organization.id
    )
    if mine_only:
        query = query.filter(OxygenAvailability.hospital_organization_id == hospital.id)
    else:
        query = query.filter(
            Organization.is_verified.is_(True),
            Organization.is_active.is_(True),
            Organization.role == ROLE_HOSPITAL,
            OxygenAvailability.availability_status == "AVAILABLE",
            OxygenAvailability.is_synthetic.is_(False),
        )
    if capacity:
        query = query.filter(func.lower(OxygenAvailability.cylinder_capacity).like(f"%{_norm(capacity)}%"))
    if specification:
        query = query.filter(func.lower(OxygenAvailability.cylinder_specification).like(f"%{_norm(specification)}%"))
    if city:
        p = f"%{_norm(city)}%"
        query = query.filter(
            or_(
                func.lower(func.coalesce(OxygenAvailability.city, "")).like(p),
                func.lower(func.coalesce(OxygenAvailability.location, "")).like(p),
            )
        )

    rows = query.order_by(OxygenAvailability.last_updated_at.desc()).all()
    results = []
    for rec, org in rows:
        fresh = compute_oxygen_freshness(rec, org)
        if not mine_only and not include_stale and fresh == "STALE":
            continue
        dist = None
        if lat is not None and lon is not None and org.latitude is not None and org.longitude is not None:
            dist = _haversine_km(lat, lon, org.latitude, org.longitude)
            if max_distance_km is not None and dist > max_distance_km:
                continue
        results.append(
            {
                "id": rec.id,
                "hospital_organization_id": org.id,
                "hospital_name": org.name,
                "hospital_verified": bool(org.is_verified),
                "cylinder_capacity": rec.cylinder_capacity,
                "cylinder_specification": rec.cylinder_specification,
                "filled_quantity": rec.filled_quantity,
                "empty_quantity": rec.empty_quantity,
                "unreserved_filled": _unreserved_qty(rec, "FILLED"),
                "unreserved_empty": _unreserved_qty(rec, "EMPTY"),
                "availability_status": rec.availability_status,
                "freshness": fresh,
                "location": rec.location or org.location,
                "city": rec.city or org.city,
                "distance_km": dist,
                "notes": rec.notes,
                "last_updated_at": rec.last_updated_at,
            }
        )

    return {
        "total": len(results),
        "message": "No confirmed oxygen cylinder availability matched your criteria." if not results else None,
        "records": results,
    }


# ---- Requests & Matching ----

@router.post("/requests", status_code=201)
def create_oxygen_request(
    payload: OxygenRequestCreate,
    db: Session = Depends(get_db),
    hospital: Organization = Depends(get_current_organization),
):
    _require_hospital(hospital, require_verified=True)
    req = OxygenRequest(
        requesting_hospital_id=hospital.id,
        resource_category="Medical oxygen cylinder",
        cylinder_capacity=payload.cylinder_capacity.strip(),
        cylinder_specification=payload.cylinder_specification.strip(),
        fill_requirement=payload.fill_requirement,
        required_quantity=payload.required_quantity,
        allocated_quantity=0,
        urgency=payload.urgency,
        location=payload.location or hospital.location,
        city=payload.city or hospital.city,
        required_by=payload.required_by,
        transport_preference=payload.transport_preference,
        notes=payload.notes,
        status="OPEN",
    )
    db.add(req)
    db.flush()
    _post_ox_event(
        db,
        request_id=req.id,
        sender_hospital_id=hospital.id,
        body=f"{hospital.name} created request for {req.required_quantity} {req.fill_requirement} oxygen cylinder(s) ({req.cylinder_capacity}, {req.cylinder_specification}).",
    )
    record_audit_event(
        db,
        action="OXYGEN_REQUEST_CREATED",
        entity_type="oxygen_request",
        entity_id=req.id,
        organization_id=hospital.id,
        actor_type="ORGANIZATION",
        actor_id=hospital.id,
        actor_role=hospital.role,
        summary=f"Created oxygen request #{req.id} for {req.required_quantity} {req.fill_requirement} {req.cylinder_capacity}",
    )
    db.commit()
    db.refresh(req)
    return {
        "id": req.id,
        "resource_category": req.resource_category,
        "cylinder_capacity": req.cylinder_capacity,
        "cylinder_specification": req.cylinder_specification,
        "fill_requirement": req.fill_requirement,
        "required_quantity": req.required_quantity,
        "remaining_quantity": req.required_quantity,
        "urgency": req.urgency,
        "transport_preference": req.transport_preference,
        "status": req.status,
        "created_at": req.created_at,
    }


@router.get("/requests")
def list_oxygen_requests(
    scope: Literal["mine", "open", "all"] = Query(default="all"),
    db: Session = Depends(get_db),
    hospital: Organization = Depends(get_current_organization),
):
    _require_hospital(hospital)
    query = db.query(OxygenRequest, Organization).join(
        Organization, OxygenRequest.requesting_hospital_id == Organization.id
    )
    if scope == "mine":
        query = query.filter(OxygenRequest.requesting_hospital_id == hospital.id)
    elif scope == "open":
        query = query.filter(
            OxygenRequest.requesting_hospital_id != hospital.id,
            OxygenRequest.status.in_(["OPEN", "PARTIALLY_ALLOCATED"]),
            Organization.is_verified.is_(True),
        )
    else:
        query = query.filter(
            or_(
                OxygenRequest.requesting_hospital_id == hospital.id,
                OxygenRequest.status.in_(["OPEN", "PARTIALLY_ALLOCATED"]),
            )
        )

    rows = query.order_by(OxygenRequest.id.desc()).all()
    items = []
    for req, org in rows:
        qty = _compute_ox_quantities(db, req)
        items.append(
            {
                "id": req.id,
                "requesting_hospital_id": org.id,
                "requesting_hospital_name": org.name,
                "resource_category": req.resource_category,
                "cylinder_capacity": req.cylinder_capacity,
                "cylinder_specification": req.cylinder_specification,
                "fill_requirement": req.fill_requirement,
                "urgency": req.urgency,
                "location": req.location,
                "city": req.city,
                "required_by": req.required_by,
                "transport_preference": req.transport_preference,
                "notes": req.notes,
                "status": req.status,
                "created_at": req.created_at,
                **qty,
            }
        )
    return {"total": len(items), "requests": items}


@router.get("/requests/{request_id}/matches")
def find_oxygen_matches(
    request_id: int,
    db: Session = Depends(get_db),
    hospital: Organization = Depends(get_current_organization),
):
    _require_hospital(hospital)
    req = db.query(OxygenRequest).filter(OxygenRequest.id == request_id).first()
    if req is None:
        raise HTTPException(status_code=404, detail="Oxygen request not found.")
    if req.requesting_hospital_id != hospital.id:
        raise HTTPException(status_code=403, detail="Only the requesting hospital can view private match recommendations.")

    qty = _compute_ox_quantities(db, req)
    candidates = (
        db.query(OxygenAvailability, Organization)
        .join(Organization, OxygenAvailability.hospital_organization_id == Organization.id)
        .filter(
            OxygenAvailability.hospital_organization_id != hospital.id,
            OxygenAvailability.availability_status == "AVAILABLE",
            OxygenAvailability.is_synthetic.is_(False),
            Organization.is_verified.is_(True),
            Organization.is_active.is_(True),
            Organization.role == ROLE_HOSPITAL,
        )
        .all()
    )

    exact_matches = []
    partial_matches = []
    for rec, org in candidates:
        fresh = compute_oxygen_freshness(rec, org)
        if fresh == "STALE":
            continue
        # STRICT deterministic specification match — never infer compatibility from incomplete specs!
        if _norm(rec.cylinder_capacity) != _norm(req.cylinder_capacity):
            continue
        if _norm(rec.cylinder_specification) != _norm(req.cylinder_specification):
            continue
        avail = _unreserved_qty(rec, req.fill_requirement)
        if avail <= 0:
            continue

        dist = None
        if hospital.latitude is not None and hospital.longitude is not None and org.latitude is not None and org.longitude is not None:
            dist = _haversine_km(hospital.latitude, hospital.longitude, org.latitude, org.longitude)

        entry = {
            "availability_id": rec.id,
            "hospital_organization_id": org.id,
            "hospital_name": org.name,
            "cylinder_capacity": rec.cylinder_capacity,
            "cylinder_specification": rec.cylinder_specification,
            "available_quantity": avail,
            "fill_requirement": req.fill_requirement,
            "freshness": fresh,
            "city": rec.city or org.city,
            "distance_km": dist,
            "last_updated_at": rec.last_updated_at,
            "match_reasons": [
                f"Exact capacity match: {rec.cylinder_capacity}",
                f"Exact specification match: {rec.cylinder_specification}",
                f"Verified hospital with {fresh} availability",
            ],
        }
        if avail >= qty["remaining_quantity"]:
            exact_matches.append({**entry, "match_type": "EXACT"})
        else:
            partial_matches.append({**entry, "match_type": "PARTIAL"})

    return {
        "request_id": req.id,
        "remaining_quantity": qty["remaining_quantity"],
        "exact_matches": exact_matches,
        "partial_matches": partial_matches,
    }


# ---- Offers, Atomic Reservation & Withdrawal ----

@router.post("/requests/{request_id}/offers", status_code=201)
def submit_oxygen_offer(
    request_id: int,
    payload: OxygenOfferCreate,
    db: Session = Depends(get_db),
    hospital: Organization = Depends(get_current_organization),
):
    _require_hospital(hospital, require_verified=True)
    req = db.query(OxygenRequest).filter(OxygenRequest.id == request_id).first()
    if req is None:
        raise HTTPException(status_code=404, detail="Oxygen request not found.")
    if req.requesting_hospital_id == hospital.id:
        raise HTTPException(status_code=400, detail="Cannot offer against your own hospital's request.")
    if req.status in {"COMPLETED", "CANCELLED", "EXPIRED"}:
        raise HTTPException(status_code=409, detail="Request is no longer accepting offers.")

    qty = _compute_ox_quantities(db, req)
    if payload.offered_quantity > qty["remaining_quantity"]:
        raise HTTPException(status_code=409, detail=f"Offered quantity exceeds remaining need ({qty['remaining_quantity']}).")

    avail = db.query(OxygenAvailability).filter(
        OxygenAvailability.id == payload.availability_id,
        OxygenAvailability.hospital_organization_id == hospital.id,
    ).first()
    if avail is None:
        raise HTTPException(status_code=404, detail="Availability record not found in your hospital.")
    if avail.availability_status != "AVAILABLE":
        raise HTTPException(status_code=409, detail="This availability record is marked unavailable.")
    if _norm(avail.cylinder_capacity) != _norm(req.cylinder_capacity) or _norm(avail.cylinder_specification) != _norm(req.cylinder_specification):
        raise HTTPException(status_code=400, detail="Cylinder capacity or specification does not exactly match the request.")

    unres = _unreserved_qty(avail, req.fill_requirement)
    if unres < payload.offered_quantity:
        raise HTTPException(status_code=409, detail=f"Insufficient unreserved {req.fill_requirement} cylinders ({unres} available).")

    offer = OxygenOffer(
        request_id=req.id,
        availability_id=avail.id,
        supplying_hospital_id=hospital.id,
        requesting_hospital_id=req.requesting_hospital_id,
        offered_quantity=payload.offered_quantity,
        status="AWAITING_APPROVAL",
        notes=payload.notes,
    )
    db.add(offer)
    db.flush()
    _post_ox_event(
        db,
        request_id=req.id,
        sender_hospital_id=hospital.id,
        message_type="OFFER_EVENT",
        body=f"{hospital.name} offered {offer.offered_quantity} {req.fill_requirement} cylinder(s).",
    )
    notify_organization(
        db,
        organization_id=req.requesting_hospital_id,
        event_type="OXYGEN_OFFER_RECEIVED",
        title=f"Oxygen offer on Request #{req.id}",
        body=f"{hospital.name} offered {offer.offered_quantity} {req.cylinder_capacity} cylinder(s).",
        entity_type="oxygen_request",
        entity_id=req.id,
    )
    db.commit()
    db.refresh(offer)
    return {
        "offer_id": offer.id,
        "request_id": req.id,
        "offered_quantity": offer.offered_quantity,
        "status": offer.status,
    }


@router.get("/offers")
def list_oxygen_offers(
    db: Session = Depends(get_db),
    hospital: Organization = Depends(get_current_organization),
):
    _require_hospital(hospital)
    offers = (
        db.query(OxygenOffer)
        .filter(
            or_(
                OxygenOffer.supplying_hospital_id == hospital.id,
                OxygenOffer.requesting_hospital_id == hospital.id,
            )
        )
        .order_by(OxygenOffer.id.desc())
        .all()
    )
    hids = {o.supplying_hospital_id for o in offers} | {o.requesting_hospital_id for o in offers}
    hmap = {h.id: h.name for h in db.query(Organization).filter(Organization.id.in_(hids)).all()} if hids else {}
    tmap = {t.offer_id: t.id for t in db.query(OxygenTransfer).filter(OxygenTransfer.offer_id.in_([o.id for o in offers])).all()} if offers else {}
    rmap = {r.id: r for r in db.query(OxygenRequest).filter(OxygenRequest.id.in_([o.request_id for o in offers])).all()} if offers else {}
    return {
        "total": len(offers),
        "offers": [
            {
                "id": o.id,
                "request_id": o.request_id,
                "cylinder_capacity": rmap[o.request_id].cylinder_capacity if o.request_id in rmap else None,
                "fill_requirement": rmap[o.request_id].fill_requirement if o.request_id in rmap else None,
                "supplying_hospital_id": o.supplying_hospital_id,
                "supplying_hospital_name": hmap.get(o.supplying_hospital_id),
                "requesting_hospital_id": o.requesting_hospital_id,
                "requesting_hospital_name": hmap.get(o.requesting_hospital_id),
                "offered_quantity": o.offered_quantity,
                "status": o.status,
                "stock_reserved": bool(o.stock_reserved),
                "transfer_id": tmap.get(o.id),
                "notes": o.notes,
                "created_at": o.created_at,
            }
            for o in offers
        ],
    }


@router.post("/offers/{offer_id}/accept")
def accept_oxygen_offer(
    offer_id: int,
    db: Session = Depends(get_db),
    hospital: Organization = Depends(get_current_organization),
):
    _require_hospital(hospital, require_verified=True)
    offer = _lock_for_update(db.query(OxygenOffer).filter(OxygenOffer.id == offer_id), db).first()
    if offer is None:
        raise HTTPException(status_code=404, detail="Oxygen offer not found.")
    if offer.supplying_hospital_id == hospital.id:
        raise HTTPException(status_code=403, detail="A supplying hospital cannot approve its own offer.")
    if offer.requesting_hospital_id != hospital.id:
        raise HTTPException(status_code=403, detail="Only the requesting hospital can accept this offer.")
    if offer.status != "AWAITING_APPROVAL":
        raise HTTPException(status_code=409, detail=f"Offer cannot be accepted from status '{offer.status}'.")

    req = _lock_for_update(db.query(OxygenRequest).filter(OxygenRequest.id == offer.request_id), db).first()
    active_sum = (
        db.query(func.coalesce(func.sum(OxygenOffer.offered_quantity), 0))
        .filter(
            OxygenOffer.request_id == req.id,
            OxygenOffer.id != offer.id,
            OxygenOffer.status.in_(ACTIVE_OFFER_STATUSES),
        )
        .scalar()
    ) or 0
    if offer.offered_quantity > req.required_quantity - active_sum:
        raise HTTPException(status_code=409, detail="Accepting this offer would exceed the required cylinder quantity.")

    # Atomic conditional reservation
    if req.fill_requirement == "EMPTY":
        updated = db.query(OxygenAvailability).filter(
            OxygenAvailability.id == offer.availability_id,
            OxygenAvailability.availability_status == "AVAILABLE",
            (OxygenAvailability.empty_quantity - OxygenAvailability.reserved_empty_quantity) >= offer.offered_quantity,
        ).update(
            {OxygenAvailability.reserved_empty_quantity: OxygenAvailability.reserved_empty_quantity + offer.offered_quantity},
            synchronize_session=False,
        )
    else:
        updated = db.query(OxygenAvailability).filter(
            OxygenAvailability.id == offer.availability_id,
            OxygenAvailability.availability_status == "AVAILABLE",
            (OxygenAvailability.filled_quantity - OxygenAvailability.reserved_filled_quantity) >= offer.offered_quantity,
        ).update(
            {OxygenAvailability.reserved_filled_quantity: OxygenAvailability.reserved_filled_quantity + offer.offered_quantity},
            synchronize_session=False,
        )
    if updated != 1:
        db.rollback()
        raise HTTPException(status_code=409, detail="Insufficient unreserved oxygen cylinders for atomic reservation.")

    offer.status = "APPROVED"
    offer.stock_reserved = True
    offer.updated_at = _now()

    transfer = OxygenTransfer(
        request_id=req.id,
        offer_id=offer.id,
        availability_id=offer.availability_id,
        supplying_hospital_id=offer.supplying_hospital_id,
        requesting_hospital_id=hospital.id,
        accepted_quantity=offer.offered_quantity,
        status="APPROVED",
    )
    db.add(transfer)
    db.flush()

    _sync_ox_request_status(db, req)
    qty = _compute_ox_quantities(db, req)

    _post_ox_event(
        db,
        request_id=req.id,
        transfer_id=transfer.id,
        sender_hospital_id=hospital.id,
        message_type="OFFER_EVENT",
        body=f"{hospital.name} accepted {offer.offered_quantity} cylinder(s) (Transfer #{transfer.id}). Remaining: {qty['remaining_quantity']}.",
    )
    notify_organization(
        db,
        organization_id=offer.supplying_hospital_id,
        event_type="OXYGEN_OFFER_ACCEPTED",
        title=f"Oxygen offer accepted (Transfer #{transfer.id})",
        body=f"{hospital.name} accepted {offer.offered_quantity} {req.cylinder_capacity} cylinder(s). Ready to prepare dispatch.",
        entity_type="oxygen_transfer",
        entity_id=transfer.id,
    )
    record_audit_event(
        db,
        action="OXYGEN_OFFER_ACCEPTED",
        entity_type="oxygen_transfer",
        entity_id=transfer.id,
        organization_id=hospital.id,
        actor_type="ORGANIZATION",
        actor_id=hospital.id,
        actor_role=hospital.role,
        summary=f"Accepted {offer.offered_quantity} cylinders on request #{req.id}; remaining={qty['remaining_quantity']}",
    )
    db.commit()
    db.refresh(transfer)
    return {
        "offer_id": offer.id,
        "transfer_id": transfer.id,
        "accepted_quantity": offer.offered_quantity,
        "status": transfer.status,
        **qty,
    }


@router.post("/offers/{offer_id}/decline")
def decline_oxygen_offer(
    offer_id: int,
    db: Session = Depends(get_db),
    hospital: Organization = Depends(get_current_organization),
):
    _require_hospital(hospital)
    offer = db.query(OxygenOffer).filter(OxygenOffer.id == offer_id).first()
    if offer is None:
        raise HTTPException(status_code=404, detail="Offer not found.")
    if offer.requesting_hospital_id != hospital.id:
        raise HTTPException(status_code=403, detail="Only the requesting hospital can decline this offer.")
    if offer.status != "AWAITING_APPROVAL":
        raise HTTPException(status_code=409, detail="Only pending offers can be declined.")
    offer.status = "DECLINED"
    db.commit()
    return {"offer_id": offer.id, "status": offer.status}


@router.post("/offers/{offer_id}/withdraw")
def withdraw_oxygen_offer(
    offer_id: int,
    db: Session = Depends(get_db),
    hospital: Organization = Depends(get_current_organization),
):
    _require_hospital(hospital)
    offer = db.query(OxygenOffer).filter(OxygenOffer.id == offer_id).first()
    if offer is None:
        raise HTTPException(status_code=404, detail="Offer not found.")
    if offer.supplying_hospital_id != hospital.id:
        raise HTTPException(status_code=403, detail="Only the supplying hospital can withdraw this offer.")
    if offer.status != "AWAITING_APPROVAL":
        raise HTTPException(status_code=409, detail="Only awaiting offers can be withdrawn.")
    offer.status = "WITHDRAWN"
    db.commit()
    return {"offer_id": offer.id, "status": offer.status}


# ---- Transfer Dispatch, Receipt & Tracking ----

@router.get("/transfers")
def list_oxygen_transfers(
    db: Session = Depends(get_db),
    hospital: Organization = Depends(get_current_organization),
):
    _require_hospital(hospital)
    transfers = (
        db.query(OxygenTransfer)
        .filter(
            or_(
                OxygenTransfer.supplying_hospital_id == hospital.id,
                OxygenTransfer.requesting_hospital_id == hospital.id,
            )
        )
        .order_by(OxygenTransfer.id.desc())
        .all()
    )
    hids = {t.supplying_hospital_id for t in transfers} | {t.requesting_hospital_id for t in transfers}
    hmap = {h.id: h.name for h in db.query(Organization).filter(Organization.id.in_(hids)).all()} if hids else {}
    rmap = {r.id: r for r in db.query(OxygenRequest).filter(OxygenRequest.id.in_([t.request_id for t in transfers])).all()} if transfers else {}
    return {
        "total": len(transfers),
        "transfers": [
            {
                "id": t.id,
                "request_id": t.request_id,
                "offer_id": t.offer_id,
                "cylinder_capacity": rmap[t.request_id].cylinder_capacity if t.request_id in rmap else None,
                "cylinder_specification": rmap[t.request_id].cylinder_specification if t.request_id in rmap else None,
                "fill_requirement": rmap[t.request_id].fill_requirement if t.request_id in rmap else None,
                "supplying_hospital_id": t.supplying_hospital_id,
                "supplying_hospital_name": hmap.get(t.supplying_hospital_id),
                "requesting_hospital_id": t.requesting_hospital_id,
                "requesting_hospital_name": hmap.get(t.requesting_hospital_id),
                "accepted_quantity": t.accepted_quantity,
                "dispatched_quantity": t.dispatched_quantity,
                "received_quantity": t.received_quantity,
                "damaged_quantity": t.damaged_quantity,
                "missing_quantity": t.missing_quantity,
                "discrepancy_notes": t.discrepancy_notes,
                "handover_reference": t.handover_reference,
                "status": t.status,
                "dispatched_at": t.dispatched_at,
                "received_at": t.received_at,
                "completed_at": t.completed_at,
                "created_at": t.created_at,
            }
            for t in transfers
        ],
    }


@router.post("/transfers/{transfer_id}/dispatch")
def dispatch_oxygen_transfer(
    transfer_id: int,
    payload: OxygenDispatchPayload,
    db: Session = Depends(get_db),
    hospital: Organization = Depends(get_current_organization),
):
    _require_hospital(hospital, require_verified=True)
    t = _lock_for_update(db.query(OxygenTransfer).filter(OxygenTransfer.id == transfer_id), db).first()
    if t is None:
        raise HTTPException(status_code=404, detail="Oxygen transfer not found.")
    if t.supplying_hospital_id != hospital.id:
        raise HTTPException(status_code=403, detail="Only the supplying hospital can record dispatch.")
    if t.status != "APPROVED":
        raise HTTPException(status_code=409, detail=f"Cannot dispatch transfer in status '{t.status}'.")
    if payload.dispatched_quantity > t.accepted_quantity:
        raise HTTPException(status_code=400, detail="Dispatched quantity cannot exceed accepted quantity.")

    now = _now()
    t.status = "DISPATCHED"
    t.dispatched_quantity = payload.dispatched_quantity
    t.handover_reference = payload.handover_reference
    t.dispatched_at = now
    t.updated_at = now

    offer = db.query(OxygenOffer).filter(OxygenOffer.id == t.offer_id).first()
    if offer:
        offer.status = "DISPATCHED"

    _post_ox_event(
        db,
        request_id=t.request_id,
        transfer_id=t.id,
        sender_hospital_id=hospital.id,
        message_type="TRANSFER_EVENT",
        body=f"{hospital.name} dispatched {t.dispatched_quantity} cylinder(s) (Transfer #{t.id}).",
    )
    notify_organization(
        db,
        organization_id=t.requesting_hospital_id,
        event_type="OXYGEN_DISPATCHED",
        title=f"Oxygen Transfer #{t.id} dispatched",
        body=f"{hospital.name} dispatched {t.dispatched_quantity} cylinder(s). Please confirm actual receipt.",
        entity_type="oxygen_transfer",
        entity_id=t.id,
    )
    db.commit()
    return {"transfer_id": t.id, "status": t.status, "dispatched_quantity": t.dispatched_quantity, "dispatched_at": t.dispatched_at}


@router.post("/transfers/{transfer_id}/confirm-receipt")
def confirm_oxygen_receipt(
    transfer_id: int,
    payload: OxygenReceiptPayload,
    db: Session = Depends(get_db),
    hospital: Organization = Depends(get_current_organization),
):
    _require_hospital(hospital, require_verified=True)
    t = _lock_for_update(db.query(OxygenTransfer).filter(OxygenTransfer.id == transfer_id), db).first()
    if t is None:
        raise HTTPException(status_code=404, detail="Oxygen transfer not found.")
    if t.supplying_hospital_id == hospital.id:
        raise HTTPException(status_code=403, detail="Supplying hospital cannot confirm recipient receipt.")
    if t.requesting_hospital_id != hospital.id:
        raise HTTPException(status_code=403, detail="Only the requesting hospital can confirm receipt.")
    if t.status not in {"DISPATCHED", "IN_TRANSIT", "RECEIVED"}:
        raise HTTPException(status_code=409, detail=f"Cannot confirm receipt in status '{t.status}'.")

    already = t.received_quantity + t.damaged_quantity + t.missing_quantity
    remaining_expected = t.dispatched_quantity - already
    this_total = payload.received_quantity + payload.damaged_quantity + payload.missing_quantity
    if remaining_expected <= 0:
        raise HTTPException(status_code=409, detail="Receipt already fully confirmed for this transfer.")
    if this_total > remaining_expected:
        raise HTTPException(status_code=400, detail=f"Accounted quantity ({this_total}) exceeds awaiting receipt ({remaining_expected}).")

    req = _lock_for_update(db.query(OxygenRequest).filter(OxygenRequest.id == t.request_id), db).first()
    avail = _lock_for_update(db.query(OxygenAvailability).filter(OxygenAvailability.id == t.availability_id), db).first()

    if req.fill_requirement == "EMPTY":
        avail.empty_quantity -= this_total
        avail.reserved_empty_quantity -= this_total
    else:
        avail.filled_quantity -= this_total
        avail.reserved_filled_quantity -= this_total

    now = _now()
    t.received_quantity += payload.received_quantity
    t.damaged_quantity += payload.damaged_quantity
    t.missing_quantity += payload.missing_quantity
    if payload.discrepancy_notes:
        t.discrepancy_notes = f"{t.discrepancy_notes + ' ' if t.discrepancy_notes else ''}{payload.discrepancy_notes}".strip()
    t.received_at = now
    t.updated_at = now

    total_acc = t.received_quantity + t.damaged_quantity + t.missing_quantity
    if total_acc < t.dispatched_quantity:
        t.status = "RECEIVED"
    elif (t.damaged_quantity + t.missing_quantity) > 0:
        t.status = "DISPUTED"
    else:
        t.status = "COMPLETED"
        t.completed_at = now

    offer = db.query(OxygenOffer).filter(OxygenOffer.id == t.offer_id).first()
    if offer:
        offer.status = t.status
        if total_acc >= t.accepted_quantity:
            offer.stock_deducted = True

    _sync_ox_request_status(db, req)
    _post_ox_event(
        db,
        request_id=t.request_id,
        transfer_id=t.id,
        sender_hospital_id=hospital.id,
        message_type="TRANSFER_EVENT",
        body=f"{hospital.name} confirmed receipt on Transfer #{t.id}: received={payload.received_quantity}, damaged={payload.damaged_quantity}, missing={payload.missing_quantity} (Status: {t.status}).",
    )
    notify_organization(
        db,
        organization_id=t.supplying_hospital_id,
        event_type="OXYGEN_RECEIPT_CONFIRMED",
        title=f"Receipt confirmed for Transfer #{t.id}",
        body=f"{hospital.name} confirmed {payload.received_quantity} received (damaged: {payload.damaged_quantity}, missing: {payload.missing_quantity}).",
        entity_type="oxygen_transfer",
        entity_id=t.id,
    )
    db.commit()
    return {
        "transfer_id": t.id,
        "status": t.status,
        "received_quantity": t.received_quantity,
        "damaged_quantity": t.damaged_quantity,
        "missing_quantity": t.missing_quantity,
        "request_status": req.status,
    }


# ---- Request-Scoped Communication (Strict Participant Only!) ----

def _ox_participants(db: Session, req: OxygenRequest) -> set[int]:
    ids = {req.requesting_hospital_id}
    for (sid,) in db.query(OxygenOffer.supplying_hospital_id).filter_by(request_id=req.id).all():
        ids.add(sid)
    return ids


@router.get("/requests/{request_id}/messages")
def get_oxygen_messages(
    request_id: int,
    db: Session = Depends(get_db),
    hospital: Organization = Depends(get_current_organization),
):
    _require_hospital(hospital)
    req = db.query(OxygenRequest).filter(OxygenRequest.id == request_id).first()
    if req is None:
        raise HTTPException(status_code=404, detail="Oxygen request not found.")
    parts = _ox_participants(db, req)
    if hospital.id not in parts:
        raise HTTPException(status_code=403, detail="Only participating hospitals can access this private oxygen request thread.")

    msgs = db.query(OxygenMessage).filter_by(request_id=request_id).order_by(OxygenMessage.id.asc()).all()
    hmap = {h.id: h.name for h in db.query(Organization).filter(Organization.id.in_(parts)).all()}
    return {
        "request_id": request_id,
        "messages": [
            {
                "id": m.id,
                "sender_hospital_id": m.sender_hospital_id,
                "sender_name": hmap.get(m.sender_hospital_id, "MedConnect System"),
                "message_type": m.message_type,
                "body": m.body,
                "created_at": m.created_at,
            }
            for m in msgs
        ],
    }


@router.post("/requests/{request_id}/messages", status_code=201)
def send_oxygen_message(
    request_id: int,
    payload: OxygenMessageCreate,
    db: Session = Depends(get_db),
    hospital: Organization = Depends(get_current_organization),
):
    _require_hospital(hospital)
    req = db.query(OxygenRequest).filter(OxygenRequest.id == request_id).first()
    if req is None:
        raise HTTPException(status_code=404, detail="Oxygen request not found.")
    parts = _ox_participants(db, req)
    if hospital.id not in parts:
        raise HTTPException(status_code=403, detail="Only participating hospitals can post messages here.")

    msg = OxygenMessage(
        request_id=request_id,
        transfer_id=payload.transfer_id,
        sender_hospital_id=hospital.id,
        message_type="CHAT",
        body=payload.body.strip(),
    )
    db.add(msg)
    for pid in parts:
        if pid != hospital.id:
            notify_organization(
                db,
                organization_id=pid,
                event_type="OXYGEN_MESSAGE",
                title=f"New message on Oxygen Request #{request_id}",
                body=f"{hospital.name}: {msg.body[:120]}",
                entity_type="oxygen_request",
                entity_id=request_id,
            )
    db.commit()
    db.refresh(msg)
    return {
        "id": msg.id,
        "sender_hospital_id": hospital.id,
        "sender_name": hospital.name,
        "message_type": msg.message_type,
        "body": msg.body,
        "created_at": msg.created_at,
    }
