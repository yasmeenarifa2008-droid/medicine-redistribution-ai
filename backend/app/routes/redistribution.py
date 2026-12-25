from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.medicine import MedicineBatch
from app.models.organization import Organization
from app.models.redistribution import RedistributionRequest, Transfer
from app.security import get_current_organization, require_admin_access
from app.schemas.redistribution import (
    RedistributionOfferCreate,
    RedistributionRequestMatch,
    RedistributionRequestCreate,
)

router = APIRouter(
    prefix="/api/redistribution",
    tags=["Redistribution"]
)
admin_router = APIRouter(
    prefix="/api/admin/redistribution",
    tags=["Admin redistribution review"]
)


def normalize_medicine_name(name: str) -> str:
    return " ".join(name.casefold().split())


def available_offer_quantity(batch: MedicineBatch) -> int:
    offered = batch.offered_quantity or 0
    reserved = batch.reserved_quantity or 0
    return max(0, min(batch.quantity - reserved, offered - reserved))


@router.get("/available-batches")
def get_available_batches(
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization)
):
    batches = db.query(MedicineBatch).join(
        Organization,
        MedicineBatch.organization_id == Organization.id
    ).filter(
        MedicineBatch.organization_id != organization.id,
        MedicineBatch.batch_status == "available",
        MedicineBatch.offered_quantity > 0,
        MedicineBatch.offered_quantity <= MedicineBatch.quantity,
        MedicineBatch.offered_quantity > MedicineBatch.reserved_quantity,
        MedicineBatch.quantity > MedicineBatch.reserved_quantity,
        MedicineBatch.expiry_date >= date.today(),
        MedicineBatch.quantity > 0,
        Organization.is_verified.is_(True),
        Organization.is_active.is_(True)
    ).order_by(MedicineBatch.expiry_date).all()

    return {
        "total": len(batches),
        "batches": [
            {
                "id": batch.id,
                "medicine_name": batch.medicine_name,
                "batch_number": batch.batch_number,
                "quantity": available_offer_quantity(batch),
                "expiry_date": batch.expiry_date,
                "owner_organization_id": batch.organization_id
            }
            for batch in batches
        ]
    }


@router.post("/offers/{batch_id}", status_code=202)
def submit_batch_offer(
    batch_id: int,
    offer: RedistributionOfferCreate,
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization)
):
    batch = db.query(MedicineBatch).filter(
        MedicineBatch.id == batch_id,
        MedicineBatch.organization_id == organization.id
    ).first()
    if batch is None:
        raise HTTPException(
            status_code=404,
            detail="Medicine batch not found in your inventory"
        )
    if (
        batch.quantity <= 0
        or batch.expiry_date < date.today()
        or offer.offered_quantity > batch.quantity
        or offer.offered_quantity < (batch.reserved_quantity or 0)
    ):
        raise HTTPException(
            status_code=400,
            detail=(
                "Offer quantity must be available in the unexpired batch"
            )
        )
    if (
        batch.batch_status == "available"
        and (batch.offered_quantity or 0) > 0
        and organization.is_verified
    ):
        raise HTTPException(
            status_code=409,
            detail="This batch already has surplus available to partners"
        )
    if batch.batch_status not in {"unlisted", "offer_rejected", "available"}:
        raise HTTPException(
            status_code=409,
            detail="This batch already has a redistribution review in progress"
        )

    updated = db.query(MedicineBatch).filter(
        MedicineBatch.id == batch.id,
        MedicineBatch.organization_id == organization.id,
        MedicineBatch.batch_status == batch.batch_status,
        MedicineBatch.quantity >= offer.offered_quantity,
        MedicineBatch.expiry_date >= date.today()
    ).update(
        {
            MedicineBatch.batch_status: "pending_review",
            MedicineBatch.offered_quantity: offer.offered_quantity
        },
        synchronize_session=False
    )
    if updated != 1:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Batch status changed before the offer could be submitted"
        )

    db.commit()
    return {
        "message": (
            "Surplus offer submitted. Only the offered quantity will be "
            "available to verified partners after organization verification "
            "and administrator review."
        ),
        "batch_id": batch.id,
        "offered_quantity": offer.offered_quantity,
        "status": "pending_review"
    }


