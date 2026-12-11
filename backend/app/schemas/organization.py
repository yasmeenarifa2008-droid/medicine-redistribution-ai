
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class OrganizationResponse(BaseModel):
    id: int
    name: str
    organization_type: str
    location: str
    contact_email: Optional[str] = None
    phone: Optional[str] = None
    is_verified: bool
    is_active: bool

    model_config = ConfigDict(from_attributes=True)


class OrganizationListResponse(BaseModel):
    total: int
    organizations: list[OrganizationResponse]
