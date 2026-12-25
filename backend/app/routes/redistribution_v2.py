from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.constants import (
    ROLE_PHARMACY,
    STATUS_CANCELLED,
    STATUS_COMPLETED,
    STATUS_EXPIRED,
    STATUS_OPEN,
    STATUS_REJECTED,
)
from app.database import get_db
from app.models.medicine import MedicineBatch
from app.models.organization import Organization
from app.models.redistribution import RedistributionRequest, Transfer
from app.models.redistribution_v2 import (
    Allocation,
    StockMovement,
    SurplusOffer,
    TransferReceipt,
)
from app.schemas.redistribution import (
    AllocationCounterPayload,
    RedistributionRequestCreate,
    RequestOfferSubmit,
    SurplusOfferPublish,
    TransferDispatchPayload,
    TransferReceiptPayload,
)
from app.security import get_current_organization
from app.services.audit_service import record_audit_event
from app.services.redistribution_service import (
    accept_allocation_offer,
    accept_counter_offer_by_sender,
    cancel_allocation,
    compute_request_quantities,
    confirm_transfer_receipt,
    counter_allocation_offer,
    record_transfer_dispatch,
    reject_allocation_offer,
    submit_offer_for_request,
)

router = APIRouter(prefix="/api/redistribution/v2", tags=["Redistribution v2"])


def _require_pharmacy(organization: Organization) -> None:
    if (organization.role or ROLE_PHARMACY) != ROLE_PHARMACY:
        raise HTTPException(
            status_code=403,
            detail="Pharmacy redistribution workflows are restricted to Pharmacy accounts.",
        )


def _serialize_request(db: Session, req: RedistributionRequest, org_map: dict[int, Organization]) -> dict:
    quantities = compute_request_quantities(db, req)
    requester = org_map.get(req.requesting_organization_id)
    return {
        "id": req.id,
        "medicine_name": req.medicine_name,
        "composition": req.composition,
        "strength": req.strength,
        "dosage_form": req.dosage_form,
        "packaging": req.packaging,
        "standardized_code": req.standardized_code,
        "unit_of_measurement": req.unit_of_measurement or "units",
        "location": req.location or (requester.location if requester else None),
        "city": req.city or (requester.city if requester else None),
        "required_by_date": req.required_by_date,
        "urgency": req.urgency or "NORMAL",
        "notes": req.notes,
        "requesting_organization_id": req.requesting_organization_id,
        "requesting_organization_name": requester.name if requester else f"Org #{req.requesting_organization_id}",
        "status": req.status,
        "created_at": req.created_at,
        "updated_at": req.updated_at,
        **quantities,
    }


def _serialize_allocation(
    alloc: Allocation,
    org_map: dict[int, Organization],
    batch_map: dict[int, MedicineBatch],
    transfer_by_alloc: dict[int, Transfer],
) -> dict:
    sender = org_map.get(alloc.offering_organization_id)
    requester = org_map.get(alloc.requesting_organization_id)
    batch = batch_map.get(alloc.batch_id)
    transfer = transfer_by_alloc.get(alloc.id)
    return {
        "id": alloc.id,
        "request_id": alloc.request_id,
        "offer_id": alloc.offer_id,
        "batch_id": alloc.batch_id,
        "batch_number": batch.batch_number if batch else None,
        "medicine_name": batch.medicine_name if batch else None,
        "expiry_date": batch.expiry_date if batch else None,
        "offering_organization_id": alloc.offering_organization_id,
        "offering_organization_name": sender.name if sender else f"Org #{alloc.offering_organization_id}",
        "requesting_organization_id": alloc.requesting_organization_id,
        "requesting_organization_name": requester.name if requester else f"Org #{alloc.requesting_organization_id}",
        "allocated_quantity": alloc.allocated_quantity,
        "dispatched_quantity": alloc.dispatched_quantity,
        "received_quantity": alloc.received_quantity,
        "damaged_quantity": alloc.damaged_quantity,
        "missing_quantity": alloc.missing_quantity,
        "status": alloc.status,
        "counter_quantity": alloc.counter_quantity,
        "counter_notes": alloc.counter_notes,
        "offer_notes": alloc.offer_notes,
        "stock_reserved": alloc.stock_reserved,
        "stock_deducted": alloc.stock_deducted,
        "transfer_id": transfer.id if transfer else None,
        "transfer_status": transfer.status if transfer else None,
        "created_at": alloc.created_at,
        "updated_at": alloc.updated_at,
    }


