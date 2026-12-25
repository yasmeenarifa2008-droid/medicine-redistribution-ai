import os
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.constants import (
    ROLE_LABELS,
    SUPPORTED_LANGUAGES,
    VERIFICATION_PENDING,
    VERIFICATION_REJECTED,
    VERIFICATION_VERIFIED,
    normalize_language,
    normalize_role,
)
from app.database import get_db
from app.models.admin import AdminSession, AdminUser
from app.models.auth_session import AuthSession
from app.models.organization import Organization
from app.models.organization_certificate import OrganizationCertificate
from app.schemas.auth import (
    AdminAccountCreate,
    AdminAccountCredentials,
    AdminLogin,
    OrganizationLogin,
    OrganizationRegistration,
)
from app.security import (
    SESSION_TTL_SECONDS,
    bearer_scheme,
    create_admin_session_token,
    create_session_token,
    get_current_admin,
    get_current_organization,
    hash_password,
    require_admin_access,
    token_digest,
    verify_password,
)
from app.ai.rate_limit import SlidingWindowRateLimiter
from app.services.audit_service import record_audit_event

_login_rate_limiter = SlidingWindowRateLimiter(
    max_requests=int(os.getenv("LOGIN_RATE_LIMIT_PER_MINUTE", "30")),
    window_seconds=60,
)

router = APIRouter(prefix="/api/auth", tags=["Authentication"])
admin_router = APIRouter(prefix="/api/admin", tags=["Admin review"])


def _serialize_org_session(organization: Organization) -> dict:
    return {
        "id": organization.id,
        "name": organization.name,
        "organization_type": organization.organization_type,
        "role": organization.role or normalize_role(None, organization.organization_type),
        "location": organization.location,
        "address_line": organization.address_line,
        "city": organization.city,
        "state": organization.state,
        "country": organization.country,
        "postal_code": organization.postal_code,
        "contact_email": organization.contact_email,
        "phone": organization.phone,
        "contact_person_name": organization.contact_person_name,
        "contact_designation": organization.contact_designation,
        "operating_hours": organization.operating_hours,
        "preferred_language": organization.preferred_language or "en",
        "latitude": organization.latitude,
        "longitude": organization.longitude,
        "is_verified": organization.is_verified,
        "verification_status": organization.verification_status or (
            VERIFICATION_VERIFIED if organization.is_verified else VERIFICATION_PENDING
        ),
        "is_active": organization.is_active,
        "last_inventory_update": organization.last_inventory_update,
        "updated_at": organization.updated_at,
    }


@router.get("/languages")
def get_supported_languages():
    return {"languages": list(SUPPORTED_LANGUAGES)}


@router.post("/register", status_code=201)
def register_organization(
    registration: OrganizationRegistration,
    db: Session = Depends(get_db),
):
    existing = db.query(Organization.id).filter(
        func.lower(Organization.contact_email) == registration.email
    ).first()
    if existing:
        raise HTTPException(
            status_code=409,
            detail="An organization with this email is already registered",
        )

    canonical_role = normalize_role(registration.role, registration.organization_type)
    org_type_display = registration.organization_type.strip() or ROLE_LABELS[canonical_role]
    language = normalize_language(registration.preferred_language)

    organization = Organization(
        name=registration.organization_name.strip(),
        organization_type=org_type_display,
        role=canonical_role,
        location=registration.address.strip(),
        address_line=(registration.address_line or registration.address).strip(),
        city=registration.city.strip() if registration.city else None,
        state=registration.state.strip() if registration.state else None,
        country=(registration.country or "India").strip(),
        postal_code=registration.postal_code.strip() if registration.postal_code else None,
        contact_email=registration.email,
        phone=registration.contact.strip(),
        contact_person_name=(
            registration.contact_person_name.strip()
            if registration.contact_person_name
            else None
        ),
        contact_designation=(
            registration.contact_designation.strip()
            if registration.contact_designation
            else None
        ),
        operating_hours=(
            registration.operating_hours.strip()
            if registration.operating_hours
            else None
        ),
        preferred_language=language,
        latitude=registration.latitude,
        longitude=registration.longitude,
        password_hash=hash_password(registration.password),
        is_verified=False,
        verification_status=VERIFICATION_PENDING,
        is_active=True,
    )
    db.add(organization)

    try:
        db.flush()
        record_audit_event(
            db,
            action="ORGANIZATION_REGISTERED",
            entity_type="organization",
            entity_id=organization.id,
            organization_id=organization.id,
            actor_type="ORGANIZATION",
            actor_id=organization.id,
            actor_role=canonical_role,
            summary=f"Registered {organization.name} ({canonical_role})",
            details={"city": organization.city, "state": organization.state},
        )
        db.commit()
    except IntegrityError as error:
        db.rollback()
        if "contact_email" in str(error.orig):
            raise HTTPException(
                status_code=409,
                detail="An organization with this email is already registered",
            ) from error
        raise

    db.refresh(organization)
    return {
        "message": (
            "Registration successful. You can sign in now. Administrator "
            "verification is required before your organization can participate "
            "in redistribution."
        ),
        "organization_id": organization.id,
        "role": organization.role,
        "status": "active",
        "verification_status": "pending",
        "verification_state": VERIFICATION_PENDING,
    }


