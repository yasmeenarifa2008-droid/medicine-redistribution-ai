from datetime import datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.constants import normalize_role
from app.database import get_db
from app.models.communication import (
    OrganizationConversation,
    OrganizationMessage,
    RequestMessage,
)
from app.models.medicine import MedicineBatch
from app.models.organization import Organization
from app.models.oxygen import OxygenOffer, OxygenRequest
from app.models.redistribution import RedistributionRequest
from app.models.redistribution_v2 import Allocation
from app.schemas.redistribution import RequestMessageCreate
from app.security import get_current_organization
from app.services.audit_service import record_audit_event
from app.services.notification_service import notify_organization

router = APIRouter(prefix="/api/messages", tags=["Communication"])

ALLOWED_ORG_CHAT_ROLES = {"PHARMACY", "HOSPITAL", "BLOOD_BANK", "NGO"}


def _now_utc_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _require_org_chat_role(organization: Organization) -> str:
    role = (organization.role or normalize_role(None, organization.organization_type) or "").upper()
    if role not in ALLOWED_ORG_CHAT_ROLES:
        raise HTTPException(
            status_code=403,
            detail="Organization messaging is restricted to PHARMACY, HOSPITAL, BLOOD_BANK, and NGO accounts.",
        )
    return role


def _canonical_pair(id1: int, id2: int) -> tuple[int, int]:
    return (id1, id2) if id1 < id2 else (id2, id1)


def _build_context_key(
    org_a_id: int,
    org_b_id: int,
    linked_entity_type: str | None,
    linked_entity_id: int | None,
) -> tuple[str, str]:
    if linked_entity_type == "request" and linked_entity_id:
        return "REDISTRIBUTION_REQUEST", f"request:{linked_entity_id}:{org_a_id}:{org_b_id}"
    if linked_entity_type == "oxygen_request" and linked_entity_id:
        return "OXYGEN_REQUEST", f"oxygen:{linked_entity_id}:{org_a_id}:{org_b_id}"
    return "DIRECT", f"direct:{org_a_id}:{org_b_id}"


def _safe_partner_summary(org: Organization) -> dict:
    return {
        "id": org.id,
        "name": org.name,
        "role": (org.role or normalize_role(None, org.organization_type) or "").upper(),
        "organization_type": org.organization_type,
        "city": org.city,
        "state": org.state,
        "location": org.location,
        "is_verified": bool(org.is_verified),
        "verification_status": org.verification_status or ("VERIFIED" if org.is_verified else "PENDING"),
    }


def _linked_entity_summary(
    db: Session,
    linked_entity_type: str | None,
    linked_entity_id: int | None,
) -> dict | None:
    if not linked_entity_type or not linked_entity_id:
        return None
    if linked_entity_type == "request":
        req = db.query(RedistributionRequest).filter(RedistributionRequest.id == linked_entity_id).first()
        if req is None:
            return None
        return {
            "type": "request",
            "id": req.id,
            "label": f"Redistribution Request #{req.id}",
            "medicine_name": req.medicine_name,
            "requested_quantity": req.requested_quantity,
            "status": req.status,
        }
    if linked_entity_type == "oxygen_request":
        ox = db.query(OxygenRequest).filter(OxygenRequest.id == linked_entity_id).first()
        if ox is None:
            return None
        return {
            "type": "oxygen_request",
            "id": ox.id,
            "label": f"Oxygen Request #{ox.id}",
            "cylinder_capacity": ox.cylinder_capacity,
            "fill_requirement": ox.fill_requirement,
            "required_quantity": ox.required_quantity,
            "status": ox.status,
        }
    return None


