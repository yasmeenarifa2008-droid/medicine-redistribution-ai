from datetime import date, datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.constants import ROLE_NGO
from app.database import get_db
from app.models.coordination import (
    NgoAssistanceMessage,
    NgoAssistanceRequest,
    NgoAssistanceResponse,
    NgoCamp,
)
from app.models.organization import Organization
from app.security import get_current_organization
from app.services.audit_service import record_audit_event
from app.services.notification_service import notify_organization

router = APIRouter(prefix="/api/ngo", tags=["NGO coordination"])


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class NgoCampCreate(BaseModel):
    title: str = Field(min_length=3, max_length=180)
    camp_type: Literal["BLOOD_DRIVE", "HEALTH_CAMP", "RELIEF_COORDINATION"] = "HEALTH_CAMP"
    service_area: str = Field(min_length=2, max_length=180)
    city: Optional[str] = Field(default=None, max_length=100)
    state: Optional[str] = Field(default=None, max_length=100)
    event_date: Optional[date] = None
    contact_name: Optional[str] = Field(default=None, max_length=120)
    contact_phone: Optional[str] = Field(default=None, max_length=30)
    notes: Optional[str] = Field(default=None, max_length=1000)


class AssistanceRequestCreate(BaseModel):
    assistance_type: Literal[
        "CAMP_ARRANGEMENT",
        "BLOOD_BANK_DISCOVERY",
        "COMMUNITY_BLOOD_REQUIREMENT",
        "MEDICAL_RESOURCE_COORDINATION",
        "MEDICINE_ASSISTANCE",
        "ORG_SUPPORT",
    ]
    title: str = Field(min_length=3, max_length=180)
    description: str = Field(min_length=5, max_length=1500)
    location: str = Field(min_length=2, max_length=150)
    city: Optional[str] = Field(default=None, max_length=100)
    state: Optional[str] = Field(default=None, max_length=100)
    required_by_date: Optional[date] = None
    urgency: Literal["LOW", "NORMAL", "HIGH", "CRITICAL"] = "NORMAL"


class AssistanceResponseCreate(BaseModel):
    offer_details: str = Field(min_length=3, max_length=1000)
    contact_name: Optional[str] = Field(default=None, max_length=120)
    contact_phone: Optional[str] = Field(default=None, max_length=30)


class AssistanceMessageCreate(BaseModel):
    body: str = Field(min_length=1, max_length=1500)


@router.get("/camps")
def list_camps(
    city: str | None = Query(default=None, max_length=100),
    db: Session = Depends(get_db),
    _: Organization = Depends(get_current_organization),
):
    query = db.query(NgoCamp, Organization).join(
        Organization, NgoCamp.ngo_organization_id == Organization.id
    ).filter(Organization.is_active.is_(True))
    if city:
        query = query.filter(NgoCamp.city.ilike(f"%{city.strip()}%"))

    rows = query.order_by(NgoCamp.id.desc()).all()
    return {
        "total": len(rows),
        "camps": [
            {
                "id": c.id,
                "ngo_organization_id": org.id,
                "ngo_name": org.name,
                "ngo_verified": bool(org.is_verified),
                "title": c.title,
                "camp_type": c.camp_type,
                "service_area": c.service_area,
                "city": c.city,
                "state": c.state,
                "event_date": c.event_date,
                "contact_name": c.contact_name,
                "contact_phone": c.contact_phone,
                "status": c.status,
                "notes": c.notes,
                "created_at": c.created_at,
            }
            for c, org in rows
        ],
    }


