import re
from datetime import datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.constants import (
    ROLE_HOSPITAL,
    ROLE_SPECIALIST,
    SPEC_ACCEPTED,
    SPEC_AWAITING_HOSPITAL_CONFIRMATION,
    SPEC_CANCELLED,
    SPEC_COMPLETED,
    SPEC_DECLINED,
    SPEC_ENGAGEMENT_CONFIRMED,
    SPEC_IN_PROGRESS,
    SPEC_MATCHES_FOUND,
    SPEC_OPEN,
    SUPPORTED_LANGUAGE_CODES,
    VERIFICATION_PENDING,
    VERIFICATION_REJECTED,
    VERIFICATION_VERIFIED,
)
from app.database import get_db
from app.models.organization import Organization
from app.models.specialist import (
    SpecialistEngagementLog,
    SpecialistProfile,
    SpecialistRequest,
    SpecialistResponse,
    SpecialistSession,
)
from app.security import (
    SESSION_TTL_SECONDS,
    bearer_scheme,
    create_specialist_session_token,
    get_current_organization,
    get_current_specialist,
    hash_password,
    require_admin_access,
    token_digest,
    verify_password,
)
from app.services.audit_service import record_audit_event
from app.services.notification_service import notify_organization

router = APIRouter(prefix="/api/specialists", tags=["Emergency Specialist Coordination"])
admin_specialists_router = APIRouter(prefix="/api/admin/specialists", tags=["Admin specialist review"])


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _log_transition(
    db: Session,
    *,
    request_id: int,
    actor_type: str,
    actor_id: int | None,
    from_status: str | None,
    to_status: str,
    note: str | None = None,
) -> None:
    db.add(
        SpecialistEngagementLog(
            request_id=request_id,
            actor_type=actor_type,
            actor_id=actor_id,
            from_status=from_status,
            to_status=to_status,
            note=note[:300] if note else None,
        )
    )


class SpecialistRegister(BaseModel):
    email: str = Field(min_length=5, max_length=150)
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=150)
    medical_registration_number: str = Field(min_length=3, max_length=80)
    registration_authority: str = Field(min_length=2, max_length=150)
    specialty: str = Field(min_length=2, max_length=120)
    subspecialty: Optional[str] = Field(default=None, max_length=120)
    qualifications: str = Field(min_length=2, max_length=250)
    years_experience: Optional[int] = Field(default=None, ge=0, le=80)
    hospital_organization_id: Optional[int] = Field(default=None, gt=0)
    designation: Optional[str] = Field(default=None, max_length=120)
    contact_phone: Optional[str] = Field(default=None, max_length=30)
    supports_remote: bool = True
    supports_in_person: bool = True
    city: Optional[str] = Field(default=None, max_length=100)
    state: Optional[str] = Field(default=None, max_length=100)
    languages_spoken: Optional[str] = Field(default=None, max_length=200)
    services_offered: Optional[str] = Field(default=None, max_length=500)
    preferred_language: str = Field(default="en", max_length=10)

    @field_validator("email")
    @classmethod
    def norm_email(cls, v: str) -> str:
        c = v.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", c):
            raise ValueError("Enter a valid email address")
        return c

    @field_validator("preferred_language")
    @classmethod
    def val_lang(cls, v: str) -> str:
        c = v.strip().lower()
        return c if c in SUPPORTED_LANGUAGE_CODES else "en"


class SpecialistLogin(BaseModel):
    email: str = Field(min_length=5, max_length=150)
    password: str = Field(min_length=1, max_length=128)


class SpecialistProfilePatch(BaseModel):
    availability_status: Optional[Literal["AVAILABLE", "ON_CALL", "BUSY", "UNAVAILABLE"]] = None
    supports_remote: Optional[bool] = None
    supports_in_person: Optional[bool] = None
    contact_phone: Optional[str] = Field(default=None, max_length=30)
    city: Optional[str] = Field(default=None, max_length=100)
    state: Optional[str] = Field(default=None, max_length=100)
    languages_spoken: Optional[str] = Field(default=None, max_length=200)
    services_offered: Optional[str] = Field(default=None, max_length=500)
    preferred_language: Optional[str] = Field(default=None, max_length=10)


