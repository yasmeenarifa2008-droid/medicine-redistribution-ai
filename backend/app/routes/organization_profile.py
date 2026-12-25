import os
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.constants import VERIFICATION_PENDING, VERIFICATION_VERIFIED, normalize_role
from app.database import get_db
from app.models.organization import Organization
from app.models.organization_certificate import OrganizationCertificate
from app.schemas.organization import LanguagePreferenceUpdate, OrganizationProfileUpdate
from app.security import get_current_organization, require_admin_access
from app.services.audit_service import record_audit_event

router = APIRouter(
    prefix="/api/organization-profile",
    tags=["Organization profile"],
)
admin_documents_router = APIRouter(
    prefix="/api/admin",
    tags=["Admin organization review"],
)

MAX_CERTIFICATE_SIZE = 10 * 1024 * 1024
ALLOWED_CERTIFICATE_TYPES = {
    "application/pdf": b"%PDF-",
    "image/png": b"\x89PNG\r\n\x1a\n",
    "image/jpeg": b"\xff\xd8\xff",
}


def _upload_directory() -> Path:
    return Path(os.getenv("PRIVATE_UPLOAD_DIR", "./private_uploads")).resolve()


def _certificate_metadata(certificate: OrganizationCertificate) -> dict:
    return {
        "id": certificate.id,
        "filename": certificate.original_filename,
        "content_type": certificate.content_type,
        "size_bytes": certificate.size_bytes,
        "uploaded_at": certificate.uploaded_at,
    }


def _serialize_profile(organization: Organization, certificates: list[OrganizationCertificate]) -> dict:
    return {
        "id": organization.id,
        "name": organization.name,
        "organization_type": organization.organization_type,
        "role": organization.role or normalize_role(None, organization.organization_type),
        "location": organization.location,
        "address_line": organization.address_line,
        "city": organization.city,
        "state": organization.state,
        "country": organization.country or "India",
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
        "last_inventory_update": organization.last_inventory_update,
        "updated_at": organization.updated_at,
        "certificates": [
            _certificate_metadata(certificate)
            for certificate in certificates
        ],
    }


@router.get("/")
def get_organization_profile(
    organization: Organization = Depends(get_current_organization),
    db: Session = Depends(get_db),
):
    certificates = db.query(OrganizationCertificate).filter(
        OrganizationCertificate.organization_id == organization.id
    ).order_by(OrganizationCertificate.id.desc()).all()
    return _serialize_profile(organization, certificates)


@router.patch("/")
def update_organization_profile(
    profile: OrganizationProfileUpdate,
    organization: Organization = Depends(get_current_organization),
    db: Session = Depends(get_db),
):
    new_location = profile.location.strip()
    location_or_coords_changed = (
        organization.location != new_location
        or organization.latitude != profile.latitude
        or organization.longitude != profile.longitude
    )
    organization.location = new_location
    organization.latitude = profile.latitude
    organization.longitude = profile.longitude

    for field in (
        "address_line",
        "city",
        "state",
        "country",
        "postal_code",
        "phone",
        "contact_person_name",
        "contact_designation",
        "operating_hours",
        "preferred_language",
    ):
        value = getattr(profile, field)
        if value is not None:
            setattr(organization, field, value.strip() if isinstance(value, str) else value)

    if location_or_coords_changed and organization.is_verified:
        organization.is_verified = False
        organization.verification_status = VERIFICATION_PENDING

    record_audit_event(
        db,
        action="ORGANIZATION_PROFILE_UPDATED",
        entity_type="organization",
        entity_id=organization.id,
        organization_id=organization.id,
        actor_type="ORGANIZATION",
        actor_id=organization.id,
        actor_role=organization.role,
        summary=(
            f"Updated profile for {organization.name}"
            + (" (re-verification required)" if location_or_coords_changed else "")
        ),
    )
    db.commit()
    db.refresh(organization)
    certificates = db.query(OrganizationCertificate).filter(
        OrganizationCertificate.organization_id == organization.id
    ).order_by(OrganizationCertificate.id.desc()).all()
    return {
        "message": (
            "Profile updated. Administrator review is required again."
            if location_or_coords_changed and not organization.is_verified
            else "Profile updated."
        ),
        "is_verified": organization.is_verified,
        "verification_status": organization.verification_status,
        "organization": _serialize_profile(organization, certificates),
    }


