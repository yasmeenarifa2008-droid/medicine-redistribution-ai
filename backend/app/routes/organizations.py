from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.constants import normalize_role
from app.database import get_db
from app.models.medicine import MedicineBatch
from app.models.organization import Organization
from app.models.redistribution import RedistributionRequest
from app.models.redistribution_v2 import Allocation
from app.schemas.organization import (
    OrganizationListResponse,
    OrganizationResponse,
)
from app.security import get_current_organization

router = APIRouter(
    prefix="/api/organizations",
    tags=["Organizations"],
)


def _connected_organization_ids(db: Session, org_id: int) -> set[int]:
    """Return partner organization IDs with which org_id shares an authorized match/request."""
    connected = {org_id}
    rows = (
        db.query(
            RedistributionRequest.requesting_organization_id,
            MedicineBatch.organization_id,
        )
        .outerjoin(MedicineBatch, RedistributionRequest.batch_id == MedicineBatch.id)
        .filter(
            or_(
                RedistributionRequest.requesting_organization_id == org_id,
                MedicineBatch.organization_id == org_id,
            )
        )
        .all()
    )
    for requester_id, owner_id in rows:
        if requester_id:
            connected.add(requester_id)
        if owner_id:
            connected.add(owner_id)
    alloc_rows = (
        db.query(
            Allocation.requesting_organization_id,
            Allocation.offering_organization_id,
        )
        .filter(
            or_(
                Allocation.requesting_organization_id == org_id,
                Allocation.offering_organization_id == org_id,
            )
        )
        .all()
    )
    for requester_id, owner_id in alloc_rows:
        if requester_id:
            connected.add(requester_id)
        if owner_id:
            connected.add(owner_id)
    return connected


def _serialize_directory_org(
    organization: Organization,
    *,
    reveal_contacts: bool,
    has_offers: bool,
) -> dict:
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
        "latitude": organization.latitude,
        "longitude": organization.longitude,
        "contact_person_name": organization.contact_person_name if reveal_contacts else None,
        "contact_designation": organization.contact_designation if reveal_contacts else None,
        "operating_hours": organization.operating_hours,
        "contact_email": organization.contact_email if reveal_contacts else None,
        "phone": organization.phone if reveal_contacts else None,
        "contact_details_visible": reveal_contacts,
        "is_verified": organization.is_verified,
        "verification_status": organization.verification_status or (
            "VERIFIED" if organization.is_verified else "PENDING"
        ),
        "is_active": organization.is_active,
        "last_inventory_update": organization.last_inventory_update,
        "updated_at": organization.updated_at,
        "has_available_offers": has_offers,
    }


@router.get("/", response_model=OrganizationListResponse)
def get_organizations(
    search: str | None = Query(default=None, max_length=120),
    role: str | None = Query(default=None, max_length=30),
    location: str | None = Query(default=None, max_length=120),
    has_offers: bool | None = Query(default=None),
    db: Session = Depends(get_db),
    current_organization: Organization = Depends(get_current_organization),
):
    query = db.query(Organization).filter(
        Organization.is_verified.is_(True),
        Organization.is_active.is_(True),
    )

    if role:
        normalized = role.strip().upper()
        query = query.filter(func.upper(Organization.role) == normalized)

    if location:
        pattern = f"%{location.strip().lower()}%"
        query = query.filter(
            or_(
                func.lower(Organization.location).like(pattern),
                func.lower(func.coalesce(Organization.city, "")).like(pattern),
                func.lower(func.coalesce(Organization.state, "")).like(pattern),
                func.lower(func.coalesce(Organization.postal_code, "")).like(pattern),
            )
        )

    if search:
        pattern = f"%{search.strip().lower()}%"
        query = query.filter(
            or_(
                func.lower(Organization.name).like(pattern),
                func.lower(Organization.organization_type).like(pattern),
                func.lower(Organization.location).like(pattern),
                func.lower(func.coalesce(Organization.city, "")).like(pattern),
                func.lower(func.coalesce(Organization.state, "")).like(pattern),
            )
        )

    organizations = query.order_by(Organization.name).all()
    connected_ids = _connected_organization_ids(db, current_organization.id)

    orgs_with_offers = {
        row[0]
        for row in db.query(MedicineBatch.organization_id)
        .filter(
            MedicineBatch.organization_id.isnot(None),
            MedicineBatch.batch_status == "available",
            MedicineBatch.offered_quantity > 0,
            MedicineBatch.offered_quantity > MedicineBatch.reserved_quantity,
            MedicineBatch.quantity > MedicineBatch.reserved_quantity,
            MedicineBatch.expiry_date >= date.today(),
        )
        .distinct()
        .all()
    }

    result = []
    for org in organizations:
        org_has_offers = org.id in orgs_with_offers
        if has_offers is True and not org_has_offers:
            continue
        if has_offers is False and org_has_offers:
            continue
        result.append(
            _serialize_directory_org(
                org,
                reveal_contacts=org.id in connected_ids,
                has_offers=org_has_offers,
            )
        )

    return {
        "total": len(result),
        "organizations": result,
    }


@router.get("/{organization_id}", response_model=OrganizationResponse)
def get_organization(
    organization_id: int,
    db: Session = Depends(get_db),
    current_organization: Organization = Depends(get_current_organization),
):
    organization = db.query(Organization).filter(
        Organization.id == organization_id,
        Organization.is_verified.is_(True),
        Organization.is_active.is_(True),
    ).first()

    if not organization:
        raise HTTPException(
            status_code=404,
            detail="Organization not found",
        )

    connected_ids = _connected_organization_ids(db, current_organization.id)
    has_offers = (
        db.query(MedicineBatch.id)
        .filter(
            MedicineBatch.organization_id == organization.id,
            MedicineBatch.batch_status == "available",
            MedicineBatch.offered_quantity > 0,
            MedicineBatch.offered_quantity > MedicineBatch.reserved_quantity,
            MedicineBatch.quantity > MedicineBatch.reserved_quantity,
            MedicineBatch.expiry_date >= date.today(),
        )
        .first()
        is not None
    )

    return _serialize_directory_org(
        organization,
        reveal_contacts=organization.id in connected_ids,
        has_offers=has_offers,
    )
