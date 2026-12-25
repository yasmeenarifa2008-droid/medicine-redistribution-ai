from __future__ import annotations

import json
from datetime import date, datetime, timezone

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.constants import (
    ACTIVE_ALLOCATION_STATUSES,
    PENDING_OFFER_STATUSES,
    STATUS_APPROVED,
    STATUS_AWAITING_APPROVAL,
    STATUS_CANCELLED,
    STATUS_COMPLETED,
    STATUS_DISPATCHED,
    STATUS_DISPUTED,
    STATUS_EXPIRED,
    STATUS_FULLY_ALLOCATED,
    STATUS_IN_TRANSIT,
    STATUS_OPEN,
    STATUS_PARTIALLY_ALLOCATED,
    STATUS_RECEIVED,
    STATUS_REJECTED,
)
from app.models.communication import RequestMessage
from app.models.medicine import MedicineBatch
from app.models.organization import Organization
from app.models.redistribution import RedistributionRequest, Transfer
from app.models.redistribution_v2 import (
    Allocation,
    StockMovement,
    SurplusOffer,
    TransferReceipt,
)
from app.services.audit_service import record_audit_event
from app.services.notification_service import notify_organization


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def normalize_spec(value: str | None) -> str:
    if not value:
        return ""
    return " ".join(str(value).casefold().strip().split())


def medicine_specs_match(request: RedistributionRequest, batch: MedicineBatch) -> tuple[bool, str]:
    """Validate deterministic specification match; never equate different medicines/strengths."""
    if not request.medicine_name or normalize_spec(request.medicine_name) != normalize_spec(batch.medicine_name):
        return False, "Medicine name does not match the request exactly."

    checks = (
        ("composition", request.composition, batch.composition),
        ("strength", request.strength, batch.strength),
        ("dosage_form", request.dosage_form, batch.dosage_form),
        ("packaging", request.packaging, batch.packaging),
    )
    for label, req_val, batch_val in checks:
        req_norm = normalize_spec(req_val)
        if not req_norm:
            continue
        batch_norm = normalize_spec(batch_val)
        if not batch_norm:
            return False, f"Batch is missing required specification: {label.replace('_', ' ')}."
        if req_norm != batch_norm:
            return (
                False,
                f"Specification mismatch for {label.replace('_', ' ')}: "
                f"requested '{req_val}', batch has '{batch_val}'.",
            )
    return True, "Matched all specified medicine attributes."


def _lock_for_update(query, db: Session):
    """Use SELECT ... FOR UPDATE on databases that support row locking (e.g. PostgreSQL)."""
    dialect = db.bind.dialect.name if db.bind is not None else "sqlite"
    if dialect != "sqlite":
        return query.with_for_update()
    return query


def _post_system_message(
    db: Session,
    *,
    request_id: int,
    body: str,
    message_type: str = "SYSTEM",
    sender_org_id: int | None = None,
    allocation_id: int | None = None,
    transfer_id: int | None = None,
    metadata: dict | None = None,
) -> None:
    db.add(
        RequestMessage(
            request_id=request_id,
            allocation_id=allocation_id,
            transfer_id=transfer_id,
            sender_organization_id=sender_org_id,
            message_type=message_type,
            body=body,
            metadata_json=json.dumps(metadata, default=str) if metadata else None,
        )
    )


def compute_request_quantities(db: Session, request: RedistributionRequest) -> dict:
    """Compute authoritative fulfilment quantities directly from active allocations."""
    allocations = (
        db.query(Allocation)
        .filter(Allocation.request_id == request.id)
        .all()
    )
    active = [a for a in allocations if a.status in ACTIVE_ALLOCATION_STATUSES]
    pending_offers = [a for a in allocations if a.status in PENDING_OFFER_STATUSES]

    allocated_qty = sum(a.allocated_quantity for a in active)
    pending_offer_qty = sum(a.allocated_quantity for a in pending_offers)
    reserved_qty = sum(
        a.allocated_quantity
        for a in active
        if a.stock_reserved and not a.stock_deducted
    )
    dispatched_qty = sum(a.dispatched_quantity for a in active)
    received_qty = sum(a.received_quantity for a in active)
    damaged_qty = sum(a.damaged_quantity for a in active)
    missing_qty = sum(a.missing_quantity for a in active)
    remaining_qty = max(0, request.requested_quantity - allocated_qty)

    # Legacy single-batch approved/completed fallback when no Allocation rows exist
    if not allocations and request.status in {"approved", "completed"}:
        allocated_qty = request.requested_quantity
        remaining_qty = 0
        if request.status == "completed":
            received_qty = request.requested_quantity

    return {
        "requested_quantity": request.requested_quantity,
        "allocated_quantity": allocated_qty,
        "pending_offer_quantity": pending_offer_qty,
        "reserved_quantity": reserved_qty,
        "dispatched_quantity": dispatched_qty,
        "received_quantity": received_qty,
        "damaged_quantity": damaged_qty,
        "missing_quantity": missing_qty,
        "remaining_quantity": remaining_qty,
        "allocations_count": len(allocations),
        "active_allocations_count": len(active),
        "pending_offers_count": len(pending_offers),
    }


