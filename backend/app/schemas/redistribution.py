
from typing import Optional

from pydantic import BaseModel, Field, model_validator


class RedistributionOfferCreate(BaseModel):
    offered_quantity: int = Field(gt=0)


class RedistributionRequestCreate(BaseModel):
    batch_id: Optional[int] = Field(default=None, gt=0)
    requesting_organization_id: Optional[int] = Field(default=None, gt=0)
    requested_quantity: int = Field(gt=0)
    medicine_name: Optional[str] = Field(default=None, min_length=2, max_length=150)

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