@router.post("/login")
def login_organization(
    credentials: OrganizationLogin,
    request: Request,
    db: Session = Depends(get_db),
):
    limit = int(os.getenv("LOGIN_RATE_LIMIT_PER_MINUTE", "30"))
    client_ip = request.client.host if request.client else "unknown"
    allowed, retry_after = _login_rate_limiter.allow(f"org_login:{client_ip}:{credentials.email}", max_requests=limit)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail=f"Too many login attempts. Retry in {retry_after} seconds.",
            headers={"Retry-After": str(retry_after)},
        )

    organization = db.query(Organization).filter(
        func.lower(Organization.contact_email) == credentials.email
    ).first()

    if organization is None or not verify_password(
        credentials.password,
        organization.password_hash,
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password",
        )

    if not organization.is_active:
        raise HTTPException(
            status_code=403,
            detail="This organization account is inactive",
        )

    access_token = create_session_token(db, organization)

    return {
        "access_token": access_token,
        "token_type": "bearer",
        "expires_in": SESSION_TTL_SECONDS,
        "organization": _serialize_org_session(organization),
    }


@router.get("/me")
def get_current_account(
    organization: Organization = Depends(get_current_organization),
):
    return _serialize_org_session(organization)


@router.post("/logout")
def logout_organization(
    organization: Organization = Depends(get_current_organization),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
):
    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail="Bearer authentication is required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    session = db.query(AuthSession).filter(
        AuthSession.organization_id == organization.id,
        AuthSession.token_hash == token_digest(credentials.credentials),
    ).first()
    if session is not None:
        db.delete(session)
        db.commit()
    return {"message": "Session ended"}


@admin_router.post("/auth/login")
def login_admin(
    credentials: AdminLogin,
    request: Request,
    db: Session = Depends(get_db),
):
    limit = int(os.getenv("LOGIN_RATE_LIMIT_PER_MINUTE", "30"))
    client_ip = request.client.host if request.client else "unknown"
    allowed, retry_after = _login_rate_limiter.allow(f"admin_login:{client_ip}:{credentials.email}", max_requests=limit)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail=f"Too many admin login attempts. Retry in {retry_after} seconds.",
            headers={"Retry-After": str(retry_after)},
        )

    admin_user = db.query(AdminUser).filter(
        func.lower(AdminUser.email) == credentials.email,
        AdminUser.is_active.is_(True),
    ).first()
    if admin_user is None or not verify_password(
        credentials.password,
        admin_user.password_hash,
    ):
        raise HTTPException(status_code=401, detail="Invalid email or password")

    return {
        "access_token": create_admin_session_token(db, admin_user),
        "token_type": "bearer",
        "expires_in": SESSION_TTL_SECONDS,
        "admin": {
            "id": admin_user.id,
            "email": admin_user.email,
            "display_name": admin_user.display_name,
            "role": admin_user.role or "PLATFORM_ADMIN",
            "preferred_language": admin_user.preferred_language or "en",
        },
    }


@admin_router.get("/auth/me")
def get_admin_account(
    admin_user: AdminUser = Depends(get_current_admin),
):
    return {
        "id": admin_user.id,
        "email": admin_user.email,
        "display_name": admin_user.display_name,
        "role": admin_user.role or "PLATFORM_ADMIN",
        "preferred_language": admin_user.preferred_language or "en",
    }


