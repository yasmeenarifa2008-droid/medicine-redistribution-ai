from datetime import date, datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator


class MedicineFields(BaseModel):
    medicine_name: str = Field(min_length=2, max_length=150)
    manufacturer: str = Field(min_length=1, max_length=150)
    batch_number: str = Field(min_length=1, max_length=100)
    composition: Optional[str] = Field(default=None, max_length=250)
    strength: Optional[str] = Field(default=None, max_length=80)
    dosage_form: Optional[str] = Field(default=None, max_length=80)
    packaging: Optional[str] = Field(default=None, max_length=120)
    unit_of_measurement: Optional[str] = Field(default="units", max_length=40)
    location: Optional[str] = Field(default=None, max_length=150)
    manufacturing_date: date
    expiry_date: date
    quantity: int = Field(ge=0)
    storage_requirements: Optional[str] = Field(default=None, max_length=250)

    @model_validator(mode="after")
    def validate_dates(self):
        if self.expiry_date <= self.manufacturing_date:
            raise ValueError("Expiry date must be after manufacturing date")
        return self


class MedicineCreate(MedicineFields):
    organization_id: Optional[int] = None
    batch_status: str = Field(default="unlisted", max_length=30)


class MedicineUpdate(MedicineFields):
    organization_id: Optional[int] = None


class MedicineResponse(MedicineCreate):
    id: int
    offered_quantity: Optional[int] = None
    reserved_quantity: int = 0
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)
