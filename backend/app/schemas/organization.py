from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.constants import SUPPORTED_LANGUAGE_CODES


class OrganizationResponse(BaseModel):
    id: int
    name: str
    organization_type: str
    role: str = "PHARMACY"
    location: str
    address_line: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    country: Optional[str] = "India"
    postal_code: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    contact_person_name: Optional[str] = None
    contact_designation: Optional[str] = None
    operating_hours: Optional[str] = None
    contact_email: Optional[str] = None
    phone: Optional[str] = None
    contact_details_visible: bool = False
    is_verified: bool
    verification_status: str = "PENDING"
    is_active: bool
    last_inventory_update: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    has_available_offers: Optional[bool] = None

    model_config = ConfigDict(from_attributes=True)


class OrganizationListResponse(BaseModel):
    total: int
    organizations: list[OrganizationResponse]


class OrganizationProfileUpdate(BaseModel):
    location: str = Field(min_length=2, max_length=150)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    address_line: Optional[str] = Field(default=None, max_length=250)
    city: Optional[str] = Field(default=None, max_length=100)
    state: Optional[str] = Field(default=None, max_length=100)
    country: Optional[str] = Field(default=None, max_length=100)
    postal_code: Optional[str] = Field(default=None, max_length=20)
    phone: Optional[str] = Field(default=None, max_length=20)
    contact_person_name: Optional[str] = Field(default=None, max_length=120)
    contact_designation: Optional[str] = Field(default=None, max_length=120)
    operating_hours: Optional[str] = Field(default=None, max_length=120)
    preferred_language: Optional[str] = Field(default=None, max_length=10)

    @field_validator("preferred_language")
    @classmethod
    def validate_language(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().lower()
        if cleaned not in SUPPORTED_LANGUAGE_CODES:
            raise ValueError(
                f"Unsupported language. Choose one of: {', '.join(SUPPORTED_LANGUAGE_CODES)}"
            )
        return cleaned

    @model_validator(mode="after")
    def validate_coordinates(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Provide both latitude and longitude, or neither")
        return self


class LanguagePreferenceUpdate(BaseModel):
    preferred_language: str = Field(min_length=2, max_length=10)

    @field_validator("preferred_language")
    @classmethod
    def validate_language(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if cleaned not in SUPPORTED_LANGUAGE_CODES:
            raise ValueError(
                f"Unsupported language. Choose one of: {', '.join(SUPPORTED_LANGUAGE_CODES)}"
            )
        return cleaned