def sync_request_status(db: Session, request: RedistributionRequest) -> str:
    """Recompute and persist request.allocated_quantity and derived lifecycle status."""
    if request.status in {STATUS_CANCELLED, STATUS_REJECTED, STATUS_EXPIRED, "cancelled", "rejected"}:
        return request.status

    allocations = (
        db.query(Allocation)
        .filter(Allocation.request_id == request.id)
        .all()
    )
    active = [a for a in allocations if a.status in ACTIVE_ALLOCATION_STATUSES]
    allocated_qty = sum(a.allocated_quantity for a in active)
    request.allocated_quantity = allocated_qty

    if not active:
        request.status = STATUS_OPEN if request.status.isupper() else request.status
        if request.status not in {"pending", STATUS_OPEN}:
            request.status = STATUS_OPEN
        return request.status

    all_completed = all(a.status == STATUS_COMPLETED for a in active)
    if allocated_qty >= request.requested_quantity and all_completed:
        request.status = STATUS_COMPLETED
    elif allocated_qty >= request.requested_quantity:
        request.status = STATUS_FULLY_ALLOCATED
    else:
        request.status = STATUS_PARTIALLY_ALLOCATED

    return request.status


def submit_offer_for_request(
    db: Session,
    *,
    offering_org: Organization,
    request_id: int,
    batch_id: int,
    offered_quantity: int,
    notes: str | None = None,
) -> Allocation:
    """Submit a partial or full offer against an open/partially allocated request.

    Does NOT reserve or deduct stock yet; reservation happens atomically upon acceptance.
    """
    if not offering_org.is_verified or not offering_org.is_active:
        raise HTTPException(
            status_code=403,
            detail="Only verified, active organizations can publish medicine offers.",
        )

    request = _lock_for_update(
        db.query(RedistributionRequest).filter(RedistributionRequest.id == request_id),
        db,
    ).first()
    if request is None:
        raise HTTPException(status_code=404, detail="Medicine request not found.")
    if request.status in {STATUS_CANCELLED, STATUS_REJECTED, STATUS_EXPIRED, STATUS_COMPLETED, "cancelled", "rejected", "completed"}:
        raise HTTPException(status_code=409, detail="This request is no longer accepting offers.")
    if request.requesting_organization_id == offering_org.id:
        raise HTTPException(status_code=400, detail="You cannot submit an offer against your own request.")

    requester = db.query(Organization).filter(
        Organization.id == request.requesting_organization_id,
        Organization.is_verified.is_(True),
        Organization.is_active.is_(True),
    ).first()
    if requester is None:
        raise HTTPException(
            status_code=409,
            detail="The requesting organization must be verified and active.",
        )

    quantities = compute_request_quantities(db, request)
    if quantities["remaining_quantity"] <= 0:
        raise HTTPException(status_code=409, detail="This request is already fully allocated.")
    if offered_quantity > quantities["remaining_quantity"]:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Offered quantity ({offered_quantity}) exceeds the remaining "
                f"outstanding quantity ({quantities['remaining_quantity']})."
            ),
        )

    batch = _lock_for_update(
        db.query(MedicineBatch).filter(
            MedicineBatch.id == batch_id,
            MedicineBatch.organization_id == offering_org.id,
        ),
        db,
    ).first()
    if batch is None:
        raise HTTPException(status_code=404, detail="Batch not found in your organization's inventory.")
    if batch.expiry_date < date.today():
        raise HTTPException(status_code=400, detail="Expired medicine batches cannot be offered.")

    spec_ok, spec_reason = medicine_specs_match(request, batch)
    if not spec_ok:
        raise HTTPException(status_code=400, detail=spec_reason)

    unreserved = batch.quantity - (batch.reserved_quantity or 0)
    if unreserved < offered_quantity:
        raise HTTPException(
            status_code=409,
            detail=f"Insufficient unreserved stock in batch. Available: {unreserved} units.",
        )

    offer = SurplusOffer(
        batch_id=batch.id,
        offering_organization_id=offering_org.id,
        target_request_id=request.id,
        offered_quantity=offered_quantity,
        reserved_quantity=0,
        status=STATUS_AWAITING_APPROVAL,
        notes=notes,
    )
    db.add(offer)
    db.flush()

    allocation = Allocation(
        request_id=request.id,
        offer_id=offer.id,
        batch_id=batch.id,
        offering_organization_id=offering_org.id,
        requesting_organization_id=request.requesting_organization_id,
        allocated_quantity=offered_quantity,
        status=STATUS_AWAITING_APPROVAL,
        offer_notes=notes,
        stock_reserved=False,
        stock_deducted=False,
    )
    db.add(allocation)
    db.flush()

    _post_system_message(
        db,
        request_id=request.id,
        allocation_id=allocation.id,
        sender_org_id=offering_org.id,
        message_type="OFFER_EVENT",
        body=(
            f"{offering_org.name} offered {offered_quantity} units from batch "
            f"{batch.batch_number} (expires {batch.expiry_date})."
        ),
        metadata={"event": "offer_submitted", "offered_quantity": offered_quantity},
    )
    notify_organization(
        db,
        organization_id=request.requesting_organization_id,
        event_type="OFFER_RECEIVED",
        title=f"New offer for {request.medicine_name}",
        body=f"{offering_org.name} offered {offered_quantity} units on request #{request.id}.",
        entity_type="allocation",
        entity_id=allocation.id,
    )
    record_audit_event(
        db,
        action="OFFER_SUBMITTED",
        entity_type="allocation",
        entity_id=allocation.id,
        organization_id=offering_org.id,
        actor_type="ORGANIZATION",
        actor_id=offering_org.id,
        actor_role=offering_org.role,
        summary=(
            f"Offered {offered_quantity} units of {batch.medicine_name} "
            f"for request #{request.id}"
        ),
    )
    db.commit()
    db.refresh(allocation)
    return allocation


