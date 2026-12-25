from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.sql import false, func

from app.database import Base


class SurplusOffer(Base):
    """Independent surplus medicine offer published by a verified organization."""

    __tablename__ = "surplus_offers"

    id = Column(Integer, primary_key=True, index=True)
    batch_id = Column(Integer, ForeignKey("medicine_batches.id"), nullable=False, index=True)
    offering_organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=False, index=True)
    target_request_id = Column(Integer, ForeignKey("redistribution_requests.id"), nullable=True, index=True)

    offered_quantity = Column(Integer, nullable=False)
    reserved_quantity = Column(Integer, nullable=False, default=0, server_default=text("0"))
    status = Column(String(30), nullable=False, default="OPEN", server_default="OPEN", index=True)
    notes = Column(Text, nullable=True)
    expires_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=True, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        CheckConstraint("offered_quantity > 0", name="check_surplus_offer_positive"),
        CheckConstraint("reserved_quantity >= 0", name="check_surplus_offer_reserved_nonneg"),
        CheckConstraint("reserved_quantity <= offered_quantity", name="check_surplus_offer_reserved_bound"),
    )


class Allocation(Base):
    """Links one medicine request to one offering batch/offer for partial or full fulfilment."""

    __tablename__ = "allocations"

    id = Column(Integer, primary_key=True, index=True)
    request_id = Column(Integer, ForeignKey("redistribution_requests.id"), nullable=False, index=True)
    offer_id = Column(Integer, ForeignKey("surplus_offers.id"), nullable=True, index=True)
    batch_id = Column(Integer, ForeignKey("medicine_batches.id"), nullable=False, index=True)
    offering_organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=False, index=True)
    requesting_organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=False, index=True)

    allocated_quantity = Column(Integer, nullable=False)
    dispatched_quantity = Column(Integer, nullable=False, default=0, server_default=text("0"))
    received_quantity = Column(Integer, nullable=False, default=0, server_default=text("0"))
    damaged_quantity = Column(Integer, nullable=False, default=0, server_default=text("0"))
    missing_quantity = Column(Integer, nullable=False, default=0, server_default=text("0"))

    status = Column(
        String(30),
        nullable=False,
        default="AWAITING_APPROVAL",
        server_default="AWAITING_APPROVAL",
        index=True,
    )
    counter_quantity = Column(Integer, nullable=True)
    counter_notes = Column(Text, nullable=True)
    offer_notes = Column(Text, nullable=True)
    approved_by_org_id = Column(Integer, ForeignKey("organizations.id"), nullable=True)
    approved_by_admin_id = Column(Integer, ForeignKey("admin_users.id"), nullable=True)

    stock_reserved = Column(Boolean, nullable=False, default=False, server_default=false())
    stock_deducted = Column(Boolean, nullable=False, default=False, server_default=false())

    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=True, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        CheckConstraint("allocated_quantity > 0", name="check_allocation_positive"),
        CheckConstraint("dispatched_quantity >= 0", name="check_allocation_dispatched_nonneg"),
        CheckConstraint("received_quantity >= 0", name="check_allocation_received_nonneg"),
        CheckConstraint("damaged_quantity >= 0", name="check_allocation_damaged_nonneg"),
        CheckConstraint("missing_quantity >= 0", name="check_allocation_missing_nonneg"),
    )


class StockMovement(Base):
    """Immutable inventory stock movement ledger."""

    __tablename__ = "stock_movements"

    id = Column(Integer, primary_key=True, index=True)
    batch_id = Column(Integer, ForeignKey("medicine_batches.id"), nullable=False, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=False, index=True)
    movement_type = Column(String(40), nullable=False, index=True)
    quantity_delta = Column(Integer, nullable=False, default=0)
    reserved_delta = Column(Integer, nullable=False, default=0)
    reference_type = Column(String(40), nullable=True)
    reference_id = Column(Integer, nullable=True)
    actor_type = Column(String(30), nullable=False, default="ORGANIZATION")
    actor_id = Column(Integer, nullable=True)
    notes = Column(String(300), nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())


class TransferReceipt(Base):
    """Immutable recipient confirmation of actual received quantities and discrepancies."""

    __tablename__ = "transfer_receipts"

    id = Column(Integer, primary_key=True, index=True)
    transfer_id = Column(Integer, ForeignKey("transfers.id"), nullable=False, index=True)
    confirmed_by_org_id = Column(Integer, ForeignKey("organizations.id"), nullable=False)
    expected_quantity = Column(Integer, nullable=False)
    received_quantity = Column(Integer, nullable=False)
    damaged_quantity = Column(Integer, nullable=False, default=0, server_default=text("0"))
    missing_quantity = Column(Integer, nullable=False, default=0, server_default=text("0"))
    discrepancy_notes = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
