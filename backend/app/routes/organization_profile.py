from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.constants import VERIFICATION_PENDING, VERIFICATION_VERIFIED, normalize_role
from app.database import get_db
from app.models.organization import Organization
from app.schemas.organization import LanguagePreferenceUpdate, OrganizationProfileUpdate
from app.security import get_current_organization
from app.services.audit_service import record_audit_event

router = APIRouter(
    prefix="/api/organization-profile",
    tags=["Organization profile"],
)


def _serialize_profile(organization: Organization) -> dict:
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
    }


@router.get("/")
def get_organization_profile(
    organization: Organization = Depends(get_current_organization),
):
    return _serialize_profile(organization)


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
    return {
        "message": (
            "Profile updated. Administrator review is required again."
            if location_or_coords_changed and not organization.is_verified
            else "Profile updated."
        ),
        "is_verified": organization.is_verified,
        "verification_status": organization.verification_status,
        "organization": _serialize_profile(organization),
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