class SpecialistRequestCreate(BaseModel):
    specialty: str = Field(min_length=2, max_length=120)
    subspecialty: Optional[str] = Field(default=None, max_length=120)
    assistance_type: str = Field(min_length=2, max_length=120)
    emergency_level: Literal["LOW", "NORMAL", "HIGH", "CRITICAL"] = "HIGH"
    required_by: Optional[datetime] = None
    consultation_mode: Literal["REMOTE", "IN_PERSON", "EITHER"] = "EITHER"
    location: Optional[str] = Field(default=None, max_length=150)
    city: Optional[str] = Field(default=None, max_length=100)
    case_context: str = Field(min_length=5, max_length=1000)
    authorized_contact_name: Optional[str] = Field(default=None, max_length=120)
    authorized_contact_phone: Optional[str] = Field(default=None, max_length=30)
    patient_consent_confirmed: bool = False


class SpecialistResponseCreate(BaseModel):
    decision: Literal["ACCEPTED", "DECLINED", "CLARIFICATION_REQUESTED"]
    availability_note: Optional[str] = Field(default=None, max_length=250)
    proposed_time: Optional[datetime] = None
    proposed_fee_amount: Optional[float] = Field(default=None, ge=0)
    service_type: Optional[str] = Field(default=None, max_length=120)
    notes: Optional[str] = Field(default=None, max_length=1000)


class ConfirmEngagementPayload(BaseModel):
    agreed_fee_amount: Optional[float] = Field(default=None, ge=0)
    payment_responsibility: Optional[str] = Field(default=None, max_length=120)
    invoice_reference: Optional[str] = Field(default=None, max_length=120)
    notes: Optional[str] = Field(default=None, max_length=500)


class PaymentStatusPayload(BaseModel):
    payment_status: Literal["NOT_PROPOSED", "PROPOSED", "AGREED", "INVOICED", "PAID_EXTERNALLY", "WAIVED"]
    invoice_reference: Optional[str] = Field(default=None, max_length=120)


def _serialize_specialist(sp: SpecialistProfile, hosp: Organization | None, reveal_contact: bool = False) -> dict:
    return {
        "id": sp.id,
        "full_name": sp.full_name,
        "role": ROLE_SPECIALIST,
        "specialty": sp.specialty,
        "subspecialty": sp.subspecialty,
        "qualifications": sp.qualifications,
        "years_experience": sp.years_experience,
        "medical_registration_number": sp.medical_registration_number if reveal_contact or sp.verification_status == VERIFICATION_VERIFIED else None,
        "registration_authority": sp.registration_authority,
        "verification_status": sp.verification_status,
        "is_verified": sp.verification_status == VERIFICATION_VERIFIED,
        "hospital_organization_id": sp.hospital_organization_id,
        "hospital_name": hosp.name if hosp else None,
        "hospital_affiliation_verified": bool(sp.hospital_affiliation_verified),
        "designation": sp.designation,
        "availability_status": sp.availability_status,
        "supports_remote": bool(sp.supports_remote),
        "supports_in_person": bool(sp.supports_in_person),
        "city": sp.city,
        "state": sp.state,
        "languages_spoken": sp.languages_spoken,
        "services_offered": sp.services_offered,
        "contact_email": sp.email if reveal_contact else None,
        "contact_phone": sp.contact_phone if reveal_contact else None,
        "preferred_language": sp.preferred_language,
        "updated_at": sp.updated_at,
    }


def _match_explanation(sp: SpecialistProfile, req: SpecialistRequest) -> tuple[int, list[str]]:
    score = 0
    reasons: list[str] = []
    if sp.specialty.strip().lower() == req.specialty.strip().lower():
        score += 50
        reasons.append(f"Exact specialty match: {sp.specialty}")
    elif req.specialty.strip().lower() in sp.specialty.strip().lower():
        score += 25
        reasons.append(f"Related specialty: {sp.specialty}")

    if req.subspecialty and sp.subspecialty and req.subspecialty.strip().lower() == sp.subspecialty.strip().lower():
        score += 20
        reasons.append(f"Subspecialty match: {sp.subspecialty}")

    if sp.verification_status == VERIFICATION_VERIFIED:
        score += 15
        reasons.append("Credentials verified by platform admin")
    if sp.hospital_affiliation_verified:
        score += 10
        reasons.append("Hospital affiliation verified")

    if sp.availability_status == "AVAILABLE":
        score += 15
        reasons.append("Currently marked AVAILABLE")
    elif sp.availability_status == "ON_CALL":
        score += 10
        reasons.append("Currently marked ON_CALL")

    if req.consultation_mode == "REMOTE" and sp.supports_remote:
        score += 10
        reasons.append("Supports remote consultation")
    elif req.consultation_mode == "IN_PERSON" and sp.supports_in_person:
        score += 10
        reasons.append("Supports in-person assistance")
    elif req.consultation_mode == "EITHER":
        score += 5
        reasons.append("Consultation mode flexible")

    if req.city and sp.city and req.city.strip().lower() == sp.city.strip().lower():
        score += 10
        reasons.append(f"Located in same city: {sp.city}")

    return score, reasons


