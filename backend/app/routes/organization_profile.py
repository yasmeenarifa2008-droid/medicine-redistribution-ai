import os
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.organization import Organization
from app.models.organization_certificate import OrganizationCertificate
from app.schemas.organization import OrganizationProfileUpdate
from app.security import get_current_organization, require_admin_access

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


@router.get("/")
def get_organization_profile(
    organization: Organization = Depends(get_current_organization),
    db: Session = Depends(get_db),
):
    certificates = db.query(OrganizationCertificate).filter(
        OrganizationCertificate.organization_id == organization.id
    ).order_by(OrganizationCertificate.id.desc()).all()
    return {
        "id": organization.id,
        "name": organization.name,
        "organization_type": organization.organization_type,
        "location": organization.location,
        "latitude": organization.latitude,
        "longitude": organization.longitude,
        "is_verified": organization.is_verified,
        "certificates": [
            _certificate_metadata(certificate)
            for certificate in certificates
        ],
    }


@router.patch("/")
def update_organization_profile(
    profile: OrganizationProfileUpdate,
    organization: Organization = Depends(get_current_organization),
    db: Session = Depends(get_db),
):
    changed = (
        organization.location != profile.location.strip()
        or organization.latitude != profile.latitude
        or organization.longitude != profile.longitude
    )
    organization.location = profile.location.strip()
    organization.latitude = profile.latitude
    organization.longitude = profile.longitude
    if changed and organization.is_verified:
        organization.is_verified = False
    db.commit()
    return {
        "message": (
            "Profile updated. Administrator review is required again."
            if changed
            else "Profile is unchanged."
        ),
        "is_verified": organization.is_verified,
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
