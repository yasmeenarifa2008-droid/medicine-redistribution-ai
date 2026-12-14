
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.consumption import ConsumptionRecord
from app.models.organization import Organization
from app.models.medicine import MedicineBatch
from app.security import get_current_organization
from app.services.forecast_service import forecast_demand

router = APIRouter(
    prefix="/api/forecast",
    tags=["Demand Forecasting"]
)


@router.post("/seed-demo-data")
def seed_demo_data(
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization)
):
    """
    Creates fictional historical consumption records
    for demonstration. Safe to run more than once.
    """

    existing = db.query(ConsumptionRecord).filter(
        ConsumptionRecord.organization_id == organization.id
    ).count()

    if existing:
        return {
            "message": (
                "Existing consumption history found; synthetic demo data "
                "was not added"
            ),
            "records": existing,
            "synthetic_data": False
        }

    medicines = [
        ("Paracetamol 500mg", [120, 135, 128, 145, 150, 138]),
        ("Amoxicillin 250mg", [60, 65, 70, 68, 75, 72]),
        ("Cetirizine 10mg", [40, 45, 42, 48, 50, 46])
    ]

    today = date.today()

    records_created = 0
    for medicine_name, monthly_totals in medicines:
        for month_index, monthly_total in enumerate(monthly_totals):
            daily_base, remainder = divmod(monthly_total, 30)
            month_start = today - timedelta(
                days=(6 - month_index) * 30
            )
            for day_index in range(30):
                db.add(
                    ConsumptionRecord(
                        organization_id=organization.id,
                        medicine_name=medicine_name,
                        consumption_date=month_start + timedelta(days=day_index),
                        quantity_used=(
                            daily_base + (1 if day_index < remainder else 0)
                        )
                    )
                )
                records_created += 1

    db.commit()

    return {
        "message": (
            "Synthetic daily consumption data created for forecasting "
            "demonstrations"
        ),
        "organization_id": organization.id,
        "records_created": records_created,
        "synthetic_data": True
    }


@router.get("/demand")
def get_demand_forecast(
    medicine_name: str = Query(min_length=2, max_length=150),
    organization_id: int = Query(gt=0),
    forecast_days: int = Query(default=30, ge=1, le=365),
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization)
):
    if organization_id != organization.id:
        raise HTTPException(
            status_code=403,
            detail="You can only forecast demand for your organization"
        )

    normalized_name = medicine_name.strip().lower()
    records = db.query(ConsumptionRecord).filter(
        ConsumptionRecord.organization_id == organization_id,
        func.lower(ConsumptionRecord.medicine_name) == normalized_name
    ).order_by(
        ConsumptionRecord.consumption_date
    ).all()

    result = forecast_demand(records, forecast_days)

    return {
        "medicine_name": medicine_name.strip(),
        "organization_id": organization_id,
        "organization_name": organization.name,
        "historical_records": len(records),
        **result
    }


@router.get("/surplus")
def identify_surplus(
    organization_id: int = Query(gt=0),
    forecast_days: int = Query(default=30, ge=1, le=365),
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization)
):
    if organization_id != organization.id:
        raise HTTPException(
            status_code=403,
            detail="You can only analyze surplus for your organization"
        )

    batches = db.query(MedicineBatch).filter(
        MedicineBatch.organization_id == organization_id
    ).all()

    results = []

    for batch in batches:
        records = db.query(ConsumptionRecord).filter(
            ConsumptionRecord.organization_id == organization_id,
            func.lower(ConsumptionRecord.medicine_name)
            == batch.medicine_name.lower()
        ).all()

        forecast = forecast_demand(records, forecast_days)

        days_remaining = (
            batch.expiry_date - date.today()
        ).days

        eligible_for_review = (
            days_remaining >= 0
            and batch.batch_status == "available"
        )

        estimated_surplus = max(
            0,
            batch.quantity - forecast["predicted_demand"]
        )

        results.append({
            "batch_id": batch.id,
            "medicine_name": batch.medicine_name,
            "available_quantity": batch.quantity,
            "historical_records": len(records),
            "predicted_demand": forecast["predicted_demand"],
            "estimated_surplus": estimated_surplus,
            "days_remaining": days_remaining,
            "eligible_for_redistribution_review": eligible_for_review,
            "review_status": (
                "requires_human_verification"
                if eligible_for_review and estimated_surplus > 0
                else "not_eligible"
            )
        })

    return {
        "organization_id": organization_id,
        "forecast_days": forecast_days,
        "total_batches": len(results),
        "surplus_analysis": results
    }