# ---- Specialist Account Auth ----

@router.post("/register", status_code=201)
def register_specialist(payload: SpecialistRegister, db: Session = Depends(get_db)):
    if db.query(SpecialistProfile.id).filter(func.lower(SpecialistProfile.email) == payload.email).first():
        raise HTTPException(status_code=409, detail="A specialist account with this email already exists.")

    if payload.hospital_organization_id is not None:
        hosp = db.query(Organization).filter(
            Organization.id == payload.hospital_organization_id,
            Organization.role == ROLE_HOSPITAL,
        ).first()
        if hosp is None:
            raise HTTPException(status_code=404, detail="Affiliated hospital organization not found.")

    sp = SpecialistProfile(
        email=payload.email,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name.strip(),
        role=ROLE_SPECIALIST,
        medical_registration_number=payload.medical_registration_number.strip(),
        registration_authority=payload.registration_authority.strip(),
        verification_status=VERIFICATION_PENDING,
        specialty=payload.specialty.strip(),
        subspecialty=payload.subspecialty.strip() if payload.subspecialty else None,
        qualifications=payload.qualifications.strip(),
        years_experience=payload.years_experience,
        hospital_organization_id=payload.hospital_organization_id,
        hospital_affiliation_verified=False,
        designation=payload.designation.strip() if payload.designation else None,
        contact_phone=payload.contact_phone.strip() if payload.contact_phone else None,
        supports_remote=payload.supports_remote,
        supports_in_person=payload.supports_in_person,
        city=payload.city.strip() if payload.city else None,
        state=payload.state.strip() if payload.state else None,
        languages_spoken=payload.languages_spoken,
        services_offered=payload.services_offered,
        preferred_language=payload.preferred_language,
        is_active=True,
    )
    db.add(sp)
    db.flush()
    record_audit_event(
        db,
        action="SPECIALIST_REGISTERED",
        entity_type="specialist",
        entity_id=sp.id,
        organization_id=sp.hospital_organization_id,
        actor_type="SPECIALIST",
        actor_id=sp.id,
        actor_role=ROLE_SPECIALIST,
        summary=f"Registered specialist {sp.full_name} ({sp.specialty}) pending verification",
    )
    db.commit()
    db.refresh(sp)
    return {
        "specialist_id": sp.id,
        "verification_status": sp.verification_status,
        "message": (
            "Specialist registration submitted. Credentials and hospital affiliation "
            "must be verified by a platform administrator before participating in "
            "emergency specialist coordination."
        ),
    }


@router.post("/login")
def login_specialist(payload: SpecialistLogin, db: Session = Depends(get_db)):
    sp = db.query(SpecialistProfile).filter(
        func.lower(SpecialistProfile.email) == payload.email.strip().lower()
    ).first()
    if sp is None or not verify_password(payload.password, sp.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    if not sp.is_active:
        raise HTTPException(status_code=403, detail="This specialist account is inactive.")

    hosp = db.query(Organization).filter(Organization.id == sp.hospital_organization_id).first() if sp.hospital_organization_id else None
    token = create_specialist_session_token(db, sp)
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": SESSION_TTL_SECONDS,
        "specialist": _serialize_specialist(sp, hosp, reveal_contact=True),
    }


@router.get("/me")
def get_my_specialist_profile(
    sp: SpecialistProfile = Depends(get_current_specialist),
    db: Session = Depends(get_db),
):
    hosp = db.query(Organization).filter(Organization.id == sp.hospital_organization_id).first() if sp.hospital_organization_id else None
    return _serialize_specialist(sp, hosp, reveal_contact=True)


@router.patch("/me")
def update_my_specialist_profile(
    payload: SpecialistProfilePatch,
    sp: SpecialistProfile = Depends(get_current_specialist),
    db: Session = Depends(get_db),
):
    for field in (
        "availability_status",
        "supports_remote",
        "supports_in_person",
        "contact_phone",
        "city",
        "state",
        "languages_spoken",
        "services_offered",
        "preferred_language",
    ):
        val = getattr(payload, field)
        if val is not None:
            setattr(sp, field, val)
    sp.updated_at = _now()
    db.commit()
    db.refresh(sp)
    hosp = db.query(Organization).filter(Organization.id == sp.hospital_organization_id).first() if sp.hospital_organization_id else None
    return _serialize_specialist(sp, hosp, reveal_contact=True)