@admin_router.post("/auth/logout")
def logout_admin(
    admin_user: AdminUser = Depends(get_current_admin),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
):
    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail="Admin bearer authentication is required",
        )
    db.query(AdminSession).filter(
        AdminSession.admin_user_id == admin_user.id,
        AdminSession.token_hash == token_digest(credentials.credentials),
    ).delete(synchronize_session=False)
    db.commit()
    return {"message": "Admin session ended"}


@admin_router.post("/users", status_code=201)
def create_admin_user(
    account: AdminAccountCreate,
    db: Session = Depends(get_db),
    _: None = Depends(require_admin_access),
):
    existing = db.query(AdminUser.id).filter(
        func.lower(AdminUser.email) == account.email
    ).first()
    if existing:
        raise HTTPException(status_code=409, detail="Admin email is already in use")

    admin_user = AdminUser(
        email=account.email,
        display_name=account.display_name.strip(),
        role="PLATFORM_ADMIN",
        password_hash=hash_password(account.password),
        is_active=True,
    )
    db.add(admin_user)
    try:
        db.flush()
        record_audit_event(
            db,
            action="ADMIN_USER_CREATED",
            entity_type="admin_user",
            entity_id=admin_user.id,
            actor_type="ADMIN",
            actor_role="PLATFORM_ADMIN",
            summary=f"Created admin account {admin_user.email}",
        )
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Admin email is already in use",
        ) from error
    db.refresh(admin_user)
    return {
        "id": admin_user.id,
        "email": admin_user.email,
        "display_name": admin_user.display_name,
        "role": admin_user.role,
    }


@admin_router.post("/organizations/{organization_id}/verify")
def verify_organization(
    organization_id: int,
    db: Session = Depends(get_db),
    _: None = Depends(require_admin_access),
):
    organization = db.query(Organization).filter(
        Organization.id == organization_id
    ).first()
    if organization is None:
        raise HTTPException(status_code=404, detail="Organization not found")
    if not organization.contact_email or not organization.password_hash:
        raise HTTPException(
            status_code=409,
            detail="Set the organization email and password before verification",
        )

    organization.is_verified = True
    organization.verification_status = VERIFICATION_VERIFIED
    organization.is_active = True
    organization.verified_at = datetime.now(timezone.utc).replace(tzinfo=None)
    record_audit_event(
        db,
        action="ORGANIZATION_VERIFIED",
        entity_type="organization",
        entity_id=organization.id,
        organization_id=organization.id,
        actor_type="ADMIN",
        actor_role="PLATFORM_ADMIN",
        summary=f"Verified organization {organization.name}",
    )
    db.commit()
    return {
        "organization_id": organization.id,
        "is_verified": organization.is_verified,
        "verification_status": organization.verification_status,
        "is_active": organization.is_active,
    }


@admin_router.put("/organizations/{organization_id}/credentials")
def set_organization_credentials(
    organization_id: int,
    credentials: AdminAccountCredentials,
    db: Session = Depends(get_db),
    _: None = Depends(require_admin_access),
):
    organization = db.query(Organization).filter(
        Organization.id == organization_id
    ).first()
    if organization is None:
        raise HTTPException(status_code=404, detail="Organization not found")

    duplicate = db.query(Organization.id).filter(
        func.lower(Organization.contact_email) == credentials.email,
        Organization.id != organization.id,
    ).first()
    if duplicate:
        raise HTTPException(
            status_code=409,
            detail="Another organization already uses this email",
        )

    organization.contact_email = credentials.email
    organization.password_hash = hash_password(credentials.password)
    db.query(AuthSession).filter(
        AuthSession.organization_id == organization.id
    ).delete(synchronize_session=False)
    record_audit_event(
        db,
        action="ORGANIZATION_CREDENTIALS_UPDATED",
        entity_type="organization",
        entity_id=organization.id,
        organization_id=organization.id,
        actor_type="ADMIN",
        actor_role="PLATFORM_ADMIN",
        summary=f"Updated credentials for {organization.name}",
    )
    db.commit()
    return {
        "organization_id": organization.id,
        "credentials_updated": True,
    }