def accept_allocation_offer(
    db: Session,
    *,
    requesting_org: Organization,
    allocation_id: int,
) -> tuple[Allocation, Transfer, dict]:
    """Atomically approve an offer, reserve stock on sender's batch, and create an independent Transfer.

    Prevents:
    - Self-approval by offering organization
    - Over-allocation beyond request.requested_quantity
    - Over-reservation / negative stock on sender's batch
    - Premature physical deduction (stock stays in sender's batch until receipt!)
    """
    if not requesting_org.is_verified or not requesting_org.is_active:
        raise HTTPException(
            status_code=403,
            detail="Only verified organizations can accept medicine offers.",
        )

    allocation = _lock_for_update(
        db.query(Allocation).filter(Allocation.id == allocation_id),
        db,
    ).first()
    if allocation is None:
        raise HTTPException(status_code=404, detail="Offer allocation not found.")

    if allocation.offering_organization_id == requesting_org.id:
        raise HTTPException(
            status_code=403,
            detail="An organization cannot approve its own offer on behalf of another organization.",
        )
    if allocation.requesting_organization_id != requesting_org.id:
        raise HTTPException(
            status_code=403,
            detail="Only the requesting organization can accept this offer.",
        )
    if allocation.status not in PENDING_OFFER_STATUSES:
        raise HTTPException(
            status_code=409,
            detail=f"This offer cannot be accepted from status '{allocation.status}'.",
        )

    request = _lock_for_update(
        db.query(RedistributionRequest).filter(RedistributionRequest.id == allocation.request_id),
        db,
    ).first()
    if request is None:
        db.rollback()
        raise HTTPException(status_code=404, detail="Associated request not found.")
    if request.status in {STATUS_CANCELLED, STATUS_REJECTED, STATUS_EXPIRED, STATUS_COMPLETED, "cancelled", "rejected", "completed"}:
        db.rollback()
        raise HTTPException(status_code=409, detail="Request is no longer open for allocation.")

    offering_org = db.query(Organization).filter(
        Organization.id == allocation.offering_organization_id,
        Organization.is_verified.is_(True),
        Organization.is_active.is_(True),
    ).first()
    if offering_org is None:
        db.rollback()
        raise HTTPException(status_code=409, detail="Offering organization must be active and verified.")

    # Check remaining quantity inside transaction (excluding this pending offer itself)
    active_sum = (
        db.query(func.coalesce(func.sum(Allocation.allocated_quantity), 0))
        .filter(
            Allocation.request_id == request.id,
            Allocation.id != allocation.id,
            Allocation.status.in_(ACTIVE_ALLOCATION_STATUSES),
        )
        .scalar()
    ) or 0
    remaining_before = request.requested_quantity - active_sum
    if allocation.allocated_quantity > remaining_before:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail=(
                f"Cannot approve {allocation.allocated_quantity} units; "
                f"only {max(0, remaining_before)} units remain outstanding on request #{request.id}."
            ),
        )

    # Atomic conditional reservation on sender's batch (NEVER deduct quantity here!)
    reserved_updated = (
        db.query(MedicineBatch)
        .filter(
            MedicineBatch.id == allocation.batch_id,
            MedicineBatch.organization_id == allocation.offering_organization_id,
            MedicineBatch.expiry_date >= date.today(),
            (MedicineBatch.quantity - MedicineBatch.reserved_quantity) >= allocation.allocated_quantity,
        )
        .update(
            {
                MedicineBatch.reserved_quantity: (
                    MedicineBatch.reserved_quantity + allocation.allocated_quantity
                ),
            },
            synchronize_session=False,
        )
    )
    if reserved_updated != 1:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Insufficient unreserved stock or batch expired before reservation could complete.",
        )

    # Atomic state claim on Allocation to prevent duplicate approval
    claimed = (
        db.query(Allocation)
        .filter(
            Allocation.id == allocation.id,
            Allocation.status.in_(PENDING_OFFER_STATUSES),
        )
        .update(
            {
                Allocation.status: STATUS_APPROVED,
                Allocation.stock_reserved: True,
                Allocation.approved_by_org_id: requesting_org.id,
                Allocation.updated_at: _now(),
            },
            synchronize_session=False,
        )
    )
    if claimed != 1:
        db.rollback()
        raise HTTPException(status_code=409, detail="Offer status changed concurrently.")

    if allocation.offer_id:
        db.query(SurplusOffer).filter(SurplusOffer.id == allocation.offer_id).update(
            {
                SurplusOffer.status: "ACCEPTED",
                SurplusOffer.reserved_quantity: allocation.allocated_quantity,
                SurplusOffer.updated_at: _now(),
            },
            synchronize_session=False,
        )

    db.refresh(allocation)

    # Stock movement ledger entry for reservation
    db.add(
        StockMovement(
            batch_id=allocation.batch_id,
            organization_id=allocation.offering_organization_id,
            movement_type="RESERVE",
            quantity_delta=0,
            reserved_delta=allocation.allocated_quantity,
            reference_type="allocation",
            reference_id=allocation.id,
            actor_type="ORGANIZATION",
            actor_id=requesting_org.id,
            notes=f"Reserved for request #{request.id} (allocation #{allocation.id})",
        )
    )

    transfer = Transfer(
        request_id=request.id,
        allocation_id=allocation.id,
        sender_organization_id=allocation.offering_organization_id,
        recipient_organization_id=requesting_org.id,
        batch_id=allocation.batch_id,
        dispatched_quantity=0,
        received_quantity=0,
        damaged_quantity=0,
        missing_quantity=0,
        status=STATUS_APPROVED,
    )
    db.add(transfer)
    db.flush()

    sync_request_status(db, request)
    quantities = compute_request_quantities(db, request)

    _post_system_message(
        db,
        request_id=request.id,
        allocation_id=allocation.id,
        transfer_id=transfer.id,
        sender_org_id=requesting_org.id,
        message_type="OFFER_EVENT",
        body=(
            f"{requesting_org.name} accepted {allocation.allocated_quantity} units "
            f"from {offering_org.name}. Stock reserved; remaining outstanding quantity: "
            f"{quantities['remaining_quantity']}."
        ),
        metadata={
            "event": "offer_accepted",
            "allocated_quantity": allocation.allocated_quantity,
            "remaining_quantity": quantities["remaining_quantity"],
            "transfer_id": transfer.id,
        },
    )
    notify_organization(
        db,
        organization_id=offering_org.id,
        event_type="OFFER_ACCEPTED",
        title=f"Offer accepted for {request.medicine_name}",
        body=(
            f"{requesting_org.name} accepted your offer of {allocation.allocated_quantity} units "
            f"(Transfer #{transfer.id}). Please record dispatch when ready."
        ),
        entity_type="transfer",
        entity_id=transfer.id,
    )
    notify_organization(
        db,
        organization_id=requesting_org.id,
        event_type="STOCK_RESERVED",
        title=f"Stock reserved for request #{request.id}",
        body=(
            f"{allocation.allocated_quantity} units reserved. Outstanding quantity is now "
            f"{quantities['remaining_quantity']} units."
        ),
        entity_type="request",
        entity_id=request.id,
    )
    record_audit_event(
        db,
        action="ALLOCATION_APPROVED",
        entity_type="allocation",
        entity_id=allocation.id,
        organization_id=requesting_org.id,
        actor_type="ORGANIZATION",
        actor_id=requesting_org.id,
        actor_role=requesting_org.role,
        summary=(
            f"Accepted {allocation.allocated_quantity} units from {offering_org.name} "
            f"on request #{request.id}; remaining={quantities['remaining_quantity']}"
        ),
    )

    db.commit()
    db.refresh(allocation)
    db.refresh(transfer)
    return allocation, transfer, quantities