@router.post("/logout")
def logout_specialist(
    sp: SpecialistProfile = Depends(get_current_specialist),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
):
    if credentials:
        db.query(SpecialistSession).filter(
            SpecialistSession.specialist_id == sp.id,
            SpecialistSession.token_hash == token_digest(credentials.credentials),
        ).delete(synchronize_session=False)
        db.commit()
    return {"message": "Specialist session ended"}


# ---- Discovery & Matching (Hospital side) ----

@router.get("/directory")
def search_specialists(
    specialty: str | None = Query(default=None, max_length=120),
    city: str | None = Query(default=None, max_length=100),
    mode: str | None = Query(default=None, max_length=20),
    verified_only: bool = Query(default=True),
    db: Session = Depends(get_db),
    org: Organization = Depends(get_current_organization),
):
    query = db.query(SpecialistProfile).filter(SpecialistProfile.is_active.is_(True))
    if verified_only:
        query = query.filter(SpecialistProfile.verification_status == VERIFICATION_VERIFIED)
    if specialty:
        query = query.filter(SpecialistProfile.specialty.ilike(f"%{specialty.strip()}%"))
    if city:
        query = query.filter(SpecialistProfile.city.ilike(f"%{city.strip()}%"))
    if mode and mode.upper() == "REMOTE":
        query = query.filter(SpecialistProfile.supports_remote.is_(True))
    elif mode and mode.upper() == "IN_PERSON":
        query = query.filter(SpecialistProfile.supports_in_person.is_(True))

    sps = query.order_by(SpecialistProfile.full_name).all()
    hosp_ids = {s.hospital_organization_id for s in sps if s.hospital_organization_id}
    hosp_map = {h.id: h for h in db.query(Organization).filter(Organization.id.in_(hosp_ids)).all()} if hosp_ids else {}

    return {
        "total": len(sps),
        "safety_notice": (
            "Directory results identify verified professionals only. MedConnect does NOT "
            "diagnose, prescribe, assign specialists, or determine clinical suitability."
        ),
        "specialists": [
            _serialize_specialist(
                s,
                hosp_map.get(s.hospital_organization_id),
                reveal_contact=(org.role == ROLE_HOSPITAL and s.verification_status == VERIFICATION_VERIFIED),
            )
            for s in sps
        ],
    }


@router.post("/requests", status_code=201)
def create_specialist_request(
    payload: SpecialistRequestCreate,
    db: Session = Depends(get_db),
    hospital: Organization = Depends(get_current_organization),
):
    if hospital.role != ROLE_HOSPITAL:
        raise HTTPException(status_code=403, detail="Only hospital accounts can create emergency specialist requests.")
    if not hospital.is_verified or not hospital.is_active:
        raise HTTPException(status_code=403, detail="Hospital verification is required before submitting specialist requests.")

    req = SpecialistRequest(
        requesting_hospital_id=hospital.id,
        specialty=payload.specialty.strip(),
        subspecialty=payload.subspecialty.strip() if payload.subspecialty else None,
        assistance_type=payload.assistance_type.strip(),
        emergency_level=payload.emergency_level,
        required_by=payload.required_by,
        consultation_mode=payload.consultation_mode,
        location=payload.location or hospital.location,
        city=payload.city or hospital.city,
        case_context=payload.case_context.strip(),
        authorized_contact_name=payload.authorized_contact_name or hospital.contact_person_name,
        authorized_contact_phone=payload.authorized_contact_phone or hospital.phone,
        patient_consent_confirmed=payload.patient_consent_confirmed,
        status=SPEC_OPEN,
    )
    db.add(req)
    db.flush()

    # Deterministic match discovery (recommendations only — never auto-assigns!)
    candidates = db.query(SpecialistProfile).filter(
        SpecialistProfile.is_active.is_(True),
        SpecialistProfile.verification_status == VERIFICATION_VERIFIED,
    ).all()
    matched_count = 0
    for sp in candidates:
        score, _ = _match_explanation(sp, req)
        if score >= 50:
            matched_count += 1

    if matched_count > 0:
        req.status = SPEC_MATCHES_FOUND
        _log_transition(
            db,
            request_id=req.id,
            actor_type="SYSTEM",
            actor_id=None,
            from_status=SPEC_OPEN,
            to_status=SPEC_MATCHES_FOUND,
            note=f"Found {matched_count} verified candidate match(es) requiring human review.",
        )
    else:
        _log_transition(
            db,
            request_id=req.id,
            actor_type="ORGANIZATION",
            actor_id=hospital.id,
            from_status=None,
            to_status=SPEC_OPEN,
            note="Emergency specialist request created.",
        )

    record_audit_event(
        db,
        action="SPECIALIST_REQUEST_CREATED",
        entity_type="specialist_request",
        entity_id=req.id,
        organization_id=hospital.id,
        actor_type="ORGANIZATION",
        actor_id=hospital.id,
        actor_role=hospital.role,
        summary=f"Created {req.emergency_level} specialist request for {req.specialty}",
    )
    db.commit()
    db.refresh(req)
    return {
        "id": req.id,
        "status": req.status,
        "matched_candidates": matched_count,
        "specialty": req.specialty,
        "safety_notice": (
            "Candidate matches are informational recommendations only. Qualified hospital "
            "authorities must verify credentials and confirm any engagement."
        ),
    }