@admin_router.get("/offers/pending")
def get_pending_offers(
    db: Session = Depends(get_db),
    _: None = Depends(require_admin_access)
):
    batches = db.query(MedicineBatch, Organization).join(
        Organization,
        MedicineBatch.organization_id == Organization.id
    ).filter(
        MedicineBatch.batch_status == "pending_review"
    ).order_by(MedicineBatch.id).all()

    return {
        "total": len(batches),
        "offers": [
            {
                "batch_id": batch.id,
                "medicine_name": batch.medicine_name,
                "batch_number": batch.batch_number,
                "quantity": batch.quantity,
                "offered_quantity": batch.offered_quantity,
                "expiry_date": batch.expiry_date,
                "organization_id": organization.id,
                "organization_name": organization.name,
                "organization_is_verified": organization.is_verified,
                "organization_is_active": organization.is_active
            }
            for batch, organization in batches
        ]
    }


@admin_router.post("/offers/{batch_id}/approve")
def approve_batch_offer(
    batch_id: int,
    db: Session = Depends(get_db),
    _: None = Depends(require_admin_access)
):
    batch = db.query(MedicineBatch).filter(
        MedicineBatch.id == batch_id
    ).first()
    if batch is None:
        raise HTTPException(
            status_code=404,
            detail="Medicine batch not found"
        )
    if batch.batch_status != "pending_review":
        raise HTTPException(
            status_code=409,
            detail="Only stock offers pending review can be approved"
        )

    owner = db.query(Organization).filter(
        Organization.id == batch.organization_id
    ).first()
    if owner is None or not owner.is_verified or not owner.is_active:
        raise HTTPException(
            status_code=400,
            detail="The offering organization must be active and verified"
        )
    if (
        batch.quantity <= 0
        or batch.offered_quantity is None
        or batch.offered_quantity <= 0
        or batch.offered_quantity > batch.quantity
        or batch.expiry_date < date.today()
    ):
        raise HTTPException(
            status_code=400,
            detail="Only valid, unexpired surplus offers can be approved"
        )

    updated = db.query(MedicineBatch).filter(
        MedicineBatch.id == batch.id,
        MedicineBatch.batch_status == "pending_review",
        MedicineBatch.quantity > 0,
        MedicineBatch.offered_quantity == batch.offered_quantity,
        MedicineBatch.offered_quantity <= MedicineBatch.quantity,
        MedicineBatch.expiry_date >= date.today()
    ).update(
        {MedicineBatch.batch_status: "available"},
        synchronize_session=False
    )
    if updated != 1:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Batch eligibility changed before the offer could be approved"
        )

    db.commit()
    return {
        "batch_id": batch.id,
        "status": "available"
    }


@admin_router.post("/offers/{batch_id}/reject")
def reject_batch_offer(
    batch_id: int,
    db: Session = Depends(get_db),
    _: None = Depends(require_admin_access)
):
    updated = db.query(MedicineBatch).filter(
        MedicineBatch.id == batch_id,
        MedicineBatch.batch_status == "pending_review"
    ).update(
        {
            MedicineBatch.batch_status: "offer_rejected",
            MedicineBatch.offered_quantity: None
        },
        synchronize_session=False
    )
    if updated != 1:
        db.rollback()
        exists = db.query(MedicineBatch.id).filter(
            MedicineBatch.id == batch_id
        ).first()
        if exists is None:
            raise HTTPException(
                status_code=404,
                detail="Medicine batch not found"
            )
        raise HTTPException(
            status_code=409,
            detail="Only stock offers pending review can be rejected"
        )

    db.commit()
    return {
        "batch_id": batch_id,
        "status": "offer_rejected"
    }