@admin_router.get("/organizations/pending")
def get_pending_organizations(
    db: Session = Depends(get_db),
    _: None = Depends(require_admin_access),
):
    organizations = db.query(Organization).filter(
        Organization.is_verified.is_(False),
        Organization.is_active.is_(True),
    ).order_by(Organization.id).all()

    return {
        "total": len(organizations),
        "organizations": [
            {
                "id": organization.id,
                "name": organization.name,
                "organization_type": organization.organization_type,
                "role": organization.role or normalize_role(None, organization.organization_type),
                "location": organization.location,
                "city": organization.city,
                "state": organization.state,
                "country": organization.country,
                "postal_code": organization.postal_code,
                "contact_email": organization.contact_email,
                "phone": organization.phone,
                "contact_person_name": organization.contact_person_name,
                "contact_designation": organization.contact_designation,
                "operating_hours": organization.operating_hours,
                "verification_status": organization.verification_status or VERIFICATION_PENDING,
                "latitude": organization.latitude,
                "longitude": organization.longitude,
                "last_inventory_update": organization.last_inventory_update,
                "certificates": [
                    {
                        "id": certificate.id,
                        "filename": certificate.original_filename,
                        "content_type": certificate.content_type,
                        "size_bytes": certificate.size_bytes,
                        "uploaded_at": certificate.uploaded_at,
                    }
                    for certificate in db.query(OrganizationCertificate).filter(
                        OrganizationCertificate.organization_id == organization.id
                    ).order_by(OrganizationCertificate.id).all()
                ],
            }
            for organization in organizations
        ],
    }


@admin_router.get("/organizations/directory")
def get_organization_directory(
    status: Literal["verified", "rejected"],
    db: Session = Depends(get_db),
    _: None = Depends(require_admin_access),
):
    query = db.query(Organization)
    if status == "verified":
        query = query.filter(
            Organization.is_verified.is_(True),
            Organization.is_active.is_(True),
        )
    else:
        query = query.filter(
            Organization.is_verified.is_(False),
            Organization.is_active.is_(False),
        )

    organizations = query.order_by(Organization.id).all()
    return {
        "total": len(organizations),
        "organizations": [
            {
                "id": organization.id,
                "name": organization.name,
                "organization_type": organization.organization_type,
                "role": organization.role or normalize_role(None, organization.organization_type),
                "location": organization.location,
                "city": organization.city,
                "state": organization.state,
                "country": organization.country,
                "postal_code": organization.postal_code,
                "contact_email": organization.contact_email,
                "phone": organization.phone,
                "contact_person_name": organization.contact_person_name,
                "contact_designation": organization.contact_designation,
                "operating_hours": organization.operating_hours,
                "is_verified": organization.is_verified,
                "verification_status": organization.verification_status or (
                    VERIFICATION_VERIFIED if organization.is_verified else VERIFICATION_REJECTED
                ),
                "is_active": organization.is_active,
                "last_inventory_update": organization.last_inventory_update,
            }
            for organization in organizations
        ],
    }


@admin_router.post("/organizations/{organization_id}/reject")
def reject_organization(
    organization_id: int,
    db: Session = Depends(get_db),
    _: None = Depends(require_admin_access),
):
    organization = db.query(Organization).filter(
        Organization.id == organization_id
    ).first()
    if organization is None:
        raise HTTPException(status_code=404, detail="Organization not found")
    if organization.is_verified:
        raise HTTPException(
            status_code=409,
            detail="A verified organization cannot be rejected",
        )

    organization.is_active = False
    organization.verification_status = VERIFICATION_REJECTED
    db.query(AuthSession).filter(
        AuthSession.organization_id == organization.id
    ).delete(synchronize_session=False)
    record_audit_event(
        db,
        action="ORGANIZATION_REJECTED",
        entity_type="organization",
        entity_id=organization.id,
        organization_id=organization.id,
        actor_type="ADMIN",
        actor_role="PLATFORM_ADMIN",
        summary=f"Rejected organization {organization.name}",
    )
    db.commit()
    return {
        "organization_id": organization.id,
        "is_verified": organization.is_verified,
        "verification_status": organization.verification_status,
        "is_active": organization.is_active,
    }
