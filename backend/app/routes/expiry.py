
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.medicine import MedicineBatch
from app.models.organization import Organization
from app.security import get_current_organization
from app.services.expiry_service import (
    classify_expiry,
    get_redistribution_review
)

from datetime import date

router = APIRouter(prefix="/api/expiry", tags=["Expiry Alerts"])


@router.get("/alerts")
def get_expiry_alerts(
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization)
):

    batches = db.query(MedicineBatch).filter(
        MedicineBatch.organization_id == organization.id
    ).all()

    alerts = []

    for batch in batches:

        expiry_info = classify_expiry(batch.expiry_date)

        days_remaining = expiry_info["days_remaining"]

        review_status = get_redistribution_review(
            batch,
            days_remaining
        )

        alerts.append({
            "id": batch.id,
            "medicine_name": batch.medicine_name,
            "batch_number": batch.batch_number,
            "quantity": batch.quantity,
            "expiry_date": batch.expiry_date,
            "days_remaining": days_remaining,
            "risk_level": expiry_info["risk_level"],
            "batch_status": batch.batch_status,
            "redistribution_review": review_status
        })

    alerts.sort(key=lambda item: item["days_remaining"])

    return {
        "total_batches": len(alerts),
        "alerts": alerts
    }