@router.post("/requests", status_code=201)
def create_request(
    request: RedistributionRequestCreate,
    db: Session = Depends(get_db),
    recipient: Organization = Depends(get_current_organization)
):
    if (
        request.requesting_organization_id is not None
        and request.requesting_organization_id != recipient.id
    ):
        raise HTTPException(
            status_code=403,
            detail="A request can only be made for the signed-in organization"
        )

    batch = None
    reserve_stock = False
    if request.batch_id is not None:
        batch = db.query(MedicineBatch).filter(
            MedicineBatch.id == request.batch_id
        ).first()
        if batch is None:
            raise HTTPException(
                status_code=404,
                detail="Medicine batch not found"
            )

        if batch.organization_id is None:
            raise HTTPException(
                status_code=400,
                detail="Batch ownership must be known before redistribution"
            )
        if batch.organization_id == recipient.id:
            raise HTTPException(
                status_code=400,
                detail="An organization cannot request its own batch"
            )

        owner = db.query(Organization).filter(
            Organization.id == batch.organization_id
        ).first()
        if owner is None or not owner.is_verified or not owner.is_active:
            raise HTTPException(
                status_code=400,
                detail="The batch owner must be active and verified"
            )
        if batch.batch_status != "available":
            raise HTTPException(
                status_code=400,
                detail="Batch is not available for redistribution"
            )
        if batch.expiry_date < date.today():
            raise HTTPException(
                status_code=400,
                detail="Expired medicines cannot be redistributed"
            )
        if available_offer_quantity(batch) < request.requested_quantity:
            raise HTTPException(
                status_code=400,
                detail="Requested quantity exceeds unreserved offered stock"
            )

        reserve_stock = recipient.is_verified
        if reserve_stock:
            reserved = db.query(MedicineBatch).filter(
                MedicineBatch.id == batch.id,
                MedicineBatch.batch_status == "available",
                MedicineBatch.expiry_date >= date.today(),
                MedicineBatch.quantity - MedicineBatch.reserved_quantity
                >= request.requested_quantity,
                MedicineBatch.offered_quantity
                - MedicineBatch.reserved_quantity
                >= request.requested_quantity
            ).update(
                {
                    MedicineBatch.reserved_quantity:
                        MedicineBatch.reserved_quantity
                        + request.requested_quantity
                },
                synchronize_session=False
            )
            if reserved != 1:
                db.rollback()
                raise HTTPException(
                    status_code=409,
                    detail="Offered stock was reserved by another request"
                )

    new_request = RedistributionRequest(
        batch_id=batch.id if batch else None,
        medicine_name=(
            batch.medicine_name if batch else request.medicine_name
        ),
        requesting_organization_id=recipient.id,
        requested_quantity=request.requested_quantity,
        status="pending",
        stock_reserved=reserve_stock
    )
    db.add(new_request)
    db.commit()
    db.refresh(new_request)

    return {
        "message": (
            "Open medicine request submitted. Eligible verified partners can "
            "match it; stock is not reserved until a batch is matched."
            if batch is None
            else (
                "Request submitted for qualified human review; stock is "
                "reserved pending review."
                if reserve_stock
                else (
                    "Request submitted for human review. Organization "
                    "verification is required before stock can be reserved."
                )
            )
        ),
        "request_id": new_request.id,
        "status": new_request.status,
        "requested_quantity": new_request.requested_quantity,
        "batch_id": new_request.batch_id,
        "medicine_name": new_request.medicine_name
    }


@router.get("/requests")
def get_requests(
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization)
):
    rows = db.query(
        RedistributionRequest,
        MedicineBatch,
        Organization
    ).outerjoin(
        MedicineBatch,
        RedistributionRequest.batch_id == MedicineBatch.id
    ).join(
        Organization,
        RedistributionRequest.requesting_organization_id == Organization.id
    ).filter(
        or_(
            RedistributionRequest.requesting_organization_id == organization.id,
            MedicineBatch.organization_id == organization.id
        )
    ).order_by(RedistributionRequest.created_at.desc()).all()

    return {
        "total": len(rows),
        "requests": [
            {
                "id": item.id,
                "batch_id": item.batch_id,
                "medicine_name": (
                    item.medicine_name
                    or (batch.medicine_name if batch else None)
                ),
                "batch_number": batch.batch_number if batch else None,
                "requesting_organization_id": item.requesting_organization_id,
                "requesting_organization_name": requester.name,
                "requested_quantity": item.requested_quantity,
                "status": item.status,
                "created_at": item.created_at,
                "stock_reserved": item.stock_reserved
            }
            for item, batch, requester in rows
        ]
    }


@router.get("/requests/open")
def get_open_requests(
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization)
):
    if not organization.is_verified:
        return {"total": 0, "requests": []}

    requests = db.query(
        RedistributionRequest,
        Organization
    ).join(
        Organization,
        RedistributionRequest.requesting_organization_id == Organization.id
    ).filter(
        RedistributionRequest.batch_id.is_(None),
        RedistributionRequest.status == "pending",
        RedistributionRequest.requesting_organization_id != organization.id,
        Organization.is_verified.is_(True),
        Organization.is_active.is_(True)
    ).order_by(RedistributionRequest.created_at.asc()).all()

    return {
        "total": len(requests),
        "requests": [
            {
                "id": request.id,
                "medicine_name": request.medicine_name,
                "requested_quantity": request.requested_quantity,
                "requesting_organization_id":
                    request.requesting_organization_id,
                "requesting_organization_name": requester.name,
                "created_at": request.created_at,
                "status": request.status
            }
            for request, requester in requests
        ]
    }