def reject_allocation_offer(
    db: Session,
    *,
    requesting_org: Organization,
    allocation_id: int,
    reason: str | None = None,
) -> Allocation:
    allocation = db.query(Allocation).filter(Allocation.id == allocation_id).first()
    if allocation is None:
        raise HTTPException(status_code=404, detail="Offer allocation not found.")
    if allocation.requesting_organization_id != requesting_org.id:
        raise HTTPException(status_code=403, detail="Only the requesting organization can reject this offer.")
    if allocation.status not in PENDING_OFFER_STATUSES:
        raise HTTPException(status_code=409, detail="Only pending offers can be rejected.")

    allocation.status = STATUS_REJECTED
    allocation.counter_notes = reason
    if allocation.offer_id:
        db.query(SurplusOffer).filter(SurplusOffer.id == allocation.offer_id).update(
            {SurplusOffer.status: STATUS_REJECTED, SurplusOffer.updated_at: _now()},
            synchronize_session=False,
        )

    _post_system_message(
        db,
        request_id=allocation.request_id,
        allocation_id=allocation.id,
        sender_org_id=requesting_org.id,
        message_type="OFFER_EVENT",
        body=f"{requesting_org.name} rejected the offer of {allocation.allocated_quantity} units."
        + (f" Note: {reason}" if reason else ""),
    )
    notify_organization(
        db,
        organization_id=allocation.offering_organization_id,
        event_type="OFFER_REJECTED",
        title=f"Offer declined on request #{allocation.request_id}",
        body=f"{requesting_org.name} declined your offer of {allocation.allocated_quantity} units.",
        entity_type="allocation",
        entity_id=allocation.id,
    )
    record_audit_event(
        db,
        action="ALLOCATION_REJECTED",
        entity_type="allocation",
        entity_id=allocation.id,
        organization_id=requesting_org.id,
        actor_type="ORGANIZATION",
        actor_id=requesting_org.id,
        actor_role=requesting_org.role,
        summary=f"Rejected offer #{allocation.id} on request #{allocation.request_id}",
    )
    db.commit()
    db.refresh(allocation)
    return allocation


