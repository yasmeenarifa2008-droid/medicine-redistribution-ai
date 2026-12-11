
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.organization import Organization
from app.schemas.organization import (
    OrganizationListResponse,
    OrganizationResponse,
)
from app.security import get_current_organization

router = APIRouter(
    prefix="/api/organizations",
    tags=["Organizations"]
)


@router.get("/", response_model=OrganizationListResponse)
def get_organizations(
    db: Session = Depends(get_db),
    current_organization: Organization = Depends(get_current_organization)
):
    organizations = db.query(Organization).filter(
        Organization.is_verified.is_(True),
        Organization.is_active.is_(True)
    ).all()

    return {
        "total": len(organizations),
        "organizations": organizations
    }


@router.get("/{organization_id}", response_model=OrganizationResponse)
def get_organization(
    organization_id: int,
    db: Session = Depends(get_db),
    current_organization: Organization = Depends(get_current_organization)
):
    organization = db.query(Organization).filter(
        Organization.id == organization_id,
        Organization.is_verified.is_(True),
        Organization.is_active.is_(True)
    ).first()

    if not organization:
        raise HTTPException(
            status_code=404,
            detail="Organization not found"
        )

    return organization