@router.get("/requests/hospital")
def list_hospital_specialist_requests(
    db: Session = Depends(get_db),
    hospital: Organization = Depends(get_current_organization),
):
    if hospital.role != ROLE_HOSPITAL:
        raise HTTPException(status_code=403, detail="Only hospitals can view their specialist requests.")

    reqs = (
        db.query(SpecialistRequest)
        .filter(SpecialistRequest.requesting_hospital_id == hospital.id)
        .order_by(SpecialistRequest.id.desc())
        .all()
    )
    req_ids = [r.id for r in reqs]
    responses = (
        db.query(SpecialistResponse, SpecialistProfile)
        .join(SpecialistProfile, SpecialistResponse.specialist_id == SpecialistProfile.id)
        .filter(SpecialistResponse.request_id.in_(req_ids))
        .all()
    ) if req_ids else []
    resp_by_req: dict[int, list] = {}
    for resp, sp in responses:
        resp_by_req.setdefault(resp.request_id, []).append(
            {
                "id": resp.id,
                "specialist_id": sp.id,
                "specialist_name": sp.full_name,
                "specialty": sp.specialty,
                "verification_status": sp.verification_status,
                "decision": resp.decision,
                "availability_note": resp.availability_note,
                "proposed_time": resp.proposed_time,
                "proposed_fee_amount": resp.proposed_fee_amount,
                "agreed_fee_amount": resp.agreed_fee_amount,
                "fee_currency": resp.fee_currency,
                "payment_responsibility": resp.payment_responsibility,
                "payment_status": resp.payment_status,
                "invoice_reference": resp.invoice_reference,
                "hospital_confirmed": bool(resp.hospital_confirmed),
                "engagement_status": resp.engagement_status,
                "notes": resp.notes,
                "contact_phone": sp.contact_phone if sp.verification_status == VERIFICATION_VERIFIED else None,
                "contact_email": sp.email if sp.verification_status == VERIFICATION_VERIFIED else None,
                "created_at": resp.created_at,
            }
        )

    return {
        "total": len(reqs),
        "requests": [
            {
                "id": r.id,
                "specialty": r.specialty,
                "subspecialty": r.subspecialty,
                "assistance_type": r.assistance_type,
                "emergency_level": r.emergency_level,
                "consultation_mode": r.consultation_mode,
                "city": r.city,
                "case_context": r.case_context,
                "patient_consent_confirmed": bool(r.patient_consent_confirmed),
                "status": r.status,
                "confirmed_specialist_id": r.confirmed_specialist_id,
                "responses": resp_by_req.get(r.id, []),
                "created_at": r.created_at,
            }
            for r in reqs
        ],
    }


@router.get("/requests/{request_id}/matches")
def get_request_matches(
    request_id: int,
    db: Session = Depends(get_db),
    hospital: Organization = Depends(get_current_organization),
):
    req = db.query(SpecialistRequest).filter(
        SpecialistRequest.id == request_id,
        SpecialistRequest.requesting_hospital_id == hospital.id,
    ).first()
    if req is None:
        raise HTTPException(status_code=404, detail="Specialist request not found.")

    sps = db.query(SpecialistProfile).filter(
        SpecialistProfile.is_active.is_(True),
        SpecialistProfile.verification_status == VERIFICATION_VERIFIED,
    ).all()
    hosp_ids = {s.hospital_organization_id for s in sps if s.hospital_organization_id}
    hosp_map = {h.id: h for h in db.query(Organization).filter(Organization.id.in_(hosp_ids)).all()} if hosp_ids else {}

    ranked = []
    for sp in sps:
        score, reasons = _match_explanation(sp, req)
        if score >= 25:
            ranked.append(
                {
                    "match_score": score,
                    "reasons": reasons,
                    "specialist": _serialize_specialist(sp, hosp_map.get(sp.hospital_organization_id), reveal_contact=True),
                }
            )
    ranked.sort(key=lambda item: item["match_score"], reverse=True)
    return {"request_id": req.id, "total": len(ranked), "matches": ranked}