def counter_allocation_offer(
    db: Session,
    *,
    requesting_org: Organization,
    allocation_id: int,
    counter_quantity: int,
    notes: str | None = None,
) -> Allocation:
    allocation = db.query(Allocation).filter(Allocation.id == allocation_id).first()
    if allocation is None:
        raise HTTPException(status_code=404, detail="Offer allocation not found.")
    if allocation.requesting_organization_id != requesting_org.id:
        raise HTTPException(status_code=403, detail="Only the requesting organization can counter this offer.")
    if allocation.status not in PENDING_OFFER_STATUSES:
        raise HTTPException(status_code=409, detail="Only pending offers can be countered.")

    request = db.query(RedistributionRequest).filter(
        RedistributionRequest.id == allocation.request_id
    ).first()
    quantities = compute_request_quantities(db, request)
    if counter_quantity > quantities["remaining_quantity"]:
        raise HTTPException(
            status_code=409,
            detail=f"Counter quantity ({counter_quantity}) exceeds remaining need ({quantities['remaining_quantity']}).",
        )

    allocation.status = "COUNTERED"
    allocation.counter_quantity = counter_quantity
    allocation.counter_notes = notes
    if allocation.offer_id:
        db.query(SurplusOffer).filter(SurplusOffer.id == allocation.offer_id).update(
            {SurplusOffer.status: "COUNTERED", SurplusOffer.updated_at: _now()},
            synchronize_session=False,
        )

    _post_system_message(
        db,
        request_id=allocation.request_id,
        allocation_id=allocation.id,
        sender_org_id=requesting_org.id,
        message_type="OFFER_EVENT",
        body=(
            f"{requesting_org.name} proposed a counter-offer of {counter_quantity} units "
            f"(original offer: {allocation.allocated_quantity} units)."
            + (f" Note: {notes}" if notes else "")
        ),
    )
    notify_organization(
        db,
        organization_id=allocation.offering_organization_id,
        event_type="COUNTER_OFFER",
        title=f"Counter-offer on request #{allocation.request_id}",
        body=f"{requesting_org.name} requested {counter_quantity} units instead of {allocation.allocated_quantity}.",
        entity_type="allocation",
        entity_id=allocation.id,
    )
    record_audit_event(
        db,
        action="ALLOCATION_COUNTERED",
        entity_type="allocation",
        entity_id=allocation.id,
        organization_id=requesting_org.id,
        actor_type="ORGANIZATION",
        actor_id=requesting_org.id,
        actor_role=requesting_org.role,
        summary=f"Countered offer #{allocation.id} with {counter_quantity} units",
    )
    db.commit()
    db.refresh(allocation)
    return allocation


def accept_counter_offer_by_sender(
    db: Session,
    *,
    offering_org: Organization,
    allocation_id: int,
) -> Allocation:
    """Allow the offering pharmacy to confirm a requester's counter-quantity before requester accepts."""
    allocation = db.query(Allocation).filter(Allocation.id == allocation_id).first()
    if allocation is None:
        raise HTTPException(status_code=404, detail="Offer allocation not found.")
    if allocation.offering_organization_id != offering_org.id:
        raise HTTPException(status_code=403, detail="Only the offering organization can update this counter-offer.")
    if allocation.status != "COUNTERED" or not allocation.counter_quantity:
        raise HTTPException(status_code=409, detail="This offer does not have an active counter-offer.")

    batch = db.query(MedicineBatch).filter(
        MedicineBatch.id == allocation.batch_id,
        MedicineBatch.organization_id == offering_org.id,
    ).first()
    if batch is None or (batch.quantity - batch.reserved_quantity) < allocation.counter_quantity:
        raise HTTPException(status_code=409, detail="Insufficient unreserved stock for counter quantity.")

    allocation.allocated_quantity = allocation.counter_quantity
    allocation.counter_quantity = None
    allocation.status = STATUS_AWAITING_APPROVAL
    _post_system_message(
        db,
        request_id=allocation.request_id,
        allocation_id=allocation.id,
        sender_org_id=offering_org.id,
        message_type="OFFER_EVENT",
        body=f"{offering_org.name} updated the offer to {allocation.allocated_quantity} units. Ready for acceptance.",
    )
    notify_organization(
        db,
        organization_id=allocation.requesting_organization_id,
        event_type="COUNTER_ACCEPTED",
        title=f"Updated offer on request #{allocation.request_id}",
        body=f"{offering_org.name} agreed to supply {allocation.allocated_quantity} units. You may now accept.",
        entity_type="allocation",
        entity_id=allocation.id,
    )
    db.commit()
    db.refresh(allocation)
    return allocation


