from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator


class RedistributionOfferCreate(BaseModel):
    offered_quantity: int = Field(gt=0)


class RedistributionRequestCreate(BaseModel):
    batch_id: Optional[int] = Field(default=None, gt=0)
    requesting_organization_id: Optional[int] = Field(default=None, gt=0)
    requested_quantity: int = Field(gt=0)
    medicine_name: Optional[str] = Field(default=None, min_length=2, max_length=150)
    composition: Optional[str] = Field(default=None, max_length=250)
    strength: Optional[str] = Field(default=None, max_length=80)
    dosage_form: Optional[str] = Field(default=None, max_length=80)
    packaging: Optional[str] = Field(default=None, max_length=120)
    standardized_code: Optional[str] = Field(default=None, max_length=80)
    unit_of_measurement: Optional[str] = Field(default="units", max_length=40)
    location: Optional[str] = Field(default=None, max_length=150)
    city: Optional[str] = Field(default=None, max_length=100)
    required_by_date: Optional[date] = None
    urgency: Literal["LOW", "NORMAL", "HIGH", "CRITICAL"] = "NORMAL"
    notes: Optional[str] = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def validate_request_target(self):
        if (self.batch_id is None) == (self.medicine_name is None):
            raise ValueError(
                "Provide either a batch_id or a medicine_name, but not both"
            )
        if self.medicine_name is not None:
            self.medicine_name = self.medicine_name.strip()
            if len(self.medicine_name) < 2:
                raise ValueError("Medicine name must contain at least 2 characters")
        return self


class RedistributionRequestMatch(BaseModel):
    batch_id: int = Field(gt=0)


class RequestStatusUpdate(BaseModel):
    status: str


class RequestOfferSubmit(BaseModel):
    batch_id: int = Field(gt=0)
    offered_quantity: int = Field(gt=0)
    notes: Optional[str] = Field(default=None, max_length=500)


class SurplusOfferPublish(BaseModel):
    batch_id: int = Field(gt=0)
    offered_quantity: int = Field(gt=0)
    notes: Optional[str] = Field(default=None, max_length=500)


class AllocationCounterPayload(BaseModel):
    counter_quantity: int = Field(gt=0)
    notes: Optional[str] = Field(default=None, max_length=500)


class TransferDispatchPayload(BaseModel):
    dispatched_quantity: int = Field(gt=0)
    carrier_info: Optional[str] = Field(default=None, max_length=200)
    tracking_reference: Optional[str] = Field(default=None, max_length=120)
    notes: Optional[str] = Field(default=None, max_length=500)


class TransferReceiptPayload(BaseModel):
    received_quantity: int = Field(ge=0)
    damaged_quantity: int = Field(default=0, ge=0)
    missing_quantity: int = Field(default=0, ge=0)
    discrepancy_notes: Optional[str] = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def validate_some_accounted(self):
        if self.received_quantity + self.damaged_quantity + self.missing_quantity <= 0:
            raise ValueError(
                "At least one unit must be accounted for as received, damaged, or missing"
            )
        return self


class RequestMessageCreate(BaseModel):
    body: str = Field(min_length=1, max_length=2000)
    allocation_id: Optional[int] = Field(default=None, gt=0)
    transfer_id: Optional[int] = Field(default=None, gt=0)
