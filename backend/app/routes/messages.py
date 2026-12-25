from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.communication import RequestMessage
from app.models.medicine import MedicineBatch
from app.models.organization import Organization
from app.models.redistribution import RedistributionRequest
from app.models.redistribution_v2 import Allocation
from app.schemas.redistribution import RequestMessageCreate
from app.security import get_current_organization
from app.services.notification_service import notify_organization

router = APIRouter(prefix="/api/messages", tags=["Communication"])


def _authorized_participant_ids(db: Session, request: RedistributionRequest) -> set[int]:
    ids = {request.requesting_organization_id}
    if request.batch_id:
        batch = db.query(MedicineBatch.organization_id).filter(
            MedicineBatch.id == request.batch_id
        ).first()
        if batch and batch[0]:
            ids.add(batch[0])
    offer_orgs = (
        db.query(Allocation.offering_organization_id)
        .filter(Allocation.request_id == request.id)
        .distinct()
        .all()
    )
    for (oid,) in offer_orgs:
        if oid:
            ids.add(oid)
    return ids


@router.get("/requests/{request_id}")
def get_request_messages(
    request_id: int,
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    req = db.query(RedistributionRequest).filter(
        RedistributionRequest.id == request_id
    ).first()
    if req is None:
        raise HTTPException(status_code=404, detail="Request not found.")

    participant_ids = _authorized_participant_ids(db, req)
    if organization.id not in participant_ids:
        raise HTTPException(
            status_code=403,
            detail="Only authorized participants of this request can view its messages.",
        )

    messages = (
        db.query(RequestMessage)
        .filter(RequestMessage.request_id == request_id)
        .order_by(RequestMessage.id.asc())
        .all()
    )
    org_map = {
        o.id: o
        for o in db.query(Organization).filter(Organization.id.in_(participant_ids)).all()
    }

    return {
        "request_id": request_id,
        "participants": [
            {
                "id": o.id,
                "name": o.name,
                "role": o.role,
                "location": o.location,
                "contact_person_name": o.contact_person_name,
                "contact_email": o.contact_email,
                "phone": o.phone,
            }
            for o in org_map.values()
        ],
        "messages": [
            {
                "id": m.id,
                "request_id": m.request_id,
                "allocation_id": m.allocation_id,
                "transfer_id": m.transfer_id,
                "sender_organization_id": m.sender_organization_id,
                "sender_name": org_map[m.sender_organization_id].name
                if m.sender_organization_id in org_map
                else "MedConnect System",
                "message_type": m.message_type,
                "body": m.body,
                "metadata_json": m.metadata_json,
                "created_at": m.created_at,
            }
            for m in messages
        ],
    }


@router.post("/requests/{request_id}", status_code=201)
def send_request_message(
    request_id: int,
    payload: RequestMessageCreate,
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    req = db.query(RedistributionRequest).filter(
        RedistributionRequest.id == request_id
    ).first()
    if req is None:
        raise HTTPException(status_code=404, detail="Request not found.")

    participant_ids = _authorized_participant_ids(db, req)
    if organization.id not in participant_ids:
        raise HTTPException(
            status_code=403,
            detail="Only authorized participants can post messages on this request.",
        )

    msg = RequestMessage(
        request_id=request_id,
        allocation_id=payload.allocation_id,
        transfer_id=payload.transfer_id,
        sender_organization_id=organization.id,
        message_type="CHAT",
        body=payload.body.strip(),
    )
    db.add(msg)
    db.flush()

    for pid in participant_ids:
        if pid != organization.id:
            notify_organization(
                db,
                organization_id=pid,
                event_type="NEW_MESSAGE",
                title=f"New message on request #{request_id}",
                body=f"{organization.name}: {msg.body[:120]}",
                entity_type="request",
                entity_id=request_id,
            )

    db.commit()
    db.refresh(msg)
    return {
        "id": msg.id,
        "request_id": msg.request_id,
        "sender_organization_id": organization.id,
        "sender_name": organization.name,
        "message_type": msg.message_type,
        "body": msg.body,
        "created_at": msg.created_at,
    }