@router.post("/responses/{response_id}/confirm")
def confirm_specialist_engagement(
    response_id: int,
    payload: ConfirmEngagementPayload,
    db: Session = Depends(get_db),
    hospital: Organization = Depends(get_current_organization),
):
    resp = db.query(SpecialistResponse).filter(SpecialistResponse.id == response_id).first()
    if resp is None:
        raise HTTPException(status_code=404, detail="Specialist response not found.")

    req = db.query(SpecialistRequest).filter(SpecialistRequest.id == resp.request_id).first()
    if req is None or req.requesting_hospital_id != hospital.id:
        raise HTTPException(status_code=403, detail="Only the requesting hospital can confirm this engagement.")
    if resp.decision != SPEC_ACCEPTED:
        raise HTTPException(status_code=409, detail="Only an ACCEPTED specialist response can be confirmed.")

    prev_status = req.status
    resp.hospital_confirmed = True
    resp.engagement_status = SPEC_ENGAGEMENT_CONFIRMED
    if payload.agreed_fee_amount is not None:
        resp.agreed_fee_amount = payload.agreed_fee_amount
        resp.payment_status = "AGREED"
    elif resp.proposed_fee_amount is not None:
        resp.agreed_fee_amount = resp.proposed_fee_amount
        resp.payment_status = "AGREED"
    if payload.payment_responsibility:
        resp.payment_responsibility = payload.payment_responsibility
    if payload.invoice_reference:
        resp.invoice_reference = payload.invoice_reference
        if resp.payment_status == "AGREED":
            resp.payment_status = "INVOICED"
    resp.updated_at = _now()

    req.status = SPEC_ENGAGEMENT_CONFIRMED
    req.confirmed_specialist_id = resp.specialist_id
    req.updated_at = _now()

    _log_transition(
        db,
        request_id=req.id,
        actor_type="ORGANIZATION",
        actor_id=hospital.id,
        from_status=prev_status,
        to_status=SPEC_ENGAGEMENT_CONFIRMED,
        note=f"Confirmed engagement with specialist #{resp.specialist_id}",
    )
    record_audit_event(
        db,
        action="SPECIALIST_ENGAGEMENT_CONFIRMED",
        entity_type="specialist_request",
        entity_id=req.id,
        organization_id=hospital.id,
        actor_type="ORGANIZATION",
        actor_id=hospital.id,
        actor_role=hospital.role,
        summary=f"Confirmed specialist #{resp.specialist_id} for request #{req.id}",
    )
    db.commit()
    return {
        "request_id": req.id,
        "response_id": resp.id,
        "status": req.status,
        "agreed_fee_amount": resp.agreed_fee_amount,
        "payment_status": resp.payment_status,
    }


@router.patch("/responses/{response_id}/payment-status")
def update_payment_status(
    response_id: int,
    payload: PaymentStatusPayload,
    db: Session = Depends(get_db),
    hospital: Organization = Depends(get_current_organization),
):
    """Track payment status externally ONLY — no payment processing is performed."""
    resp = db.query(SpecialistResponse).filter(SpecialistResponse.id == response_id).first()
    if resp is None:
        raise HTTPException(status_code=404, detail="Specialist response not found.")
    req = db.query(SpecialistRequest).filter(SpecialistRequest.id == resp.request_id).first()
    if req is None or req.requesting_hospital_id != hospital.id:
        raise HTTPException(status_code=403, detail="Only the requesting hospital can update payment status.")
    resp.payment_status = payload.payment_status
    if payload.invoice_reference is not None:
        resp.invoice_reference = payload.invoice_reference
    resp.updated_at = _now()
    db.commit()
    return {"response_id": resp.id, "payment_status": resp.payment_status, "invoice_reference": resp.invoice_reference}


@router.post("/requests/{request_id}/status/{new_status}")
def transition_specialist_request(
    request_id: int,
    new_status: Literal["IN_PROGRESS", "COMPLETED", "CANCELLED"],
    db: Session = Depends(get_db),
    hospital: Organization = Depends(get_current_organization),
):
    req = db.query(SpecialistRequest).filter(
        SpecialistRequest.id == request_id,
        SpecialistRequest.requesting_hospital_id == hospital.id,
    ).first()
    if req is None:
        raise HTTPException(status_code=404, detail="Specialist request not found.")
    prev = req.status
    req.status = new_status
    req.updated_at = _now()
    _log_transition(
        db,
        request_id=req.id,
        actor_type="ORGANIZATION",
        actor_id=hospital.id,
        from_status=prev,
        to_status=new_status,
        note=f"Hospital transitioned request to {new_status}",
    )
    db.commit()
    return {"request_id": req.id, "status": req.status}


