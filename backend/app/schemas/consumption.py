from datetime import date

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ConsumptionCreate(BaseModel):
    medicine_name: str = Field(min_length=2, max_length=150)
    consumption_date: date
    quantity_used: int = Field(ge=0)

    @field_validator("medicine_name")
    @classmethod
    def normalize_medicine_name(cls, value: str) -> str:
        normalized = value.strip()
        if len(normalized) < 2:
            raise ValueError("Medicine name must contain at least 2 characters")
        return normalized

    @model_validator(mode="after")
    def validate_consumption_date(self):
        if self.consumption_date > date.today():
            raise ValueError("Consumption date cannot be in the future")
        return self


class ConsumptionResponse(ConsumptionCreate):
    id: int
    organization_id: int

    model_config = ConfigDict(from_attributes=True)


class ConsumptionListResponse(BaseModel):
    total: int
    records: list[ConsumptionResponse]
