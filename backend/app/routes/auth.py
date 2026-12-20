from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from typing import Literal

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

router = APIRouter(prefix="/api/auth", tags=["Authentication"])
admin_router = APIRouter(prefix="/api/admin", tags=["Admin review"])


@router.post("/register", status_code=201)
def register_organization(
    registration: OrganizationRegistration,
    db: Session = Depends(get_db)
):
    existing = db.query(Organization.id).filter(
        func.lower(Organization.contact_email) == registration.email
    ).first()
    if existing:
        raise HTTPException(
            status_code=409,
            detail="An organization with this email is already registered"
        )

    organization = Organization(
        name=registration.organization_name.strip(),
        organization_type=registration.organization_type.strip(),
        location=registration.address.strip(),
        contact_email=registration.email,
        phone=registration.contact.strip(),
        password_hash=hash_password(registration.password),
        is_verified=False,
        is_active=True
    )
    db.add(organization)

    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        if "contact_email" in str(error.orig):
            raise HTTPException(
                status_code=409,
                detail="An organization with this email is already registered"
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
        "status": "active",
        "verification_status": "pending"
    }


@router.post("/login")
def login_organization(
    credentials: OrganizationLogin,
    db: Session = Depends(get_db)
):
    organization = db.query(Organization).filter(
        func.lower(Organization.contact_email) == credentials.email
    ).first()

    if organization is None or not verify_password(
        credentials.password,
        organization.password_hash
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password"
        )

    if not organization.is_active:
        raise HTTPException(
            status_code=403,
            detail="This organization account is inactive"
        )

    access_token = create_session_token(db, organization)

    return {
        "access_token": access_token,
        "token_type": "bearer",
        "expires_in": SESSION_TTL_SECONDS,
        "organization": {
            "id": organization.id,
            "name": organization.name,
            "organization_type": organization.organization_type,
            "location": organization.location,
            "contact_email": organization.contact_email,
            "latitude": organization.latitude,
            "longitude": organization.longitude,
            "is_verified": organization.is_verified,
            "is_active": organization.is_active
        }
    }


@router.get("/me")
def get_current_account(
    organization: Organization = Depends(get_current_organization)
):
    return {
        "id": organization.id,
        "name": organization.name,
        "organization_type": organization.organization_type,
        "location": organization.location,
        "contact_email": organization.contact_email,
        "latitude": organization.latitude,
        "longitude": organization.longitude,
        "is_verified": organization.is_verified,
        "is_active": organization.is_active
    }


@router.post("/logout")
def logout_organization(
    organization: Organization = Depends(get_current_organization),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db)
):
    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail="Bearer authentication is required",
            headers={"WWW-Authenticate": "Bearer"}
        )
    session = db.query(AuthSession).filter(
        AuthSession.organization_id == organization.id,
        AuthSession.token_hash == token_digest(credentials.credentials)
    ).first()
    if session is not None:
        db.delete(session)
        db.commit()
    return {"message": "Session ended"}


@admin_router.post("/auth/login")
def login_admin(
    credentials: AdminLogin,
    db: Session = Depends(get_db),
):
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
        password_hash=hash_password(account.password),
        is_active=True,
    )
    db.add(admin_user)
    try:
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
    }


@admin_router.post("/organizations/{organization_id}/verify")
def verify_organization(
    organization_id: int,
    db: Session = Depends(get_db),
    _: None = Depends(require_admin_access)
):
    organization = db.query(Organization).filter(
        Organization.id == organization_id
    ).first()
    if organization is None:
        raise HTTPException(
            status_code=404,
            detail="Organization not found"
        )
    if not organization.contact_email or not organization.password_hash:
        raise HTTPException(
            status_code=409,
            detail="Set the organization email and password before verification"
        )

    organization.is_verified = True
    organization.is_active = True
    db.commit()
    return {
        "organization_id": organization.id,
        "is_verified": organization.is_verified,
        "is_active": organization.is_active
    }


@admin_router.put("/organizations/{organization_id}/credentials")
def set_organization_credentials(
    organization_id: int,
    credentials: AdminAccountCredentials,
    db: Session = Depends(get_db),
    _: None = Depends(require_admin_access)
):
    organization = db.query(Organization).filter(
        Organization.id == organization_id
    ).first()
    if organization is None:
        raise HTTPException(
            status_code=404,
            detail="Organization not found"
        )

    duplicate = db.query(Organization.id).filter(
        func.lower(Organization.contact_email) == credentials.email,
        Organization.id != organization.id
    ).first()
    if duplicate:
        raise HTTPException(
            status_code=409,
            detail="Another organization already uses this email"
        )

    organization.contact_email = credentials.email
    organization.password_hash = hash_password(credentials.password)
    db.query(AuthSession).filter(
        AuthSession.organization_id == organization.id
    ).delete(synchronize_session=False)
    db.commit()
    return {
        "organization_id": organization.id,
        "credentials_updated": True
    }


@admin_router.get("/organizations/pending")
def get_pending_organizations(
    db: Session = Depends(get_db),
    _: None = Depends(require_admin_access)
):
    organizations = db.query(Organization).filter(
        Organization.is_verified.is_(False),
        Organization.is_active.is_(True)
    ).order_by(Organization.id).all()

    return {
        "total": len(organizations),
        "organizations": [
            {
                "id": organization.id,
                "name": organization.name,
                "organization_type": organization.organization_type,
                "location": organization.location,
                "contact_email": organization.contact_email,
                "phone": organization.phone,
                "latitude": organization.latitude,
                "longitude": organization.longitude,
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
        ]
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
                "location": organization.location,
                "contact_email": organization.contact_email,
                "phone": organization.phone,
                "is_verified": organization.is_verified,
                "is_active": organization.is_active,
            }
            for organization in organizations
        ],
    }


@admin_router.post("/organizations/{organization_id}/reject")
def reject_organization(
    organization_id: int,
    db: Session = Depends(get_db),
    _: None = Depends(require_admin_access)
):
    organization = db.query(Organization).filter(
        Organization.id == organization_id
    ).first()
    if organization is None:
        raise HTTPException(
            status_code=404,
            detail="Organization not found"
        )
    if organization.is_verified:
        raise HTTPException(
            status_code=409,
            detail="A verified organization cannot be rejected"
        )

    organization.is_active = False
    db.query(AuthSession).filter(
        AuthSession.organization_id == organization.id
    ).delete(synchronize_session=False)
    db.commit()
    return {
        "organization_id": organization.id,
        "is_verified": organization.is_verified,
        "is_active": organization.is_active
    }