@router.get("/requests/{request_id}/audit")
def get_specialist_request_audit(
    request_id: int,
    db: Session = Depends(get_db),
    hospital: Organization = Depends(get_current_organization),
):
    req = db.query(SpecialistRequest).filter(
        SpecialistRequest.id == request_id,
        SpecialistRequest.requesting_hospital_id == hospital.id,
    ).first()
    if req is None:
        raise HTTPException(status_code=404, detail="Specialist request not found.")
    logs = (
        db.query(SpecialistEngagementLog)
        .filter(SpecialistEngagementLog.request_id == req.id)
        .order_by(SpecialistEngagementLog.id.asc())
        .all()
    )
    return {
        "request_id": req.id,
        "logs": [
            {
                "id": l.id,
                "actor_type": l.actor_type,
                "from_status": l.from_status,
                "to_status": l.to_status,
                "note": l.note,
                "created_at": l.created_at,
            }
            for l in logs
        ],
    }


# ---- Specialist-facing Incoming Requests & Responses ----

@router.get("/requests/incoming")
def list_incoming_for_specialist(
    sp: SpecialistProfile = Depends(get_current_specialist),
    db: Session = Depends(get_db),
):
    if sp.verification_status != VERIFICATION_VERIFIED:
        return {"total": 0, "requests": [], "notice": "Credential verification required to view emergency requests."}

    reqs = (
        db.query(SpecialistRequest, Organization)
        .join(Organization, SpecialistRequest.requesting_hospital_id == Organization.id)
        .filter(
            SpecialistRequest.status.in_([SPEC_OPEN, SPEC_MATCHES_FOUND, SPEC_AWAITING_HOSPITAL_CONFIRMATION]),
            func.lower(SpecialistRequest.specialty) == sp.specialty.strip().lower(),
        )
        .order_by(SpecialistRequest.id.desc())
        .all()
    )
    return {
        "total": len(reqs),
        "requests": [
            {
                "id": r.id,
                "requesting_hospital_id": hosp.id,
                "requesting_hospital_name": hosp.name,
                "specialty": r.specialty,
                "subspecialty": r.subspecialty,
                "assistance_type": r.assistance_type,
                "emergency_level": r.emergency_level,
                "consultation_mode": r.consultation_mode,
                "city": r.city,
                "case_context": r.case_context,
                "authorized_contact_name": r.authorized_contact_name,
                "authorized_contact_phone": r.authorized_contact_phone,
                "status": r.status,
                "created_at": r.created_at,
            }
            for r, hosp in reqs
        ],
    }


@router.post("/requests/{request_id}/respond", status_code=201)
def respond_to_specialist_request(
    request_id: int,
    payload: SpecialistResponseCreate,
    sp: SpecialistProfile = Depends(get_current_specialist),
    db: Session = Depends(get_db),
):
    if sp.verification_status != VERIFICATION_VERIFIED:
        raise HTTPException(
            status_code=403,
            detail="Administrator credential verification is required before responding to requests.",
        )

    req = db.query(SpecialistRequest).filter(SpecialistRequest.id == request_id).first()
    if req is None:
        raise HTTPException(status_code=404, detail="Specialist request not found.")
    if req.status in {SPEC_COMPLETED, SPEC_CANCELLED}:
        raise HTTPException(status_code=409, detail="This specialist request is already closed.")

    resp = SpecialistResponse(
        request_id=req.id,
        specialist_id=sp.id,
        decision=payload.decision,
        availability_note=payload.availability_note,
        proposed_time=payload.proposed_time,
        proposed_fee_amount=payload.proposed_fee_amount,
        service_type=payload.service_type,
        payment_status="PROPOSED" if payload.proposed_fee_amount is not None else "NOT_PROPOSED",
        engagement_status=(
            SPEC_AWAITING_HOSPITAL_CONFIRMATION
            if payload.decision == SPEC_ACCEPTED
            else payload.decision
        ),
        notes=payload.notes,
    )
    db.add(resp)
    db.flush()

    prev = req.status
    if payload.decision == SPEC_ACCEPTED:
        req.status = SPEC_AWAITING_HOSPITAL_CONFIRMATION
    elif payload.decision == SPEC_DECLINED and req.status == SPEC_OPEN:
        req.status = SPEC_OPEN

    _log_transition(
        db,
        request_id=req.id,
        actor_type="SPECIALIST",
        actor_id=sp.id,
        from_status=prev,
        to_status=req.status,
        note=f"Specialist {sp.full_name} responded: {payload.decision}",
    )
    notify_organization(
        db,
        organization_id=req.requesting_hospital_id,
        event_type="SPECIALIST_RESPONSE",
        title=f"Specialist response on request #{req.id}",
        body=f"{sp.full_name} ({sp.specialty}) responded: {payload.decision}.",
        entity_type="specialist_request",
        entity_id=req.id,
    )
    db.commit()
    db.refresh(resp)
    return {
        "response_id": resp.id,
        "request_id": req.id,
        "decision": resp.decision,
        "payment_status": resp.payment_status,
        "request_status": req.status,
    }