def _get_unread_count(
    db: Session,
    conv: OrganizationConversation,
    current_org_id: int,
) -> int:
    last_read_id = (
        conv.org_a_last_read_msg_id if current_org_id == conv.org_a_id else conv.org_b_last_read_msg_id
    ) or 0
    return (
        db.query(func.count(OrganizationMessage.id))
        .filter(
            OrganizationMessage.conversation_id == conv.id,
            OrganizationMessage.id > last_read_id,
            or_(
                OrganizationMessage.sender_organization_id.is_(None),
                OrganizationMessage.sender_organization_id != current_org_id,
            ),
        )
        .scalar()
        or 0
    )


def _authorize_conversation(
    db: Session,
    conversation_id: int,
    organization: Organization,
) -> OrganizationConversation:
    _require_org_chat_role(organization)
    conv = db.query(OrganizationConversation).filter(
        OrganizationConversation.id == conversation_id
    ).first()
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    if organization.id not in (conv.org_a_id, conv.org_b_id):
        raise HTTPException(
            status_code=403,
            detail="Only participating organizations can access this conversation.",
        )
    return conv


class ConversationCreatePayload(BaseModel):
    recipient_organization_id: int = Field(gt=0)
    linked_entity_type: Optional[Literal["request", "oxygen_request"]] = None
    linked_entity_id: Optional[int] = Field(default=None, gt=0)
    initial_message: Optional[str] = Field(default=None, max_length=2000)

    @field_validator("initial_message")
    @classmethod
    def strip_initial(cls, v: str | None) -> str | None:
        if v is None:
            return None
        stripped = v.strip()
        return stripped or None


class DirectMessageCreatePayload(BaseModel):
    body: str = Field(min_length=1, max_length=2000)

    @field_validator("body")
    @classmethod
    def strip_body(cls, v: str) -> str:
        stripped = v.strip()
        if not stripped:
            raise ValueError("Message cannot be empty or whitespace only.")
        return stripped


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


# ---- Central Organization-to-Organization Messaging Workspace ----

