from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.constants import (
    STATUS_CANCELLED,
    STATUS_COMPLETED,
    STATUS_EXPIRED,
    STATUS_REJECTED,
    VERIFICATION_VERIFIED,
)
from app.models.agent import AgentActivityLog
from app.models.consumption import ConsumptionRecord
from app.models.coordination import BloodAvailability
from app.models.medicine import MedicineBatch
from app.models.organization import Organization
from app.models.redistribution import RedistributionRequest, Transfer
from app.models.specialist import SpecialistProfile, SpecialistRequest
from app.services.forecast_service import forecast_demand
from app.services.redistribution_service import (
    compute_request_quantities,
    medicine_specs_match,
)


def generate_organization_recommendations(
    db: Session,
    org: Organization,
    *,
    log_activity: bool = False,
) -> dict:
    """Deterministic, explainable agent recommendations using authorized real DB state.

    NEVER approves transfers, dispatches stock, assigns specialists, or makes clinical decisions.
    """
    today = date.today()
    recommendations: list[dict] = []

    own_batches = db.query(MedicineBatch).filter(MedicineBatch.organization_id == org.id).all()

    # 1. Approaching expiry alerts
    expiring = []
    for b in own_batches:
        days = (b.expiry_date - today).days
        if 0 <= days <= 30 and (b.quantity - (b.reserved_quantity or 0)) > 0:
            expiring.append({
                "batch_id": b.id,
                "medicine_name": b.medicine_name,
                "batch_number": b.batch_number,
                "unreserved_quantity": b.quantity - (b.reserved_quantity or 0),
                "days_remaining": days,
                "reason": f"Batch expires in {days} day(s) with unreserved stock remaining.",
            })
    if expiring:
        recommendations.append({
            "type": "EXPIRY_RISK",
            "priority": "HIGH",
            "title": f"{len(expiring)} batch(es) expiring within 30 days",
            "explanation": "Identified from organization inventory expiry dates; consider human-reviewed surplus offers.",
            "items": sorted(expiring, key=lambda x: x["days_remaining"])[:10],
            "requires_human_approval": True,
        })

    # 2. Forecast low-stock & surplus detection
    low_stock = []
    surplus_candidates = []
    for b in own_batches:
        records = db.query(ConsumptionRecord).filter(
            ConsumptionRecord.organization_id == org.id,
            func.lower(ConsumptionRecord.medicine_name) == b.medicine_name.lower(),
        ).all()
        if not records:
            continue
        fc = forecast_demand(records, forecast_days=30)
        unreserved = max(0, b.quantity - (b.reserved_quantity or 0))
        if b.expiry_date >= today and unreserved < fc["predicted_demand"]:
            low_stock.append({
                "medicine_name": b.medicine_name,
                "unreserved_quantity": unreserved,
                "predicted_30d_demand": fc["predicted_demand"],
                "estimated_gap": fc["predicted_demand"] - unreserved,
                "reason": f"Historical 30-day average ({fc['predicted_demand']}) exceeds unreserved stock ({unreserved}).",
            })
        elif b.expiry_date >= today and unreserved > fc["predicted_demand"] * 1.5 and unreserved > 0:
            surplus_candidates.append({
                "batch_id": b.id,
                "medicine_name": b.medicine_name,
                "unreserved_quantity": unreserved,
                "predicted_30d_demand": fc["predicted_demand"],
                "estimated_surplus": unreserved - fc["predicted_demand"],
                "reason": f"Unreserved stock ({unreserved}) exceeds 150% of 30-day baseline demand ({fc['predicted_demand']}).",
            })

    if low_stock:
        recommendations.append({
            "type": "LOW_STOCK_FORECAST",
            "priority": "HIGH",
            "title": f"{len(low_stock)} potential restock gap(s) detected",
            "explanation": "Computed from historical daily average consumption; verify with actual clinical demand.",
            "items": low_stock[:10],
            "requires_human_approval": True,
        })
    if surplus_candidates:
        recommendations.append({
            "type": "SURPLUS_CANDIDATE",
            "priority": "MEDIUM",
            "title": f"{len(surplus_candidates)} surplus candidate batch(es)",
            "explanation": "Batches with stock well above 30-day forecast baseline may be eligible for manual surplus offers.",
            "items": surplus_candidates[:10],
            "requires_human_approval": True,
        })

    # 3. Pharmacy match recommendations against open partner requests
    match_suggestions = []
    if org.is_verified:
        open_reqs = (
            db.query(RedistributionRequest, Organization)
            .join(Organization, RedistributionRequest.requesting_organization_id == Organization.id)
            .filter(
                RedistributionRequest.requesting_organization_id != org.id,
                RedistributionRequest.status.notin_(
                    [STATUS_CANCELLED, STATUS_REJECTED, STATUS_EXPIRED, STATUS_COMPLETED, "cancelled", "rejected", "completed"]
                ),
                Organization.is_verified.is_(True),
                Organization.is_active.is_(True),
            )
            .all()
        )
        for req, requester in open_reqs:
            qty_info = compute_request_quantities(db, req)
            if qty_info["remaining_quantity"] <= 0:
                continue
            for b in own_batches:
                avail = b.quantity - (b.reserved_quantity or 0)
                if avail <= 0 or b.expiry_date < today:
                    continue
                ok, reason = medicine_specs_match(req, b)
                if ok:
                    rec_qty = min(avail, qty_info["remaining_quantity"])
                    match_suggestions.append({
                        "request_id": req.id,
                        "requester_name": requester.name,
                        "medicine_name": req.medicine_name,
                        "remaining_quantity": qty_info["remaining_quantity"],
                        "batch_id": b.id,
                        "batch_number": b.batch_number,
                        "suggested_offer_quantity": rec_qty,
                        "partial": rec_qty < qty_info["remaining_quantity"],
                        "explanation": f"{reason} Can cover {rec_qty} of {qty_info['remaining_quantity']} remaining units.",
                    })
    if match_suggestions:
        recommendations.append({
            "type": "PARTNER_MATCH_SUGGESTION",
            "priority": "MEDIUM",
            "title": f"{len(match_suggestions)} deterministic request/batch match(es)",
            "explanation": "Matched on exact medicine specifications, unexpired stock, and verified partner status.",
            "items": match_suggestions[:10],
            "requires_human_approval": True,
        })

    # 4. Stale blood-bank availability reminders
    stale_cutoff = (datetime.now(timezone.utc) - timedelta(hours=24)).replace(tzinfo=None)
    stale_blood = db.query(BloodAvailability).filter(
        BloodAvailability.organization_id == org.id,
        BloodAvailability.is_synthetic.is_(False),
        BloodAvailability.last_updated_at < stale_cutoff,
    ).all()
    if stale_blood:
        recommendations.append({
            "type": "STALE_BLOOD_AVAILABILITY",
            "priority": "MEDIUM",
            "title": f"{len(stale_blood)} blood availability record(s) older than 24h",
            "explanation": "Stale entries should be updated or cleared to prevent misleading emergency coordination.",
            "items": [
                {"id": r.id, "blood_group": r.blood_group, "component_type": r.component_type, "last_updated_at": str(r.last_updated_at)}
                for r in stale_blood[:10]
            ],
            "requires_human_approval": True,
        })

    # Only persist activity log on explicit state-changing runs (never on pure HTTP GET reads).
    if log_activity:
        log_entry = AgentActivityLog(
            organization_id=org.id,
            action_type="RECOMMENDATIONS_GENERATED",
            entity_type="organization",
            entity_id=org.id,
            explanation=f"Generated {len(recommendations)} deterministic recommendation group(s) for {org.name}.",
            recommendation_json=json.dumps([r["type"] for r in recommendations]),
            human_approved=False,
        )
        db.add(log_entry)
        db.commit()

    return {
        "organization_id": org.id,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "autonomous_action_taken": False,
        "notice": "All recommendations are deterministic advisory outputs. Human review and approval are required.",
        "recommendations": recommendations,
    }