def cancel_allocation(
    db: Session,
    *,
    actor_org: Organization,
    allocation_id: int,
) -> tuple[Allocation, dict]:
    """Cancel an awaiting or approved (pre-dispatch) allocation and atomically release reserved stock."""
    allocation = _lock_for_update(
        db.query(Allocation).filter(Allocation.id == allocation_id),
        db,
    ).first()
    if allocation is None:
        raise HTTPException(status_code=404, detail="Allocation not found.")
    if actor_org.id not in {allocation.offering_organization_id, allocation.requesting_organization_id}:
        raise HTTPException(status_code=403, detail="Not authorized to cancel this allocation.")
    if allocation.status not in {STATUS_AWAITING_APPROVAL, "COUNTERED", STATUS_APPROVED}:
        raise HTTPException(
            status_code=409,
            detail="Allocations that have already been dispatched cannot be cancelled.",
        )

    was_reserved = allocation.stock_reserved and not allocation.stock_deducted
    if was_reserved:
        released = (
            db.query(MedicineBatch)
            .filter(
                MedicineBatch.id == allocation.batch_id,
                MedicineBatch.reserved_quantity >= allocation.allocated_quantity,
            )
            .update(
                {
                    MedicineBatch.reserved_quantity: (
                        MedicineBatch.reserved_quantity - allocation.allocated_quantity
                    ),
                },
                synchronize_session=False,
            )
        )
        if released != 1:
            db.rollback()
            raise HTTPException(status_code=409, detail="Reserved stock state changed concurrently.")
        db.add(
            StockMovement(
                batch_id=allocation.batch_id,
                organization_id=allocation.offering_organization_id,
                movement_type="RELEASE",
                quantity_delta=0,
                reserved_delta=-allocation.allocated_quantity,
                reference_type="allocation",
                reference_id=allocation.id,
                actor_type="ORGANIZATION",
                actor_id=actor_org.id,
                notes=f"Released reservation for cancelled allocation #{allocation.id}",
            )
        )
        allocation.stock_reserved = False

    allocation.status = STATUS_CANCELLED
    allocation.updated_at = _now()

    if allocation.offer_id:
        db.query(SurplusOffer).filter(SurplusOffer.id == allocation.offer_id).update(
            {
                SurplusOffer.status: STATUS_CANCELLED,
                SurplusOffer.reserved_quantity: 0,
                SurplusOffer.updated_at: _now(),
            },
            synchronize_session=False,
        )

    db.query(Transfer).filter(Transfer.allocation_id == allocation.id).update(
        {Transfer.status: STATUS_CANCELLED, Transfer.updated_at: _now()},
        synchronize_session=False,
    )

    request = db.query(RedistributionRequest).filter(
        RedistributionRequest.id == allocation.request_id
    ).first()
    sync_request_status(db, request)
    quantities = compute_request_quantities(db, request)

    other_org_id = (
        allocation.offering_organization_id
        if actor_org.id == allocation.requesting_organization_id
        else allocation.requesting_organization_id
    )
    notify_organization(
        db,
        organization_id=other_org_id,
        event_type="ALLOCATION_CANCELLED",
        title=f"Allocation cancelled on request #{request.id}",
        body=(
            f"{actor_org.name} cancelled allocation #{allocation.id} "
            f"({allocation.allocated_quantity} units). Outstanding quantity is now "
            f"{quantities['remaining_quantity']}."
        ),
        entity_type="request",
        entity_id=request.id,
    )
    _post_system_message(
        db,
        request_id=request.id,
        allocation_id=allocation.id,
        sender_org_id=actor_org.id,
        message_type="OFFER_EVENT",
        body=(
            f"{actor_org.name} cancelled allocation #{allocation.id}. "
            f"Reservation released. Outstanding quantity: {quantities['remaining_quantity']}."
        ),
    )
    record_audit_event(
        db,
        action="ALLOCATION_CANCELLED",
        entity_type="allocation",
        entity_id=allocation.id,
        organization_id=actor_org.id,
        actor_type="ORGANIZATION",
        actor_id=actor_org.id,
        actor_role=actor_org.role,
        summary=f"Cancelled allocation #{allocation.id} on request #{request.id}",
    )
    db.commit()
    db.refresh(allocation)
    return allocation, quantities


def record_transfer_dispatch(
    db: Session,
    *,
    sender_org: Organization,
    transfer_id: int,
    dispatched_quantity: int,
    carrier_info: str | None = None,
    tracking_reference: str | None = None,
    notes: str | None = None,
) -> Transfer:
    transfer = db.query(Transfer).filter(Transfer.id == transfer_id).first()
    if transfer is None:
        raise HTTPException(status_code=404, detail="Transfer not found.")
    if transfer.sender_organization_id != sender_org.id:
        raise HTTPException(status_code=403, detail="Only the sending organization can record dispatch.")
    if transfer.status not in {STATUS_APPROVED, "approved"}:
        raise HTTPException(status_code=409, detail=f"Cannot dispatch a transfer in status '{transfer.status}'.")

    allocation = db.query(Allocation).filter(Allocation.id == transfer.allocation_id).first()
    if allocation is None:
        raise HTTPException(status_code=409, detail="Transfer is missing allocation linkage.")
    if dispatched_quantity > allocation.allocated_quantity:
        raise HTTPException(
            status_code=400,
            detail=f"Dispatched quantity ({dispatched_quantity}) cannot exceed allocated quantity ({allocation.allocated_quantity}).",
        )

    now = _now()
    updated = (
        db.query(Transfer)
        .filter(Transfer.id == transfer.id, Transfer.status.in_({STATUS_APPROVED, "approved"}))
        .update(
            {
                Transfer.status: STATUS_DISPATCHED,
                Transfer.dispatched_quantity: dispatched_quantity,
                Transfer.carrier_info: carrier_info,
                Transfer.tracking_reference: tracking_reference,
                Transfer.dispatched_at: now,
                Transfer.updated_at: now,
            },
            synchronize_session=False,
        )
    )
    if updated != 1:
        db.rollback()
        raise HTTPException(status_code=409, detail="Transfer status changed before dispatch could be recorded.")

    allocation.status = STATUS_DISPATCHED
    allocation.dispatched_quantity = dispatched_quantity
    allocation.updated_at = now
    db.refresh(transfer)

    _post_system_message(
        db,
        request_id=transfer.request_id,
        allocation_id=allocation.id,
        transfer_id=transfer.id,
        sender_org_id=sender_org.id,
        message_type="TRANSFER_EVENT",
        body=(
            f"{sender_org.name} dispatched {dispatched_quantity} units "
            f"(Transfer #{transfer.id})"
            + (f" via {carrier_info}" if carrier_info else "")
            + (f", Ref: {tracking_reference}" if tracking_reference else "")
            + (f". {notes}" if notes else ".")
        ),
    )
    notify_organization(
        db,
        organization_id=transfer.recipient_organization_id,
        event_type="TRANSFER_DISPATCHED",
        title=f"Transfer #{transfer.id} dispatched",
        body=f"{sender_org.name} dispatched {dispatched_quantity} units. Please confirm actual receipt upon delivery.",
        entity_type="transfer",
        entity_id=transfer.id,
    )
    record_audit_event(
        db,
        action="TRANSFER_DISPATCHED",
        entity_type="transfer",
        entity_id=transfer.id,
        organization_id=sender_org.id,
        actor_type="ORGANIZATION",
        actor_id=sender_org.id,
        actor_role=sender_org.role,
        summary=f"Dispatched {dispatched_quantity} units for transfer #{transfer.id}",
    )
    db.commit()
    db.refresh(transfer)
    return transfer


