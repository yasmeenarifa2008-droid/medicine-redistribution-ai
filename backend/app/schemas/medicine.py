
from datetime import date
from pydantic import BaseModel, Field, ConfigDict, model_validator
from typing import Optional


class MedicineFields(BaseModel):
    medicine_name: str = Field(min_length=2, max_length=150)
    manufacturer: str = Field(min_length=1, max_length=150)
    batch_number: str = Field(min_length=1, max_length=100)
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

    model_config = ConfigDict(from_attributes=True)