@router.post("/requests/{request_id}/match")
def match_open_request(
    request_id: int,
    match: RedistributionRequestMatch,
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization)
):
    if not organization.is_verified:
        raise HTTPException(
            status_code=403,
            detail="Organization verification is required to match requests"
        )

    request = db.query(RedistributionRequest).filter(
        RedistributionRequest.id == request_id,
        RedistributionRequest.batch_id.is_(None),
        RedistributionRequest.status == "pending"
    ).first()
    if request is None:
        raise HTTPException(
            status_code=404,
            detail="Open medicine request not found"
        )
    if request.requesting_organization_id == organization.id:
        raise HTTPException(
            status_code=400,
            detail="An organization cannot match its own request"
        )

    recipient = db.query(Organization).filter(
        Organization.id == request.requesting_organization_id,
        Organization.is_verified.is_(True),
        Organization.is_active.is_(True)
    ).first()
    if recipient is None:
        raise HTTPException(
            status_code=409,
            detail="The requesting organization must be active and verified"
        )

    batch = db.query(MedicineBatch).filter(
        MedicineBatch.id == match.batch_id,
        MedicineBatch.organization_id == organization.id
    ).first()
    if batch is None:
        raise HTTPException(
            status_code=404,
            detail="Matching batch was not found in your inventory"
        )
    if (
        not request.medicine_name
        or normalize_medicine_name(request.medicine_name)
        != normalize_medicine_name(batch.medicine_name)
    ):
        raise HTTPException(
            status_code=400,
            detail=(
                "Only an exact medicine-name match can be selected. "
                "This check does not establish clinical suitability."
            )
        )
    if (
        batch.batch_status != "available"
        or batch.expiry_date < date.today()
        or available_offer_quantity(batch) < request.requested_quantity
    ):
        raise HTTPException(
            status_code=409,
            detail="The batch does not have enough eligible offered stock"
        )

    reserved = db.query(MedicineBatch).filter(
        MedicineBatch.id == batch.id,
        MedicineBatch.organization_id == organization.id,
        MedicineBatch.batch_status == "available",
        MedicineBatch.expiry_date >= date.today(),
        MedicineBatch.quantity - MedicineBatch.reserved_quantity
        >= request.requested_quantity,
        MedicineBatch.offered_quantity - MedicineBatch.reserved_quantity
        >= request.requested_quantity
    ).update(
        {
            MedicineBatch.reserved_quantity:
                MedicineBatch.reserved_quantity + request.requested_quantity
        },
        synchronize_session=False
    )
    if reserved != 1:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Offered stock was reserved by another request"
        )

    matched = db.query(RedistributionRequest).filter(
        RedistributionRequest.id == request.id,
        RedistributionRequest.batch_id.is_(None),
        RedistributionRequest.status == "pending"
    ).update(
        {
            RedistributionRequest.batch_id: batch.id,
            RedistributionRequest.stock_reserved: True
        },
        synchronize_session=False
    )
    if matched != 1:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="This request was matched by another organization"
        )

    db.commit()
    return {
        "request_id": request.id,
        "batch_id": batch.id,
        "status": "pending",
        "stock_reserved": True,
        "message": (
            "Eligible stock matched and reserved pending administrator "
            "review. Human review is still required."
        )
    }