@router.patch("/language")
def update_preferred_language(
    payload: LanguagePreferenceUpdate,
    organization: Organization = Depends(get_current_organization),
    db: Session = Depends(get_db),
):
    organization.preferred_language = payload.preferred_language
    db.commit()
    return {
        "preferred_language": organization.preferred_language,
        "message": "Language preference saved.",
    }


@router.post("/certificates", status_code=201)
async def upload_organization_certificate(
    request: Request,
    filename: str = Query(min_length=1, max_length=180),
    organization: Organization = Depends(get_current_organization),
    db: Session = Depends(get_db),
):
    content_type = request.headers.get("content-type", "").split(";", 1)[0].lower()
    signature = ALLOWED_CERTIFICATE_TYPES.get(content_type)
    if signature is None:
        raise HTTPException(
            status_code=415,
            detail="Upload a PDF, PNG, or JPEG certificate",
        )

    content = bytearray()
    async for chunk in request.stream():
        if len(content) + len(chunk) > MAX_CERTIFICATE_SIZE:
            raise HTTPException(
                status_code=413,
                detail="Certificate files must be 10 MB or smaller",
            )
        content.extend(chunk)
    if not content or not content.startswith(signature):
        raise HTTPException(
            status_code=415,
            detail="The file content does not match the selected certificate type",
        )

    safe_filename = filename.replace("\\", "/").rsplit("/", 1)[-1]
    safe_filename = "".join(
        character for character in safe_filename
        if character.isprintable() and character not in {'"', "<", ">"}
    ).strip()[:180]
    if not safe_filename:
        raise HTTPException(status_code=422, detail="A valid filename is required")

    storage_key = str(uuid.uuid4())
    directory = _upload_directory()
    directory.mkdir(parents=True, exist_ok=True)
    file_path = directory / storage_key
    with file_path.open("xb") as uploaded_file:
        uploaded_file.write(content)

    certificate = OrganizationCertificate(
        organization_id=organization.id,
        original_filename=safe_filename,
        storage_key=storage_key,
        content_type=content_type,
        size_bytes=len(content),
    )
    try:
        db.add(certificate)
        if organization.is_verified:
            organization.is_verified = False
            organization.verification_status = VERIFICATION_PENDING
        db.flush()
        record_audit_event(
            db,
            action="CERTIFICATE_UPLOADED",
            entity_type="organization_certificate",
            entity_id=certificate.id,
            organization_id=organization.id,
            actor_type="ORGANIZATION",
            actor_id=organization.id,
            actor_role=organization.role,
            summary=f"Uploaded verification certificate {safe_filename}",
        )
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        file_path.unlink(missing_ok=True)
        raise

    db.refresh(certificate)
    return {
        "message": "Certificate uploaded for administrator review.",
        "certificate": _certificate_metadata(certificate),
        "is_verified": organization.is_verified,
        "verification_status": organization.verification_status,
    }


@admin_documents_router.get(
    "/organizations/{organization_id}/certificates/{certificate_id}"
)
def download_organization_certificate(
    organization_id: int,
    certificate_id: int,
    _: None = Depends(require_admin_access),
    db: Session = Depends(get_db),
):
    certificate = db.query(OrganizationCertificate).filter(
        OrganizationCertificate.id == certificate_id,
        OrganizationCertificate.organization_id == organization_id,
    ).first()
    if certificate is None:
        raise HTTPException(status_code=404, detail="Certificate not found")

    try:
        storage_key = str(uuid.UUID(certificate.storage_key))
    except ValueError as error:
        raise HTTPException(
            status_code=404,
            detail="Certificate file is unavailable",
        ) from error
    file_path = _upload_directory() / storage_key
    if not file_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="Certificate file is unavailable",
        )

    return FileResponse(
        path=file_path,
        media_type=certificate.content_type,
        filename=certificate.original_filename,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