@router.get("/directory")
def get_messaging_directory(
    search: str | None = Query(default=None, max_length=120),
    role: str | None = Query(default=None, max_length=30),
    city: str | None = Query(default=None, max_length=100),
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    """Search registered organizations eligible for direct coordination messaging.

    Returns ONLY safe public fields (NO private emails, phone numbers, credentials, or internal IDs).
    Unverified organizations are explicitly marked so they are never mistaken for verified partners.
    """
    _require_org_chat_role(organization)
    query = db.query(Organization).filter(
        Organization.id != organization.id,
        Organization.is_active.is_(True),
        func.upper(Organization.role).in_(ALLOWED_ORG_CHAT_ROLES),
    )
    if role:
        role_upper = role.strip().upper()
        if role_upper not in ALLOWED_ORG_CHAT_ROLES:
            return {"total": 0, "organizations": []}
        query = query.filter(func.upper(Organization.role) == role_upper)
    if city:
        pattern = f"%{city.strip().lower()}%"
        query = query.filter(
            or_(
                func.lower(func.coalesce(Organization.city, "")).like(pattern),
                func.lower(func.coalesce(Organization.state, "")).like(pattern),
                func.lower(func.coalesce(Organization.location, "")).like(pattern),
            )
        )
    if search:
        pattern = f"%{search.strip().lower()}%"
        query = query.filter(
            or_(
                func.lower(Organization.name).like(pattern),
                func.lower(func.coalesce(Organization.city, "")).like(pattern),
                func.lower(func.coalesce(Organization.location, "")).like(pattern),
                func.lower(func.coalesce(Organization.organization_type, "")).like(pattern),
            )
        )

    rows = query.order_by(Organization.is_verified.desc(), Organization.name.asc()).limit(100).all()
    return {
        "total": len(rows),
        "organizations": [_safe_partner_summary(o) for o in rows],
    }


@router.get("/conversations")
def list_conversations(
    search: str | None = Query(default=None, max_length=120),
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    _require_org_chat_role(organization)
    convs = (
        db.query(OrganizationConversation)
        .filter(
            or_(
                OrganizationConversation.org_a_id == organization.id,
                OrganizationConversation.org_b_id == organization.id,
            )
        )
        .order_by(
            OrganizationConversation.last_message_at.desc().nullslast(),
            OrganizationConversation.id.desc(),
        )
        .all()
    )
    partner_ids = {
        c.org_b_id if c.org_a_id == organization.id else c.org_a_id for c in convs
    }
    org_map = (
        {o.id: o for o in db.query(Organization).filter(Organization.id.in_(partner_ids)).all()}
        if partner_ids
        else {}
    )
    search_lower = search.strip().lower() if search else ""
    items = []
    total_unread = 0
    for c in convs:
        pid = c.org_b_id if c.org_a_id == organization.id else c.org_a_id
        partner = org_map.get(pid)
        if not partner:
            continue
        if search_lower:
            hay = f"{partner.name} {partner.city or ''} {c.last_message_preview or ''}".lower()
            if search_lower not in hay:
                continue
        unread = _get_unread_count(db, c, organization.id)
        total_unread += unread
        items.append(
            {
                "id": c.id,
                "conversation_type": c.conversation_type,
                "linked_entity_type": c.linked_entity_type,
                "linked_entity_id": c.linked_entity_id,
                "linked_summary": _linked_entity_summary(db, c.linked_entity_type, c.linked_entity_id),
                "partner": _safe_partner_summary(partner),
                "last_message_preview": c.last_message_preview,
                "last_message_at": c.last_message_at,
                "unread_count": unread,
                "created_at": c.created_at,
            }
        )
    return {
        "total": len(items),
        "total_unread": total_unread,
        "conversations": items,
    }


@router.post("/conversations", status_code=201)
def create_or_get_conversation(
    payload: ConversationCreatePayload,
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    _require_org_chat_role(organization)
    if payload.recipient_organization_id == organization.id:
        raise HTTPException(status_code=400, detail="Cannot start a conversation with your own organization.")

    recipient = db.query(Organization).filter(
        Organization.id == payload.recipient_organization_id,
        Organization.is_active.is_(True),
    ).first()
    if recipient is None:
        raise HTTPException(status_code=404, detail="Recipient organization not found.")
    rec_role = (recipient.role or normalize_role(None, recipient.organization_type) or "").upper()
    if rec_role not in ALLOWED_ORG_CHAT_ROLES:
        raise HTTPException(status_code=403, detail="Recipient role cannot participate in organization messaging.")

    if bool(payload.linked_entity_type) != bool(payload.linked_entity_id):
        raise HTTPException(
            status_code=400,
            detail="Both linked_entity_type and linked_entity_id must be provided together.",
        )

    # Validate participant authorization when linking to a request or oxygen request
    if payload.linked_entity_type == "request" and payload.linked_entity_id:
        req = db.query(RedistributionRequest).filter(
            RedistributionRequest.id == payload.linked_entity_id
        ).first()
        if req is None:
            raise HTTPException(status_code=404, detail="Linked redistribution request not found.")
        parts = _authorized_participant_ids(db, req)
        if organization.id not in parts or recipient.id not in parts:
            raise HTTPException(
                status_code=403,
                detail="Both organizations must be authorized participants of the linked redistribution request.",
            )
    elif payload.linked_entity_type == "oxygen_request" and payload.linked_entity_id:
        ox = db.query(OxygenRequest).filter(OxygenRequest.id == payload.linked_entity_id).first()
        if ox is None:
            raise HTTPException(status_code=404, detail="Linked oxygen request not found.")
        ox_parts = {ox.requesting_hospital_id}
        for (sid,) in db.query(OxygenOffer.supplying_hospital_id).filter_by(request_id=ox.id).all():
            ox_parts.add(sid)
        if organization.id not in ox_parts or recipient.id not in ox_parts:
            raise HTTPException(
                status_code=403,
                detail="Both hospitals must be authorized participants of the linked oxygen request.",
            )

    org_a_id, org_b_id = _canonical_pair(organization.id, recipient.id)
    conv_type, context_key = _build_context_key(
        org_a_id, org_b_id, payload.linked_entity_type, payload.linked_entity_id
    )

    conv = db.query(OrganizationConversation).filter(
        OrganizationConversation.context_key == context_key
    ).first()
    created = False
    if conv is None:
        conv = OrganizationConversation(
            context_key=context_key,
            org_a_id=org_a_id,
            org_b_id=org_b_id,
            conversation_type=conv_type,
            linked_entity_type=payload.linked_entity_type,
            linked_entity_id=payload.linked_entity_id,
        )
        db.add(conv)
        try:
            db.flush()
            created = True
        except IntegrityError:
            db.rollback()
            conv = db.query(OrganizationConversation).filter(
                OrganizationConversation.context_key == context_key
            ).first()
            if conv is None:
                raise HTTPException(status_code=409, detail="Could not create conversation due to a conflict.")

    if created:
        record_audit_event(
            db,
            action="ORG_CONVERSATION_CREATED",
            entity_type="organization_conversation",
            entity_id=conv.id,
            organization_id=organization.id,
            actor_type="ORGANIZATION",
            actor_id=organization.id,
            actor_role=organization.role,
            summary=f"Opened {conv_type} conversation #{conv.id} with org #{recipient.id}",
        )
        if not payload.initial_message:
            notify_organization(
                db,
                organization_id=recipient.id,
                event_type="NEW_CONVERSATION",
                title=f"New conversation from {organization.name}",
                body=f"{organization.name} opened a coordination thread with your organization.",
                entity_type="organization_conversation",
                entity_id=conv.id,
            )

    if payload.initial_message:
        now = _now_utc_naive()
        msg = OrganizationMessage(
            conversation_id=conv.id,
            sender_organization_id=organization.id,
            message_type="TEXT",
            body=payload.initial_message,
            created_at=now,
        )
        db.add(msg)
        db.flush()
        conv.last_message_preview = msg.body[:220]
        conv.last_message_at = now
        conv.updated_at = now
        if organization.id == conv.org_a_id:
            conv.org_a_last_read_msg_id = msg.id
        else:
            conv.org_b_last_read_msg_id = msg.id
        notify_organization(
            db,
            organization_id=recipient.id,
            event_type="ORG_MESSAGE",
            title=f"New message from {organization.name}",
            body=msg.body[:120],
            entity_type="organization_conversation",
            entity_id=conv.id,
        )
        record_audit_event(
            db,
            action="ORG_MESSAGE_SENT",
            entity_type="organization_conversation",
            entity_id=conv.id,
            organization_id=organization.id,
            actor_type="ORGANIZATION",
            actor_id=organization.id,
            actor_role=organization.role,
            summary=f"Sent message #{msg.id} in conversation #{conv.id}",
        )

    db.commit()
    db.refresh(conv)
    return {
        "id": conv.id,
        "created": created,
        "conversation_type": conv.conversation_type,
        "linked_entity_type": conv.linked_entity_type,
        "linked_entity_id": conv.linked_entity_id,
        "linked_summary": _linked_entity_summary(db, conv.linked_entity_type, conv.linked_entity_id),
        "partner": _safe_partner_summary(recipient),
        "last_message_preview": conv.last_message_preview,
        "last_message_at": conv.last_message_at,
        "unread_count": _get_unread_count(db, conv, organization.id),
    }


@router.get("/conversations/{conversation_id}")
def get_conversation_detail(
    conversation_id: int,
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    conv = _authorize_conversation(db, conversation_id, organization)
    partner_id = conv.org_b_id if conv.org_a_id == organization.id else conv.org_a_id
    partner = db.query(Organization).filter(Organization.id == partner_id).first()
    partner_last_read_id = (
        conv.org_b_last_read_msg_id if conv.org_a_id == organization.id else conv.org_a_last_read_msg_id
    ) or 0

    msgs = (
        db.query(OrganizationMessage)
        .filter(OrganizationMessage.conversation_id == conv.id)
        .order_by(OrganizationMessage.id.asc())
        .all()
    )
    name_map = {organization.id: organization.name}
    if partner:
        name_map[partner.id] = partner.name

    return {
        "id": conv.id,
        "conversation_type": conv.conversation_type,
        "linked_entity_type": conv.linked_entity_type,
        "linked_entity_id": conv.linked_entity_id,
        "linked_summary": _linked_entity_summary(db, conv.linked_entity_type, conv.linked_entity_id),
        "partner": _safe_partner_summary(partner) if partner else None,
        "unread_count": _get_unread_count(db, conv, organization.id),
        "messages": [
            {
                "id": m.id,
                "conversation_id": m.conversation_id,
                "sender_organization_id": m.sender_organization_id,
                "sender_name": name_map.get(m.sender_organization_id, "MedConnect System"),
                "message_type": m.message_type,
                "body": m.body,
                "created_at": m.created_at,
                "is_mine": m.sender_organization_id == organization.id,
                "is_read_by_partner": (
                    m.sender_organization_id == organization.id and m.id <= partner_last_read_id
                ),
            }
            for m in msgs
        ],
    }


@router.post("/conversations/{conversation_id}/messages", status_code=201)
def send_conversation_message(
    conversation_id: int,
    payload: DirectMessageCreatePayload,
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    conv = _authorize_conversation(db, conversation_id, organization)
    partner_id = conv.org_b_id if conv.org_a_id == organization.id else conv.org_a_id

    now = _now_utc_naive()
    msg = OrganizationMessage(
        conversation_id=conv.id,
        sender_organization_id=organization.id,
        message_type="TEXT",
        body=payload.body,
        created_at=now,
    )
    db.add(msg)
    db.flush()

    conv.last_message_preview = msg.body[:220]
    conv.last_message_at = now
    conv.updated_at = now
    if organization.id == conv.org_a_id:
        conv.org_a_last_read_msg_id = msg.id
    else:
        conv.org_b_last_read_msg_id = msg.id

    notify_organization(
        db,
        organization_id=partner_id,
        event_type="ORG_MESSAGE",
        title=f"New message from {organization.name}",
        body=msg.body[:120],
        entity_type="organization_conversation",
        entity_id=conv.id,
    )
    record_audit_event(
        db,
        action="ORG_MESSAGE_SENT",
        entity_type="organization_conversation",
        entity_id=conv.id,
        organization_id=organization.id,
        actor_type="ORGANIZATION",
        actor_id=organization.id,
        actor_role=organization.role,
        summary=f"Sent message #{msg.id} in conversation #{conv.id}",
    )
    db.commit()
    db.refresh(msg)
    return {
        "id": msg.id,
        "conversation_id": msg.conversation_id,
        "sender_organization_id": organization.id,
        "sender_name": organization.name,
        "message_type": msg.message_type,
        "body": msg.body,
        "created_at": msg.created_at,
        "is_mine": True,
        "is_read_by_partner": False,
    }


@router.post("/conversations/{conversation_id}/read")
def mark_conversation_read(
    conversation_id: int,
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    conv = _authorize_conversation(db, conversation_id, organization)
    max_msg_id = (
        db.query(func.coalesce(func.max(OrganizationMessage.id), 0))
        .filter(OrganizationMessage.conversation_id == conv.id)
        .scalar()
        or 0
    )
    if organization.id == conv.org_a_id:
        conv.org_a_last_read_msg_id = max(conv.org_a_last_read_msg_id or 0, max_msg_id)
    else:
        conv.org_b_last_read_msg_id = max(conv.org_b_last_read_msg_id or 0, max_msg_id)
    conv.updated_at = _now_utc_naive()
    db.commit()
    return {"conversation_id": conv.id, "unread_count": 0, "last_read_message_id": max_msg_id}