@router.get("/my-engagements")
def list_specialist_engagements(
    sp: SpecialistProfile = Depends(get_current_specialist),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(SpecialistResponse, SpecialistRequest, Organization)
        .join(SpecialistRequest, SpecialistResponse.request_id == SpecialistRequest.id)
        .join(Organization, SpecialistRequest.requesting_hospital_id == Organization.id)
        .filter(SpecialistResponse.specialist_id == sp.id)
        .order_by(SpecialistResponse.id.desc())
        .all()
    )
    return {
        "total": len(rows),
        "engagements": [
            {
                "response_id": resp.id,
                "request_id": req.id,
                "hospital_name": hosp.name,
                "specialty": req.specialty,
                "emergency_level": req.emergency_level,
                "decision": resp.decision,
                "engagement_status": resp.engagement_status,
                "hospital_confirmed": bool(resp.hospital_confirmed),
                "proposed_fee_amount": resp.proposed_fee_amount,
                "agreed_fee_amount": resp.agreed_fee_amount,
                "payment_status": resp.payment_status,
                "invoice_reference": resp.invoice_reference,
                "request_status": req.status,
                "created_at": resp.created_at,
            }
            for resp, req, hosp in rows
        ],
    }


# ---- Admin Specialist Verification ----

@admin_specialists_router.get("/pending")
def list_pending_specialists(
    db: Session = Depends(get_db),
    _: None = Depends(require_admin_access),
):
    sps = (
        db.query(SpecialistProfile)
        .filter(SpecialistProfile.verification_status == VERIFICATION_PENDING)
        .order_by(SpecialistProfile.id)
        .all()
    )
    hosp_ids = {s.hospital_organization_id for s in sps if s.hospital_organization_id}
    hosp_map = {h.id: h for h in db.query(Organization).filter(Organization.id.in_(hosp_ids)).all()} if hosp_ids else {}
    return {
        "total": len(sps),
        "specialists": [_serialize_specialist(s, hosp_map.get(s.hospital_organization_id), reveal_contact=True) for s in sps],
    }


@admin_specialists_router.post("/{specialist_id}/verify")
def verify_specialist(
    specialist_id: int,
    db: Session = Depends(get_db),
    _: None = Depends(require_admin_access),
):
    sp = db.query(SpecialistProfile).filter(SpecialistProfile.id == specialist_id).first()
    if sp is None:
        raise HTTPException(status_code=404, detail="Specialist not found.")
    sp.verification_status = VERIFICATION_VERIFIED
    sp.verified_at = _now()
    if sp.hospital_organization_id:
        hosp = db.query(Organization).filter(
            Organization.id == sp.hospital_organization_id,
            Organization.is_verified.is_(True),
        ).first()
        sp.hospital_affiliation_verified = hosp is not None
    record_audit_event(
        db,
        action="SPECIALIST_VERIFIED",
        entity_type="specialist",
        entity_id=sp.id,
        organization_id=sp.hospital_organization_id,
        actor_type="ADMIN",
        actor_role="PLATFORM_ADMIN",
        summary=f"Verified specialist credentials for {sp.full_name} ({sp.medical_registration_number})",
    )
    db.commit()
    return {
        "specialist_id": sp.id,
        "verification_status": sp.verification_status,
        "hospital_affiliation_verified": bool(sp.hospital_affiliation_verified),
    }


@admin_specialists_router.post("/{specialist_id}/reject")
def reject_specialist(
    specialist_id: int,
    db: Session = Depends(get_db),
    _: None = Depends(require_admin_access),
):
    sp = db.query(SpecialistProfile).filter(SpecialistProfile.id == specialist_id).first()
    if sp is None:
        raise HTTPException(status_code=404, detail="Specialist not found.")
    sp.verification_status = VERIFICATION_REJECTED
    sp.is_active = False
    record_audit_event(
        db,
        action="SPECIALIST_REJECTED",
        entity_type="specialist",
        entity_id=sp.id,
        actor_type="ADMIN",
        actor_role="PLATFORM_ADMIN",
        summary=f"Rejected specialist application for {sp.full_name}",
    )
    db.commit()
    return {"specialist_id": sp.id, "verification_status": sp.verification_status}
