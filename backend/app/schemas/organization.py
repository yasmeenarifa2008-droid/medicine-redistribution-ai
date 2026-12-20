
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator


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


class OrganizationProfileUpdate(BaseModel):
    location: str = Field(min_length=2, max_length=150)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)

    @model_validator(mode="after")
    def validate_coordinates(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Provide both latitude and longitude, or neither")
        return self