def get_platform_metrics(db: Session, org: Organization) -> dict:
    """Real live metrics scoped strictly to the signed-in organization (no synthetic inflation)."""
    my_reqs = db.query(RedistributionRequest).filter(
        RedistributionRequest.requesting_organization_id == org.id
    ).all()
    total_requested = sum(r.requested_quantity for r in my_reqs)
    total_allocated = 0
    total_dispatched = 0
    total_received = 0
    total_outstanding = 0
    for r in my_reqs:
        q = compute_request_quantities(db, r)
        total_allocated += q["allocated_quantity"]
        total_dispatched += q["dispatched_quantity"]
        total_received += q["received_quantity"]
        if r.status not in {STATUS_CANCELLED, STATUS_REJECTED, STATUS_EXPIRED, STATUS_COMPLETED, "cancelled", "rejected", "completed"}:
            total_outstanding += q["remaining_quantity"]

    expiring_30d = db.query(MedicineBatch).filter(
        MedicineBatch.organization_id == org.id,
        MedicineBatch.expiry_date >= date.today(),
        MedicineBatch.expiry_date <= date.today() + timedelta(days=30),
    ).count()

    transfers_count = db.query(Transfer).filter(
        (Transfer.sender_organization_id == org.id) | (Transfer.recipient_organization_id == org.id)
    ).count()

    specialist_requests = db.query(SpecialistRequest).filter(
        SpecialistRequest.requesting_hospital_id == org.id
    ).count()

    verified_specialists = db.query(SpecialistProfile).filter(
        SpecialistProfile.verification_status == VERIFICATION_VERIFIED
    ).count()

    return {
        "organization_id": org.id,
        "medicine_requested_units": total_requested,
        "quantity_allocated_units": total_allocated,
        "quantity_dispatched_units": total_dispatched,
        "quantity_received_units": total_received,
        "outstanding_units": total_outstanding,
        "expiring_within_30d_batches": expiring_30d,
        "transfers_count": transfers_count,
        "specialist_requests_count": specialist_requests,
        "verified_specialists_available": verified_specialists,
    }
