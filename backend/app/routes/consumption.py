from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.consumption import ConsumptionRecord
from app.models.organization import Organization
from app.schemas.consumption import (
    ConsumptionCreate,
    ConsumptionListResponse,
    ConsumptionResponse,
)
from app.security import get_current_organization

router = APIRouter(prefix="/api/consumption", tags=["Consumption History"])


@router.post("/", response_model=ConsumptionResponse, status_code=201)
def add_consumption_record(
    record: ConsumptionCreate,
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization)
):
    new_record = ConsumptionRecord(
        organization_id=organization.id,
        medicine_name=record.medicine_name,
        consumption_date=record.consumption_date,
        quantity_used=record.quantity_used
    )
    db.add(new_record)
    db.commit()
    db.refresh(new_record)
    return new_record


@router.get("/", response_model=ConsumptionListResponse)
def get_consumption_records(
    medicine_name: str | None = Query(default=None, min_length=2, max_length=150),
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization)
):
    if start_date and end_date and start_date > end_date:
        raise HTTPException(
            status_code=422,
            detail="start_date must be on or before end_date"
        )

    query = db.query(ConsumptionRecord).filter(
        ConsumptionRecord.organization_id == organization.id
    )
    if medicine_name:
        normalized_name = medicine_name.strip().lower()
        query = query.filter(
            func.lower(ConsumptionRecord.medicine_name) == normalized_name
        )
    if start_date:
        query = query.filter(
            ConsumptionRecord.consumption_date >= start_date
        )
    if end_date:
        query = query.filter(
            ConsumptionRecord.consumption_date <= end_date
        )

    total = query.count()
    records = query.order_by(
        ConsumptionRecord.consumption_date.desc(),
        ConsumptionRecord.id.desc()
    ).offset(offset).limit(limit).all()

    return {"total": total, "records": records}