@router.post("/requests/{request_id}/approve")
def approve_request(
    request_id: int,
    db: Session = Depends(get_db),
    _: None = Depends(require_admin_access)
):
    request = db.query(RedistributionRequest).filter(
        RedistributionRequest.id == request_id
    ).first()
    if request is None:
        raise HTTPException(
            status_code=404,
            detail="Redistribution request not found"
        )
    if request.status != "pending":
        raise HTTPException(
            status_code=400,
            detail="Only pending requests can be approved"
        )
    if request.batch_id is None:
        raise HTTPException(
            status_code=409,
            detail=(
                "This open medicine request must be matched to an eligible "
                "batch before approval"
            )
        )

    recipient = db.query(Organization).filter(
        Organization.id == request.requesting_organization_id
    ).first()
    if (
        recipient is None
        or not recipient.is_verified
        or not recipient.is_active
    ):
        raise HTTPException(
            status_code=400,
            detail="The requesting organization must be active and verified"
        )

    batch = db.query(MedicineBatch).filter(
        MedicineBatch.id == request.batch_id
    ).first()
    if batch is None:
        raise HTTPException(
            status_code=404,
            detail="Medicine batch not found"
        )

    owner = db.query(Organization).filter(
        Organization.id == batch.organization_id
    ).first()
    if (
        batch.batch_status != "available"
        or batch.expiry_date < date.today()
        or batch.quantity < request.requested_quantity
        or batch.offered_quantity is None
        or batch.offered_quantity < request.requested_quantity
        or (
            request.stock_reserved
            and batch.reserved_quantity < request.requested_quantity
        )
        or (
            not request.stock_reserved
            and available_offer_quantity(batch) < request.requested_quantity
        )
        or owner is None
        or not owner.is_verified
        or not owner.is_active
    ):
        raise HTTPException(
            status_code=400,
            detail="Batch failed final eligibility checks"
        )

    claimed = db.query(RedistributionRequest).filter(
        RedistributionRequest.id == request.id,
        RedistributionRequest.status == "pending"
    ).update(
        {RedistributionRequest.status: "approved"},
        synchronize_session=False
    )
    if claimed != 1:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail="Only pending requests can be approved"
        )
    db.refresh(request)

    stock_query = db.query(MedicineBatch).filter(
        MedicineBatch.id == batch.id,
        MedicineBatch.batch_status == "available",
        MedicineBatch.expiry_date >= date.today(),
        MedicineBatch.quantity >= request.requested_quantity,
        MedicineBatch.offered_quantity >= request.requested_quantity
    )
    stock_changes = {
        MedicineBatch.quantity:
            MedicineBatch.quantity - request.requested_quantity,
        MedicineBatch.offered_quantity:
            MedicineBatch.offered_quantity - request.requested_quantity
    }
    if request.stock_reserved:
        stock_query = stock_query.filter(
            MedicineBatch.reserved_quantity >= request.requested_quantity
        )
        stock_changes[MedicineBatch.reserved_quantity] = (
            MedicineBatch.reserved_quantity - request.requested_quantity
        )
    else:
        stock_query = stock_query.filter(
            MedicineBatch.quantity - MedicineBatch.reserved_quantity
            >= request.requested_quantity,
            MedicineBatch.offered_quantity - MedicineBatch.reserved_quantity
            >= request.requested_quantity
        )

    stock_updated = stock_query.update(
        stock_changes,
        synchronize_session=False
    )
    if stock_updated != 1:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail="Batch failed final eligibility checks"
        )

    db.refresh(batch)
    transfer = Transfer(
        request_id=request.id,
        status="approved"
    )
    db.add(transfer)
    db.commit()
    db.refresh(transfer)

    return {
        "message": (
            "Request approved by the configured human reviewer; transfer "
            "is simulated"
        ),
        "request_id": request.id,
        "transfer_id": transfer.id,
        "remaining_quantity": batch.quantity,
        "transfer_status": transfer.status
    }


@router.post("/requests/{request_id}/reject")
def reject_request(
    request_id: int,
    db: Session = Depends(get_db),
    _: None = Depends(require_admin_access)
):
    request = db.query(RedistributionRequest).filter(
        RedistributionRequest.id == request_id
    ).first()
    if request is None:
        raise HTTPException(
            status_code=404,
            detail="Redistribution request not found"
        )
    if request.status != "pending":
        raise HTTPException(
            status_code=400,
            detail="Only pending requests can be rejected"
        )

    if request.stock_reserved and request.batch_id is not None:
        released = db.query(MedicineBatch).filter(
            MedicineBatch.id == request.batch_id,
            MedicineBatch.reserved_quantity >= request.requested_quantity
        ).update(
            {
                MedicineBatch.reserved_quantity:
                    MedicineBatch.reserved_quantity
                    - request.requested_quantity
            },
            synchronize_session=False
        )
        if released != 1:
            db.rollback()
            raise HTTPException(
                status_code=409,
                detail="Reserved stock changed before the request was rejected"
            )

    rejected = db.query(RedistributionRequest).filter(
        RedistributionRequest.id == request.id,
        RedistributionRequest.status == "pending"
    ).update(
        {RedistributionRequest.status: "rejected"},
        synchronize_session=False
    )
    if rejected != 1:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Request status changed before it could be rejected"
        )

    db.commit()
    db.refresh(request)
    return {
        "message": "Redistribution request rejected by the reviewer",
        "request_id": request.id,
        "status": request.status
    }


