import re
from typing import Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from app.constants import SUPPORTED_LANGUAGE_CODES


class OrganizationRegistration(BaseModel):
    organization_name: str = Field(min_length=2, max_length=150)
    organization_type: str = Field(min_length=2, max_length=50)
    role: Optional[str] = Field(default=None, max_length=30)
    email: str = Field(min_length=5, max_length=150)
    contact: str = Field(min_length=3, max_length=20)
    address: str = Field(min_length=2, max_length=150)
    address_line: Optional[str] = Field(default=None, max_length=250)
    city: Optional[str] = Field(default=None, max_length=100)
    state: Optional[str] = Field(default=None, max_length=100)
    country: Optional[str] = Field(default="India", max_length=100)
    postal_code: Optional[str] = Field(default=None, max_length=20)
    contact_person_name: Optional[str] = Field(default=None, max_length=120)
    contact_designation: Optional[str] = Field(default=None, max_length=120)
    operating_hours: Optional[str] = Field(default=None, max_length=120)
    preferred_language: str = Field(default="en", max_length=10)
    latitude: Optional[float] = Field(default=None, ge=-90, le=90)
    longitude: Optional[float] = Field(default=None, ge=-180, le=180)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", normalized):
            raise ValueError("Enter a valid email address")
        return normalized

    @field_validator("preferred_language")
    @classmethod
    def validate_language(cls, value: str) -> str:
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


class OrganizationLogin(BaseModel):
    email: str = Field(min_length=5, max_length=150)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", normalized):
            raise ValueError("Enter a valid email address")
        return normalized


class AdminLogin(BaseModel):
    email: str = Field(min_length=5, max_length=150)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", normalized):
            raise ValueError("Enter a valid email address")
        return normalized


class AdminAccountCreate(BaseModel):
    email: str = Field(min_length=5, max_length=150)
    display_name: str = Field(min_length=2, max_length=100)
    password: str = Field(min_length=12, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", normalized):
            raise ValueError("Enter a valid email address")
        return normalized


class AdminAccountCredentials(BaseModel):
    email: str = Field(min_length=5, max_length=150)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", normalized):
            raise ValueError("Enter a valid email address")
        return normalized