def confirm_transfer_receipt(
    db: Session,
    *,
    recipient_org: Organization,
    transfer_id: int,
    received_quantity: int,
    damaged_quantity: int = 0,
    missing_quantity: int = 0,
    discrepancy_notes: str | None = None,
) -> tuple[Transfer, TransferReceipt, dict]:
    """Recipient confirms actual received quantity. Sender can NEVER confirm receipt.

    Updates sender and recipient inventory strictly through StockMovement records.
    Supports partial receipt and discrepancy tracking while preventing double-confirmation.
    """
    transfer = _lock_for_update(
        db.query(Transfer).filter(Transfer.id == transfer_id),
        db,
    ).first()
    if transfer is None:
        raise HTTPException(status_code=404, detail="Transfer not found.")
    if transfer.sender_organization_id == recipient_org.id:
        raise HTTPException(
            status_code=403,
            detail="The sending organization cannot confirm recipient receipt.",
        )
    if transfer.recipient_organization_id != recipient_org.id:
        raise HTTPException(
            status_code=403,
            detail="Only the designated recipient organization can confirm receipt.",
        )
    if transfer.status not in {STATUS_DISPATCHED, STATUS_IN_TRANSIT, STATUS_RECEIVED}:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot confirm receipt for transfer in status '{transfer.status}'.",
        )

    allocation = _lock_for_update(
        db.query(Allocation).filter(Allocation.id == transfer.allocation_id),
        db,
    ).first()
    if allocation is None:
        raise HTTPException(status_code=409, detail="Transfer is missing allocation linkage.")

    already_accounted = (
        transfer.received_quantity + transfer.damaged_quantity + transfer.missing_quantity
    )
    expected_remaining = transfer.dispatched_quantity - already_accounted
    if expected_remaining <= 0:
        raise HTTPException(status_code=409, detail="Receipt has already been fully confirmed for this transfer.")

    this_accounted = received_quantity + damaged_quantity + missing_quantity
    if this_accounted > expected_remaining:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Total accounted quantity ({this_accounted}) exceeds remaining dispatched "
                f"quantity awaiting receipt ({expected_remaining})."
            ),
        )

    sender_batch = _lock_for_update(
        db.query(MedicineBatch).filter(MedicineBatch.id == transfer.batch_id),
        db,
    ).first()
    if sender_batch is None:
        raise HTTPException(status_code=404, detail="Source batch not found.")

    # Deduct accounted units atomically from sender batch & reservation
    if sender_batch.quantity < this_accounted or sender_batch.reserved_quantity < this_accounted:
        raise HTTPException(
            status_code=409,
            detail="Sender batch stock or reservation invariant check failed.",
        )

    sender_updated = (
        db.query(MedicineBatch)
        .filter(
            MedicineBatch.id == sender_batch.id,
            MedicineBatch.quantity >= this_accounted,
            MedicineBatch.reserved_quantity >= this_accounted,
        )
        .update(
            {
                MedicineBatch.quantity: MedicineBatch.quantity - this_accounted,
                MedicineBatch.reserved_quantity: MedicineBatch.reserved_quantity - this_accounted,
            },
            synchronize_session=False,
        )
    )
    if sender_updated != 1:
        db.rollback()
        raise HTTPException(status_code=409, detail="Sender stock changed concurrently during receipt confirmation.")

    if received_quantity > 0:
        db.add(
            StockMovement(
                batch_id=sender_batch.id,
                organization_id=sender_batch.organization_id,
                movement_type="DISPATCH_OUT",
                quantity_delta=-received_quantity,
                reserved_delta=-received_quantity,
                reference_type="transfer",
                reference_id=transfer.id,
                actor_type="ORGANIZATION",
                actor_id=recipient_org.id,
                notes=f"Confirmed received by {recipient_org.name} (Transfer #{transfer.id})",
            )
        )
    write_off = damaged_quantity + missing_quantity
    if write_off > 0:
        db.add(
            StockMovement(
                batch_id=sender_batch.id,
                organization_id=sender_batch.organization_id,
                movement_type="DAMAGED_WRITE_OFF",
                quantity_delta=-write_off,
                reserved_delta=-write_off,
                reference_type="transfer",
                reference_id=transfer.id,
                actor_type="ORGANIZATION",
                actor_id=recipient_org.id,
                notes=(
                    f"Discrepancy: damaged={damaged_quantity}, missing={missing_quantity}"
                    + (f" — {discrepancy_notes}" if discrepancy_notes else "")
                )[:300],
            )
        )

    # Credit recipient inventory ONLY with physically received intact units
    if received_quantity > 0:
        recipient_batch_number = f"RCV-T{transfer.id}-{sender_batch.batch_number}"[:100]
        recipient_batch = (
            db.query(MedicineBatch)
            .filter(
                MedicineBatch.organization_id == recipient_org.id,
                MedicineBatch.batch_number == recipient_batch_number,
            )
            .first()
        )
        if recipient_batch is None:
            recipient_batch = MedicineBatch(
                medicine_name=sender_batch.medicine_name,
                manufacturer=sender_batch.manufacturer,
                batch_number=recipient_batch_number,
                composition=sender_batch.composition,
                strength=sender_batch.strength,
                dosage_form=sender_batch.dosage_form,
                packaging=sender_batch.packaging,
                unit_of_measurement=sender_batch.unit_of_measurement or "units",
                location=recipient_org.location,
                manufacturing_date=sender_batch.manufacturing_date,
                expiry_date=sender_batch.expiry_date,
                quantity=received_quantity,
                storage_requirements=sender_batch.storage_requirements,
                organization_id=recipient_org.id,
                batch_status="unlisted",
                reserved_quantity=0,
            )
            db.add(recipient_batch)
            db.flush()
        else:
            recipient_batch.quantity += received_quantity

        db.add(
            StockMovement(
                batch_id=recipient_batch.id,
                organization_id=recipient_org.id,
                movement_type="RECEIPT_IN",
                quantity_delta=received_quantity,
                reserved_delta=0,
                reference_type="transfer",
                reference_id=transfer.id,
                actor_type="ORGANIZATION",
                actor_id=recipient_org.id,
                notes=f"Received via Transfer #{transfer.id}",
            )
        )
        recipient_org.last_inventory_update = _now()

    now = _now()
    receipt = TransferReceipt(
        transfer_id=transfer.id,
        confirmed_by_org_id=recipient_org.id,
        expected_quantity=expected_remaining,
        received_quantity=received_quantity,
        damaged_quantity=damaged_quantity,
        missing_quantity=missing_quantity,
        discrepancy_notes=discrepancy_notes,
    )
    db.add(receipt)
    db.flush()

    transfer.received_quantity += received_quantity
    transfer.damaged_quantity += damaged_quantity
    transfer.missing_quantity += missing_quantity
    if discrepancy_notes:
        existing_notes = f"{transfer.discrepancy_notes}\n" if transfer.discrepancy_notes else ""
        transfer.discrepancy_notes = f"{existing_notes}{discrepancy_notes}".strip()
    transfer.received_at = now
    transfer.updated_at = now

    total_now_accounted = (
        transfer.received_quantity + transfer.damaged_quantity + transfer.missing_quantity
    )
    has_discrepancy = (transfer.damaged_quantity + transfer.missing_quantity) > 0

    if total_now_accounted < transfer.dispatched_quantity:
        new_status = STATUS_RECEIVED
    elif has_discrepancy:
        new_status = STATUS_DISPUTED
    else:
        new_status = STATUS_COMPLETED
        transfer.completed_at = now

    transfer.status = new_status
    allocation.received_quantity = transfer.received_quantity
    allocation.damaged_quantity = transfer.damaged_quantity
    allocation.missing_quantity = transfer.missing_quantity
    allocation.status = new_status
    if total_now_accounted >= allocation.allocated_quantity:
        allocation.stock_deducted = True
    allocation.updated_at = now

    # Also release any leftover un-dispatched reservation if short-shipped & fully closed
    if total_now_accounted >= transfer.dispatched_quantity and transfer.dispatched_quantity < allocation.allocated_quantity:
        leftover_reserved = allocation.allocated_quantity - transfer.dispatched_quantity
        if sender_batch.reserved_quantity >= leftover_reserved:
            db.query(MedicineBatch).filter(
                MedicineBatch.id == sender_batch.id,
                MedicineBatch.reserved_quantity >= leftover_reserved,
            ).update(
                {MedicineBatch.reserved_quantity: MedicineBatch.reserved_quantity - leftover_reserved},
                synchronize_session=False,
            )
            db.add(
                StockMovement(
                    batch_id=sender_batch.id,
                    organization_id=sender_batch.organization_id,
                    movement_type="RELEASE",
                    quantity_delta=0,
                    reserved_delta=-leftover_reserved,
                    reference_type="transfer",
                    reference_id=transfer.id,
                    actor_type="ORGANIZATION",
                    actor_id=recipient_org.id,
                    notes=f"Released undispatched remainder ({leftover_reserved} units) on Transfer #{transfer.id}",
                )
            )
        allocation.stock_deducted = True

    request = db.query(RedistributionRequest).filter(
        RedistributionRequest.id == transfer.request_id
    ).first()
    sync_request_status(db, request)
    quantities = compute_request_quantities(db, request)

    _post_system_message(
        db,
        request_id=transfer.request_id,
        allocation_id=allocation.id,
        transfer_id=transfer.id,
        sender_org_id=recipient_org.id,
        message_type="TRANSFER_EVENT",
        body=(
            f"{recipient_org.name} confirmed receipt on Transfer #{transfer.id}: "
            f"received={received_quantity}, damaged={damaged_quantity}, missing={missing_quantity}. "
            f"Status: {new_status}."
            + (f" Notes: {discrepancy_notes}" if discrepancy_notes else "")
        ),
    )
    notify_organization(
        db,
        organization_id=transfer.sender_organization_id,
        event_type="RECEIPT_CONFIRMED" if not has_discrepancy else "RECEIPT_DISCREPANCY",
        title=f"Receipt confirmed for Transfer #{transfer.id}",
        body=(
            f"{recipient_org.name} received {received_quantity} units "
            f"(damaged: {damaged_quantity}, missing: {missing_quantity})."
        ),
        entity_type="transfer",
        entity_id=transfer.id,
    )
    record_audit_event(
        db,
        action="TRANSFER_RECEIPT_CONFIRMED",
        entity_type="transfer",
        entity_id=transfer.id,
        organization_id=recipient_org.id,
        actor_type="ORGANIZATION",
        actor_id=recipient_org.id,
        actor_role=recipient_org.role,
        summary=(
            f"Confirmed receipt on Transfer #{transfer.id}: "
            f"received={received_quantity}, damaged={damaged_quantity}, missing={missing_quantity}"
        ),
    )
    db.commit()
    db.refresh(transfer)
    db.refresh(receipt)
    return transfer, receipt, quantities