@router.post("/camps", status_code=201)
def create_camp(
    payload: NgoCampCreate,
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    if organization.role != ROLE_NGO:
        raise HTTPException(status_code=403, detail="Only NGO accounts can create coordination camps.")

    camp = NgoCamp(
        ngo_organization_id=organization.id,
        title=payload.title.strip(),
        camp_type=payload.camp_type,
        service_area=payload.service_area.strip(),
        city=payload.city or organization.city,
        state=payload.state or organization.state,
        event_date=payload.event_date,
        contact_name=payload.contact_name or organization.contact_person_name,
        contact_phone=payload.contact_phone or organization.phone,
        status="PLANNED",
        notes=payload.notes,
    )
    db.add(camp)
    db.flush()
    record_audit_event(
        db,
        action="NGO_CAMP_CREATED",
        entity_type="ngo_camp",
        entity_id=camp.id,
        organization_id=organization.id,
        actor_type="ORGANIZATION",
        actor_id=organization.id,
        actor_role=organization.role,
        summary=f"Created NGO initiative '{camp.title}' in {camp.service_area}",
    )
    db.commit()
    db.refresh(camp)
    return {"id": camp.id, "title": camp.title, "status": camp.status}


# ---- NGO Assistance Requests Workflow ----

@router.post("/assistance-requests", status_code=201)
def create_assistance_request(
    payload: AssistanceRequestCreate,
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    if organization.role != ROLE_NGO:
        raise HTTPException(status_code=403, detail="Only NGO organizations can create NGO assistance requests.")

    req = NgoAssistanceRequest(
        ngo_organization_id=organization.id,
        assistance_type=payload.assistance_type,
        title=payload.title.strip(),
        description=payload.description.strip(),
        location=payload.location.strip(),
        city=payload.city or organization.city,
        state=payload.state or organization.state,
        required_by_date=payload.required_by_date,
        urgency=payload.urgency,
        status="OPEN",
    )
    db.add(req)
    db.flush()
    record_audit_event(
        db,
        action="NGO_ASSISTANCE_CREATED",
        entity_type="ngo_assistance_request",
        entity_id=req.id,
        organization_id=organization.id,
        actor_type="ORGANIZATION",
        actor_id=organization.id,
        actor_role=organization.role,
        summary=f"Created NGO assistance request '{req.title}' ({req.assistance_type})",
    )
    db.commit()
    db.refresh(req)
    return {"id": req.id, "title": req.title, "status": req.status, "assistance_type": req.assistance_type}


@router.get("/assistance-requests")
def list_assistance_requests(
    mine_only: bool = Query(default=False),
    status: str | None = Query(default=None, max_length=30),
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    query = db.query(NgoAssistanceRequest, Organization).join(
        Organization, NgoAssistanceRequest.ngo_organization_id == Organization.id
    )
    if mine_only:
        query = query.filter(NgoAssistanceRequest.ngo_organization_id == organization.id)
    elif not organization.is_verified and organization.role != ROLE_NGO:
        return {"total": 0, "requests": []}
    if status:
        query = query.filter(NgoAssistanceRequest.status == status.strip().upper())

    rows = query.order_by(NgoAssistanceRequest.id.desc()).all()
    req_ids = [r.id for r, _ in rows]
    responses = (
        db.query(NgoAssistanceResponse, Organization)
        .join(Organization, NgoAssistanceResponse.responding_organization_id == Organization.id)
        .filter(NgoAssistanceResponse.request_id.in_(req_ids))
        .order_by(NgoAssistanceResponse.id.desc())
        .all()
    ) if req_ids else []
    resp_map: dict[int, list] = {}
    for resp, responder in responses:
        # Only reveal response details to the NGO owner or the responding org itself
        if organization.id in {
            responder.id,
            next((r.ngo_organization_id for r, _ in rows if r.id == resp.request_id), None),
        }:
            resp_map.setdefault(resp.request_id, []).append(
                {
                    "id": resp.id,
                    "responding_organization_id": responder.id,
                    "responding_organization_name": responder.name,
                    "responding_role": responder.role,
                    "offer_details": resp.offer_details,
                    "contact_name": resp.contact_name,
                    "contact_phone": resp.contact_phone,
                    "status": resp.status,
                    "created_at": resp.created_at,
                }
            )

    return {
        "total": len(rows),
        "requests": [
            {
                "id": r.id,
                "ngo_organization_id": ngo.id,
                "ngo_name": ngo.name,
                "ngo_verified": bool(ngo.is_verified),
                "assistance_type": r.assistance_type,
                "title": r.title,
                "description": r.description,
                "location": r.location,
                "city": r.city,
                "required_by_date": r.required_by_date,
                "urgency": r.urgency,
                "status": r.status,
                "accepted_response_id": r.accepted_response_id,
                "responses": resp_map.get(r.id, []),
                "created_at": r.created_at,
            }
            for r, ngo in rows
        ],
    }


@router.post("/assistance-requests/{request_id}/respond", status_code=201)
def respond_to_assistance_request(
    request_id: int,
    payload: AssistanceResponseCreate,
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    if not organization.is_verified or not organization.is_active:
        raise HTTPException(status_code=403, detail="Only verified organizations can respond to NGO assistance requests.")

    req = db.query(NgoAssistanceRequest).filter(NgoAssistanceRequest.id == request_id).first()
    if req is None:
        raise HTTPException(status_code=404, detail="NGO assistance request not found.")
    if req.ngo_organization_id == organization.id:
        raise HTTPException(status_code=400, detail="You cannot respond to your own assistance request.")
    if req.status in {"COMPLETED", "CANCELLED"}:
        raise HTTPException(status_code=409, detail="This request is closed.")

    resp = NgoAssistanceResponse(
        request_id=req.id,
        responding_organization_id=organization.id,
        offer_details=payload.offer_details.strip(),
        contact_name=payload.contact_name or organization.contact_person_name,
        contact_phone=payload.contact_phone or organization.phone,
        status="PENDING",
    )
    db.add(resp)
    if req.status == "OPEN":
        req.status = "RESPONDED"
    req.updated_at = _now()
    db.flush()

    notify_organization(
        db,
        organization_id=req.ngo_organization_id,
        event_type="NGO_ASSISTANCE_OFFER",
        title=f"Support offer on '{req.title}'",
        body=f"{organization.name} ({organization.role}) responded to your request.",
        entity_type="ngo_assistance_request",
        entity_id=req.id,
    )
    record_audit_event(
        db,
        action="NGO_ASSISTANCE_RESPONDED",
        entity_type="ngo_assistance_request",
        entity_id=req.id,
        organization_id=organization.id,
        actor_type="ORGANIZATION",
        actor_id=organization.id,
        actor_role=organization.role,
        summary=f"{organization.name} responded to NGO request #{req.id}",
    )
    db.commit()
    db.refresh(resp)
    return {"response_id": resp.id, "request_id": req.id, "status": resp.status, "request_status": req.status}


@router.post("/assistance-responses/{response_id}/{decision}")
def decide_assistance_response(
    response_id: int,
    decision: Literal["accept", "decline"],
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    resp = db.query(NgoAssistanceResponse).filter(NgoAssistanceResponse.id == response_id).first()
    if resp is None:
        raise HTTPException(status_code=404, detail="Response not found.")
    req = db.query(NgoAssistanceRequest).filter(NgoAssistanceRequest.id == resp.request_id).first()
    if req is None or req.ngo_organization_id != organization.id:
        raise HTTPException(status_code=403, detail="Only the requesting NGO can accept or decline this offer.")

    if decision == "accept":
        resp.status = "ACCEPTED"
        req.status = "ACCEPTED"
        req.accepted_response_id = resp.id
    else:
        resp.status = "DECLINED"
    req.updated_at = _now()

    notify_organization(
        db,
        organization_id=resp.responding_organization_id,
        event_type=f"NGO_OFFER_{resp.status}",
        title=f"Offer {resp.status.lower()} on '{req.title}'",
        body=f"{organization.name} {resp.status.lower()} your assistance offer.",
        entity_type="ngo_assistance_request",
        entity_id=req.id,
    )
    record_audit_event(
        db,
        action=f"NGO_OFFER_{resp.status}",
        entity_type="ngo_assistance_request",
        entity_id=req.id,
        organization_id=organization.id,
        actor_type="ORGANIZATION",
        actor_id=organization.id,
        actor_role=organization.role,
        summary=f"{resp.status} offer #{resp.id} on NGO request #{req.id}",
    )
    db.commit()
    return {"response_id": resp.id, "response_status": resp.status, "request_status": req.status}


@router.patch("/assistance-requests/{request_id}/status/{new_status}")
def update_assistance_status(
    request_id: int,
    new_status: Literal["IN_PROGRESS", "COMPLETED", "CANCELLED"],
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    req = db.query(NgoAssistanceRequest).filter(NgoAssistanceRequest.id == request_id).first()
    if req is None:
        raise HTTPException(status_code=404, detail="NGO assistance request not found.")
    if req.ngo_organization_id != organization.id:
        raise HTTPException(status_code=403, detail="Only the requesting NGO can update status.")
    req.status = new_status
    req.updated_at = _now()
    record_audit_event(
        db,
        action="NGO_ASSISTANCE_STATUS_CHANGED",
        entity_type="ngo_assistance_request",
        entity_id=req.id,
        organization_id=organization.id,
        actor_type="ORGANIZATION",
        actor_id=organization.id,
        actor_role=organization.role,
        summary=f"NGO request #{req.id} updated to {new_status}",
    )
    db.commit()
    return {"id": req.id, "status": req.status}


@router.get("/assistance-requests/{request_id}/messages")
def get_assistance_messages(
    request_id: int,
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    req = db.query(NgoAssistanceRequest).filter(NgoAssistanceRequest.id == request_id).first()
    if req is None:
        raise HTTPException(status_code=404, detail="NGO assistance request not found.")
    participants = {req.ngo_organization_id}
    for (rid,) in db.query(NgoAssistanceResponse.responding_organization_id).filter_by(request_id=request_id).all():
        participants.add(rid)
    if organization.id not in participants:
        raise HTTPException(status_code=403, detail="Only authorized participants can view these messages.")

    msgs = db.query(NgoAssistanceMessage).filter_by(request_id=request_id).order_by(NgoAssistanceMessage.id.asc()).all()
    org_map = {o.id: o.name for o in db.query(Organization).filter(Organization.id.in_(participants)).all()}
    return {
        "messages": [
            {
                "id": m.id,
                "sender_organization_id": m.sender_organization_id,
                "sender_name": org_map.get(m.sender_organization_id, "Organization"),
                "body": m.body,
                "created_at": m.created_at,
            }
            for m in msgs
        ]
    }


@router.post("/assistance-requests/{request_id}/messages", status_code=201)
def send_assistance_message(
    request_id: int,
    payload: AssistanceMessageCreate,
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    req = db.query(NgoAssistanceRequest).filter(NgoAssistanceRequest.id == request_id).first()
    if req is None:
        raise HTTPException(status_code=404, detail="NGO assistance request not found.")
    participants = {req.ngo_organization_id}
    for (rid,) in db.query(NgoAssistanceResponse.responding_organization_id).filter_by(request_id=request_id).all():
        participants.add(rid)
    if organization.id not in participants:
        raise HTTPException(status_code=403, detail="Only authorized participants can send messages.")

    msg = NgoAssistanceMessage(
        request_id=request_id,
        sender_organization_id=organization.id,
        body=payload.body.strip(),
    )
    db.add(msg)
    for pid in participants:
        if pid != organization.id:
            notify_organization(
                db,
                organization_id=pid,
                event_type="NGO_MESSAGE",
                title=f"New message on '{req.title}'",
                body=f"{organization.name}: {msg.body[:120]}",
                entity_type="ngo_assistance_request",
                entity_id=request_id,
            )
    db.commit()
    db.refresh(msg)
    return {"id": msg.id, "sender_organization_id": organization.id, "sender_name": organization.name, "body": msg.body, "created_at": msg.created_at}
