
from typing import Optional

from pydantic import BaseModel, Field


class RedistributionOfferCreate(BaseModel):
    offered_quantity: int = Field(gt=0)


class RedistributionRequestCreate(BaseModel):
    batch_id: int = Field(gt=0)
    requesting_organization_id: Optional[int] = Field(default=None, gt=0)
    requested_quantity: int = Field(gt=0)


class RequestStatusUpdate(BaseModel):
    status: str