def _org_map(db: Session, ids: set[int]) -> dict[int, Organization]:
    if not ids:
        return {}
    return {o.id: o for o in db.query(Organization).filter(Organization.id.in_(ids)).all()}


def _batch_map(db: Session, ids: set[int]) -> dict[int, MedicineBatch]:
    if not ids:
        return {}
    return {b.id: b for b in db.query(MedicineBatch).filter(MedicineBatch.id.in_(ids)).all()}


@router.post("/requests", status_code=201)
def create_medicine_requirement(
    payload: RedistributionRequestCreate,
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    _require_pharmacy(organization)
    if not organization.is_verified or not organization.is_active:
        raise HTTPException(
            status_code=403,
            detail="Only verified organizations can publish redistribution requirements.",
        )
    if not payload.medicine_name:
        raise HTTPException(status_code=400, detail="Provide medicine_name for a multi-offer requirement.")

    req = RedistributionRequest(
        medicine_name=payload.medicine_name.strip(),
        composition=payload.composition.strip() if payload.composition else None,
        strength=payload.strength.strip() if payload.strength else None,
        dosage_form=payload.dosage_form.strip() if payload.dosage_form else None,
        packaging=payload.packaging.strip() if payload.packaging else None,
        standardized_code=payload.standardized_code.strip() if payload.standardized_code else None,
        unit_of_measurement=(payload.unit_of_measurement or "units").strip(),
        location=(payload.location or organization.location).strip(),
        city=(payload.city or organization.city),
        required_by_date=payload.required_by_date,
        urgency=payload.urgency,
        notes=payload.notes,
        requesting_organization_id=organization.id,
        requested_quantity=payload.requested_quantity,
        allocated_quantity=0,
        status=STATUS_OPEN,
        stock_reserved=False,
    )
    db.add(req)
    db.flush()
    record_audit_event(
        db,
        action="MEDICINE_REQUEST_CREATED",
        entity_type="redistribution_request",
        entity_id=req.id,
        organization_id=organization.id,
        actor_type="ORGANIZATION",
        actor_id=organization.id,
        actor_role=organization.role,
        summary=f"Created requirement for {req.requested_quantity} units of {req.medicine_name}",
    )
    db.commit()
    db.refresh(req)
    return _serialize_request(db, req, {organization.id: organization})


@router.get("/requests/open")
def list_open_requirements(
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    """Return open and partially allocated requests from OTHER verified organizations with live remaining_quantity."""
    _require_pharmacy(organization)
    if not organization.is_verified or not organization.is_active:
        return {"total": 0, "requests": []}

    rows = (
        db.query(RedistributionRequest, Organization)
        .join(Organization, RedistributionRequest.requesting_organization_id == Organization.id)
        .filter(
            RedistributionRequest.requesting_organization_id != organization.id,
            RedistributionRequest.status.notin_(
                [STATUS_CANCELLED, STATUS_REJECTED, STATUS_EXPIRED, STATUS_COMPLETED, "cancelled", "rejected", "completed"]
            ),
            Organization.is_verified.is_(True),
            Organization.is_active.is_(True),
        )
        .order_by(RedistributionRequest.created_at.desc())
        .all()
    )
    org_map = {o.id: o for _, o in rows}
    results = []
    for req, _ in rows:
        serialized = _serialize_request(db, req, org_map)
        if serialized["remaining_quantity"] > 0:
            results.append(serialized)

    return {"total": len(results), "requests": results}


@router.get("/requests/mine")
def list_my_requirements(
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    rows = (
        db.query(RedistributionRequest)
        .filter(RedistributionRequest.requesting_organization_id == organization.id)
        .order_by(RedistributionRequest.created_at.desc())
        .all()
    )
    org_map = {organization.id: organization}
    return {
        "total": len(rows),
        "requests": [_serialize_request(db, r, org_map) for r in rows],
    }


@router.get("/requests/{request_id}")
def get_requirement_detail(
    request_id: int,
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    req = db.query(RedistributionRequest).filter(RedistributionRequest.id == request_id).first()
    if req is None:
        raise HTTPException(status_code=404, detail="Request not found.")

    allocations = db.query(Allocation).filter(Allocation.request_id == request_id).order_by(Allocation.id).all()
    involved_ids = {req.requesting_organization_id}
    for a in allocations:
        involved_ids.add(a.offering_organization_id)
        involved_ids.add(a.requesting_organization_id)

    is_involved = organization.id in involved_ids
    if not is_involved and not organization.is_verified:
        raise HTTPException(status_code=403, detail="Not authorized to view this request.")

    orgs = _org_map(db, involved_ids)
    batches = _batch_map(db, {a.batch_id for a in allocations})
    transfers = db.query(Transfer).filter(Transfer.request_id == request_id).all()
    transfer_by_alloc = {t.allocation_id: t for t in transfers if t.allocation_id}

    visible_allocs = (
        allocations
        if organization.id == req.requesting_organization_id
        else [a for a in allocations if a.offering_organization_id == organization.id]
    )

    return {
        "request": _serialize_request(db, req, orgs),
        "allocations": [
            _serialize_allocation(a, orgs, batches, transfer_by_alloc) for a in visible_allocs
        ],
    }


@router.post("/requests/{request_id}/offers", status_code=201)
def submit_offer(
    request_id: int,
    payload: RequestOfferSubmit,
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    _require_pharmacy(organization)
    allocation = submit_offer_for_request(
        db,
        offering_org=organization,
        request_id=request_id,
        batch_id=payload.batch_id,
        offered_quantity=payload.offered_quantity,
        notes=payload.notes,
    )
    req = db.query(RedistributionRequest).filter(RedistributionRequest.id == request_id).first()
    quantities = compute_request_quantities(db, req)
    return {
        "message": (
            f"Offer of {allocation.allocated_quantity} units submitted. "
            "Stock will be reserved only if the requesting organization accepts."
        ),
        "allocation_id": allocation.id,
        "status": allocation.status,
        "allocated_quantity": allocation.allocated_quantity,
        **quantities,
    }


@router.post("/offers/publish", status_code=201)
def publish_general_surplus_offer(
    payload: SurplusOfferPublish,
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    _require_pharmacy(organization)
    if not organization.is_verified or not organization.is_active:
        raise HTTPException(
            status_code=403,
            detail="Only verified organizations can publish surplus offers.",
        )

    batch = db.query(MedicineBatch).filter(
        MedicineBatch.id == payload.batch_id,
        MedicineBatch.organization_id == organization.id,
    ).first()
    if batch is None:
        raise HTTPException(status_code=404, detail="Batch not found in your inventory.")
    if batch.expiry_date < date.today():
        raise HTTPException(status_code=400, detail="Expired medicine batches cannot be offered.")

    unreserved = batch.quantity - (batch.reserved_quantity or 0)
    if payload.offered_quantity > unreserved:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot offer {payload.offered_quantity} units; only {unreserved} unreserved units in batch.",
        )

    offer = SurplusOffer(
        batch_id=batch.id,
        offering_organization_id=organization.id,
        target_request_id=None,
        offered_quantity=payload.offered_quantity,
        reserved_quantity=0,
        status="OPEN",
        notes=payload.notes,
    )
    db.add(offer)
    db.flush()
    record_audit_event(
        db,
        action="SURPLUS_OFFER_PUBLISHED",
        entity_type="surplus_offer",
        entity_id=offer.id,
        organization_id=organization.id,
        actor_type="ORGANIZATION",
        actor_id=organization.id,
        actor_role=organization.role,
        summary=f"Published surplus offer of {offer.offered_quantity} units of {batch.medicine_name}",
    )
    db.commit()
    db.refresh(offer)
    return {
        "id": offer.id,
        "batch_id": offer.batch_id,
        "offered_quantity": offer.offered_quantity,
        "status": offer.status,
    }


@router.get("/offers/available")
def list_available_surplus_offers(
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    rows = (
        db.query(SurplusOffer, MedicineBatch, Organization)
        .join(MedicineBatch, SurplusOffer.batch_id == MedicineBatch.id)
        .join(Organization, SurplusOffer.offering_organization_id == Organization.id)
        .filter(
            SurplusOffer.target_request_id.is_(None),
            SurplusOffer.status == "OPEN",
            SurplusOffer.offering_organization_id != organization.id,
            MedicineBatch.expiry_date >= date.today(),
            Organization.is_verified.is_(True),
            Organization.is_active.is_(True),
        )
        .order_by(MedicineBatch.expiry_date.asc())
        .all()
    )
    return {
        "total": len(rows),
        "offers": [
            {
                "id": offer.id,
                "batch_id": batch.id,
                "medicine_name": batch.medicine_name,
                "composition": batch.composition,
                "strength": batch.strength,
                "dosage_form": batch.dosage_form,
                "packaging": batch.packaging,
                "batch_number": batch.batch_number,
                "expiry_date": batch.expiry_date,
                "offered_quantity": offer.offered_quantity,
                "available_quantity": max(
                    0,
                    min(
                        offer.offered_quantity - offer.reserved_quantity,
                        batch.quantity - (batch.reserved_quantity or 0),
                    ),
                ),
                "offering_organization_id": org.id,
                "offering_organization_name": org.name,
                "city": org.city,
                "state": org.state,
                "notes": offer.notes,
                "created_at": offer.created_at,
            }
            for offer, batch, org in rows
        ],
    }


@router.get("/allocations")
def list_my_allocations(
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    allocs = (
        db.query(Allocation)
        .filter(
            or_(
                Allocation.offering_organization_id == organization.id,
                Allocation.requesting_organization_id == organization.id,
            )
        )
        .order_by(Allocation.id.desc())
        .all()
    )
    org_ids = {a.offering_organization_id for a in allocs} | {a.requesting_organization_id for a in allocs}
    orgs = _org_map(db, org_ids)
    batches = _batch_map(db, {a.batch_id for a in allocs})
    transfers = (
        db.query(Transfer)
        .filter(Transfer.allocation_id.in_([a.id for a in allocs]))
        .all()
        if allocs
        else []
    )
    transfer_by_alloc = {t.allocation_id: t for t in transfers if t.allocation_id}
    return {
        "total": len(allocs),
        "allocations": [
            _serialize_allocation(a, orgs, batches, transfer_by_alloc) for a in allocs
        ],
    }


@router.post("/allocations/{allocation_id}/accept")
def accept_offer(
    allocation_id: int,
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    allocation, transfer, quantities = accept_allocation_offer(
        db, requesting_org=organization, allocation_id=allocation_id
    )
    return {
        "message": (
            f"Accepted {allocation.allocated_quantity} units. Stock reserved; "
            f"outstanding quantity is now {quantities['remaining_quantity']} units."
        ),
        "allocation_id": allocation.id,
        "allocation_status": allocation.status,
        "transfer_id": transfer.id,
        "transfer_status": transfer.status,
        **quantities,
    }


@router.post("/allocations/{allocation_id}/reject")
def reject_offer(
    allocation_id: int,
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    allocation = reject_allocation_offer(
        db, requesting_org=organization, allocation_id=allocation_id
    )
    return {"allocation_id": allocation.id, "status": allocation.status}


@router.post("/allocations/{allocation_id}/counter")
def counter_offer(
    allocation_id: int,
    payload: AllocationCounterPayload,
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    allocation = counter_allocation_offer(
        db,
        requesting_org=organization,
        allocation_id=allocation_id,
        counter_quantity=payload.counter_quantity,
        notes=payload.notes,
    )
    return {
        "allocation_id": allocation.id,
        "status": allocation.status,
        "counter_quantity": allocation.counter_quantity,
    }


@router.post("/allocations/{allocation_id}/accept-counter")
def accept_counter(
    allocation_id: int,
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    allocation = accept_counter_offer_by_sender(
        db, offering_org=organization, allocation_id=allocation_id
    )
    return {
        "allocation_id": allocation.id,
        "status": allocation.status,
        "allocated_quantity": allocation.allocated_quantity,
    }


@router.post("/allocations/{allocation_id}/cancel")
def cancel_offer_allocation(
    allocation_id: int,
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    allocation, quantities = cancel_allocation(
        db, actor_org=organization, allocation_id=allocation_id
    )
    return {
        "allocation_id": allocation.id,
        "status": allocation.status,
        **quantities,
    }


@router.get("/transfers")
def list_transfers_v2(
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    transfers = (
        db.query(Transfer)
        .filter(
            or_(
                Transfer.sender_organization_id == organization.id,
                Transfer.recipient_organization_id == organization.id,
            )
        )
        .order_by(Transfer.id.desc())
        .all()
    )
    org_ids = {t.sender_organization_id for t in transfers if t.sender_organization_id} | {
        t.recipient_organization_id for t in transfers if t.recipient_organization_id
    }
    orgs = _org_map(db, org_ids)
    batches = _batch_map(db, {t.batch_id for t in transfers if t.batch_id})
    receipts_by_transfer: dict[int, list] = {}
    if transfers:
        for r in (
            db.query(TransferReceipt)
            .filter(TransferReceipt.transfer_id.in_([t.id for t in transfers]))
            .order_by(TransferReceipt.id.asc())
            .all()
        ):
            receipts_by_transfer.setdefault(r.transfer_id, []).append(
                {
                    "id": r.id,
                    "expected_quantity": r.expected_quantity,
                    "received_quantity": r.received_quantity,
                    "damaged_quantity": r.damaged_quantity,
                    "missing_quantity": r.missing_quantity,
                    "discrepancy_notes": r.discrepancy_notes,
                    "created_at": r.created_at,
                }
            )

    alloc_map = {
        a.id: a
        for a in db.query(Allocation).filter(
            Allocation.id.in_([t.allocation_id for t in transfers if t.allocation_id])
        ).all()
    } if transfers else {}

    return {
        "total": len(transfers),
        "transfers": [
            {
                "id": t.id,
                "request_id": t.request_id,
                "allocation_id": t.allocation_id,
                "allocated_quantity": alloc_map[t.allocation_id].allocated_quantity
                if t.allocation_id in alloc_map
                else 0,
                "batch_id": t.batch_id,
                "medicine_name": batches[t.batch_id].medicine_name if t.batch_id in batches else None,
                "batch_number": batches[t.batch_id].batch_number if t.batch_id in batches else None,
                "sender_organization_id": t.sender_organization_id,
                "sender_name": orgs[t.sender_organization_id].name
                if t.sender_organization_id in orgs
                else None,
                "recipient_organization_id": t.recipient_organization_id,
                "recipient_name": orgs[t.recipient_organization_id].name
                if t.recipient_organization_id in orgs
                else None,
                "dispatched_quantity": t.dispatched_quantity,
                "received_quantity": t.received_quantity,
                "damaged_quantity": t.damaged_quantity,
                "missing_quantity": t.missing_quantity,
                "discrepancy_notes": t.discrepancy_notes,
                "carrier_info": t.carrier_info,
                "tracking_reference": t.tracking_reference,
                "status": t.status,
                "dispatched_at": t.dispatched_at,
                "received_at": t.received_at,
                "completed_at": t.completed_at,
                "receipts": receipts_by_transfer.get(t.id, []),
                "created_at": t.created_at,
            }
            for t in transfers
        ],
    }


@router.post("/transfers/{transfer_id}/dispatch")
def dispatch_transfer(
    transfer_id: int,
    payload: TransferDispatchPayload,
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    transfer = record_transfer_dispatch(
        db,
        sender_org=organization,
        transfer_id=transfer_id,
        dispatched_quantity=payload.dispatched_quantity,
        carrier_info=payload.carrier_info,
        tracking_reference=payload.tracking_reference,
        notes=payload.notes,
    )
    return {
        "message": f"Transfer #{transfer.id} marked as dispatched ({transfer.dispatched_quantity} units).",
        "transfer_id": transfer.id,
        "status": transfer.status,
        "dispatched_quantity": transfer.dispatched_quantity,
    }


@router.post("/transfers/{transfer_id}/confirm-receipt")
def confirm_receipt(
    transfer_id: int,
    payload: TransferReceiptPayload,
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    transfer, receipt, quantities = confirm_transfer_receipt(
        db,
        recipient_org=organization,
        transfer_id=transfer_id,
        received_quantity=payload.received_quantity,
        damaged_quantity=payload.damaged_quantity,
        missing_quantity=payload.missing_quantity,
        discrepancy_notes=payload.discrepancy_notes,
    )
    return {
        "message": f"Receipt confirmed for Transfer #{transfer.id}. Status: {transfer.status}.",
        "transfer_id": transfer.id,
        "receipt_id": receipt.id,
        "transfer_status": transfer.status,
        "received_quantity": transfer.received_quantity,
        "damaged_quantity": transfer.damaged_quantity,
        "missing_quantity": transfer.missing_quantity,
        "request_remaining_quantity": quantities["remaining_quantity"],
    }


@router.get("/stock-movements")
def list_my_stock_movements(
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    rows = (
        db.query(StockMovement)
        .filter(StockMovement.organization_id == organization.id)
        .order_by(StockMovement.id.desc())
        .limit(200)
        .all()
    )
    return {
        "total": len(rows),
        "movements": [
            {
                "id": m.id,
                "batch_id": m.batch_id,
                "movement_type": m.movement_type,
                "quantity_delta": m.quantity_delta,
                "reserved_delta": m.reserved_delta,
                "reference_type": m.reference_type,
                "reference_id": m.reference_id,
                "notes": m.notes,
                "created_at": m.created_at,
            }
            for m in rows
        ],
    }
