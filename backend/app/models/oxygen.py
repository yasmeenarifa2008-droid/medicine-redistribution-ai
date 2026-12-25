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


class OxygenAvailability(Base):
    """Confirmed hospital-reported medical oxygen cylinder availability.

    Strictly restricted to verified HOSPITAL organizations.
    """

    __tablename__ = "oxygen_availability"

    id = Column(Integer, primary_key=True, index=True)
    hospital_organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=False, index=True)
    cylinder_capacity = Column(String(60), nullable=False, index=True)  # e.g. '10L (Type B)', '46.7L (Type D)'
    cylinder_specification = Column(String(120), nullable=False, index=True)  # e.g. 'IS 7285 Medical Oxygen Valve Bullnose'
    filled_quantity = Column(Integer, nullable=False, default=0)
    empty_quantity = Column(Integer, nullable=False, default=0)
    reserved_filled_quantity = Column(Integer, nullable=False, default=0, server_default=text("0"))
    reserved_empty_quantity = Column(Integer, nullable=False, default=0, server_default=text("0"))
    availability_status = Column(String(30), nullable=False, default="AVAILABLE", server_default="AVAILABLE", index=True)
    location = Column(String(150), nullable=True)
    city = Column(String(100), nullable=True, index=True)
    state = Column(String(100), nullable=True)
    notes = Column(Text, nullable=True)
    is_synthetic = Column(Boolean, nullable=False, default=False, server_default=false())
    last_updated_at = Column(DateTime, nullable=False, server_default=func.now())
    created_at = Column(DateTime, nullable=False, server_default=func.now())

    __table_args__ = (
        CheckConstraint("filled_quantity >= 0", name="check_ox_filled_nonneg"),
        CheckConstraint("empty_quantity >= 0", name="check_ox_empty_nonneg"),
        CheckConstraint("reserved_filled_quantity >= 0", name="check_ox_res_filled_nonneg"),
        CheckConstraint("reserved_empty_quantity >= 0", name="check_ox_res_empty_nonneg"),
        CheckConstraint("reserved_filled_quantity <= filled_quantity", name="check_ox_res_filled_bound"),
        CheckConstraint("reserved_empty_quantity <= empty_quantity", name="check_ox_res_empty_bound"),
    )


class OxygenRequest(Base):
    """Hospital-to-hospital medical oxygen cylinder request."""

    __tablename__ = "oxygen_requests"

    id = Column(Integer, primary_key=True, index=True)
    requesting_hospital_id = Column(Integer, ForeignKey("organizations.id"), nullable=False, index=True)
    resource_category = Column(String(60), nullable=False, default="Medical oxygen cylinder", server_default="Medical oxygen cylinder")
    cylinder_capacity = Column(String(60), nullable=False, index=True)
    cylinder_specification = Column(String(120), nullable=False, index=True)
    fill_requirement = Column(String(20), nullable=False, index=True)  # FILLED | EMPTY
    required_quantity = Column(Integer, nullable=False)
    allocated_quantity = Column(Integer, nullable=False, default=0, server_default=text("0"))
    urgency = Column(String(20), nullable=False, default="HIGH", server_default="HIGH")
    location = Column(String(150), nullable=True)
    city = Column(String(100), nullable=True, index=True)
    required_by = Column(DateTime, nullable=True)
    transport_preference = Column(String(40), nullable=False, default="PICKUP", server_default="PICKUP")  # PICKUP | TRANSPORT_COORDINATION
    notes = Column(Text, nullable=True)
    status = Column(String(30), nullable=False, default="OPEN", server_default="OPEN", index=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=True, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        CheckConstraint("required_quantity > 0", name="check_ox_req_positive"),
    )


class OxygenOffer(Base):
    """Offer submitted by a verified supplying hospital against an oxygen request (full or partial)."""

    __tablename__ = "oxygen_offers"

    id = Column(Integer, primary_key=True, index=True)
    request_id = Column(Integer, ForeignKey("oxygen_requests.id"), nullable=False, index=True)
    availability_id = Column(Integer, ForeignKey("oxygen_availability.id"), nullable=False, index=True)
    supplying_hospital_id = Column(Integer, ForeignKey("organizations.id"), nullable=False, index=True)
    requesting_hospital_id = Column(Integer, ForeignKey("organizations.id"), nullable=False, index=True)
    offered_quantity = Column(Integer, nullable=False)
    status = Column(String(30), nullable=False, default="AWAITING_APPROVAL", server_default="AWAITING_APPROVAL", index=True)
    stock_reserved = Column(Boolean, nullable=False, default=False, server_default=false())
    stock_deducted = Column(Boolean, nullable=False, default=False, server_default=false())
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=True, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        CheckConstraint("offered_quantity > 0", name="check_ox_offer_positive"),
    )


class OxygenTransfer(Base):
    """Independent transfer tracking record for an accepted oxygen offer."""

    __tablename__ = "oxygen_transfers"

    id = Column(Integer, primary_key=True, index=True)
    request_id = Column(Integer, ForeignKey("oxygen_requests.id"), nullable=False, index=True)
    offer_id = Column(Integer, ForeignKey("oxygen_offers.id"), nullable=False, unique=True, index=True)
    availability_id = Column(Integer, ForeignKey("oxygen_availability.id"), nullable=False)
    supplying_hospital_id = Column(Integer, ForeignKey("organizations.id"), nullable=False, index=True)
    requesting_hospital_id = Column(Integer, ForeignKey("organizations.id"), nullable=False, index=True)
    accepted_quantity = Column(Integer, nullable=False)
    dispatched_quantity = Column(Integer, nullable=False, default=0, server_default=text("0"))
    received_quantity = Column(Integer, nullable=False, default=0, server_default=text("0"))
    damaged_quantity = Column(Integer, nullable=False, default=0, server_default=text("0"))
    missing_quantity = Column(Integer, nullable=False, default=0, server_default=text("0"))
    discrepancy_notes = Column(Text, nullable=True)
    handover_reference = Column(String(120), nullable=True)
    status = Column(String(30), nullable=False, default="APPROVED", server_default="APPROVED", index=True)
    dispatched_at = Column(DateTime, nullable=True)
    received_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=True, server_default=func.now(), onupdate=func.now())


class OxygenMessage(Base):
    """Hospital-to-hospital request-scoped communication & system event log."""

    __tablename__ = "oxygen_messages"

    id = Column(Integer, primary_key=True, index=True)
    request_id = Column(Integer, ForeignKey("oxygen_requests.id"), nullable=False, index=True)
    transfer_id = Column(Integer, ForeignKey("oxygen_transfers.id"), nullable=True)
    sender_hospital_id = Column(Integer, ForeignKey("organizations.id"), nullable=True)
    message_type = Column(String(30), nullable=False, default="CHAT", server_default="CHAT")
    body = Column(Text, nullable=False)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
