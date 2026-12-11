
from datetime import date


def classify_expiry(expiry_date, today=None):
    if today is None:
        today = date.today()

    days_remaining = (expiry_date - today).days

    if days_remaining < 0:
        risk_level = "expired"
    elif days_remaining <= 7:
        risk_level = "critical"
    elif days_remaining <= 30:
        risk_level = "high"
    elif days_remaining <= 90:
        risk_level = "medium"
    else:
        risk_level = "low"

    return {
        "days_remaining": days_remaining,
        "risk_level": risk_level
    }


def get_redistribution_review(batch, days_remaining):
    status = (batch.batch_status or "").lower()

    if days_remaining < 0:
        return "blocked_expired"

    if status != "available":
        return "blocked_status"

    return "requires_human_verification"