@router.post("/requests/{request_id}/cancel")
def cancel_request(
    request_id: int,
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization)
):
    request = db.query(RedistributionRequest).filter(
        RedistributionRequest.id == request_id,
        RedistributionRequest.requesting_organization_id == organization.id
    ).first()
    if request is None:
        raise HTTPException(
            status_code=404,
            detail="Redistribution request not found"
        )
    if request.status != "pending":
        raise HTTPException(
            status_code=409,
            detail="Only pending requests can be cancelled"
        )

    if request.stock_reserved and request.batch_id is not None:
        released = db.query(MedicineBatch).filter(
            MedicineBatch.id == request.batch_id,
            MedicineBatch.reserved_quantity >= request.requested_quantity
        ).update(
            {
                MedicineBatch.reserved_quantity:
                    MedicineBatch.reserved_quantity
                    - request.requested_quantity
            },
            synchronize_session=False
        )
        if released != 1:
            db.rollback()
            raise HTTPException(
                status_code=409,
                detail="Reserved stock changed before the request was cancelled"
            )

    cancelled = db.query(RedistributionRequest).filter(
        RedistributionRequest.id == request.id,
        RedistributionRequest.requesting_organization_id == organization.id,
        RedistributionRequest.status == "pending"
    ).update(
        {RedistributionRequest.status: "cancelled"},
        synchronize_session=False
    )
    if cancelled != 1:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Request status changed before it could be cancelled"
        )

    db.commit()
    return {
        "message": "Redistribution request cancelled",
        "request_id": request.id,
        "status": "cancelled"
    }


@router.get("/transfers")
def get_transfers(
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization)
):
    transfers = db.query(Transfer).join(
        RedistributionRequest,
        Transfer.request_id == RedistributionRequest.id
    ).join(
        MedicineBatch,
        RedistributionRequest.batch_id == MedicineBatch.id
    ).filter(
        or_(
            RedistributionRequest.requesting_organization_id == organization.id,
            MedicineBatch.organization_id == organization.id
        )
    ).order_by(Transfer.created_at.desc()).all()

    return {
        "total": len(transfers),
        "transfers": [
            {
                "id": transfer.id,
                "request_id": transfer.request_id,
                "status": transfer.status,
                "created_at": transfer.created_at
            }
            for transfer in transfers
        ]
    }


@router.post("/transfers/{transfer_id}/complete")
def complete_transfer(
    transfer_id: int,
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization)
):
    transfer = db.query(Transfer).filter(
        Transfer.id == transfer_id
    ).first()
    if transfer is None:
        raise HTTPException(
            status_code=404,
            detail="Transfer not found"
        )
    if transfer.status != "approved":
        raise HTTPException(
            status_code=400,
            detail="Only approved transfers can be completed"
        )

    request = db.query(RedistributionRequest).filter(
        RedistributionRequest.id == transfer.request_id
    ).first()
    if request is None:
        raise HTTPException(
            status_code=404,
            detail="Redistribution request not found"
        )
    if request.requesting_organization_id != organization.id:
        raise HTTPException(
            status_code=403,
            detail="Only the receiving organization can complete this transfer"
        )

    transfer_updated = db.query(Transfer).filter(
        Transfer.id == transfer.id,
        Transfer.status == "approved"
    ).update(
        {Transfer.status: "completed"},
        synchronize_session=False
    )
    request_updated = db.query(RedistributionRequest).filter(
        RedistributionRequest.id == request.id,
        RedistributionRequest.status == "approved"
    ).update(
        {RedistributionRequest.status: "completed"},
        synchronize_session=False
    )
    if transfer_updated != 1 or request_updated != 1:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail="Transfer or request status changed before completion"
        )

    db.commit()
    db.refresh(transfer)
    db.refresh(request)
    return {
        "message": "Simulated transfer marked as completed",
        "transfer_id": transfer.id,
        "status": transfer.status
    }
