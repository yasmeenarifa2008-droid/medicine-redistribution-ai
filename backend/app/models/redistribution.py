from sqlalchemy import Boolean, Column, Date, DateTime, ForeignKey, Integer, String, Text, text
from sqlalchemy.sql import false, func

from app.database import Base


class RedistributionRequest(Base):
    __tablename__ = "redistribution_requests"

    id = Column(Integer, primary_key=True, index=True)
    batch_id = Column(Integer, ForeignKey("medicine_batches.id"), nullable=True)
    medicine_name = Column(String(150), nullable=True, index=True)
    composition = Column(String(250), nullable=True)
    strength = Column(String(80), nullable=True)
    dosage_form = Column(String(80), nullable=True)
    packaging = Column(String(120), nullable=True)
    standardized_code = Column(String(80), nullable=True)
    unit_of_measurement = Column(String(40), nullable=True, default="units", server_default="units")
    location = Column(String(150), nullable=True)
    city = Column(String(100), nullable=True)
    required_by_date = Column(Date, nullable=True)
    urgency = Column(String(20), nullable=True, default="NORMAL", server_default="NORMAL")
    notes = Column(Text, nullable=True)

    requesting_organization_id = Column(
        Integer,
        ForeignKey("organizations.id"),
        nullable=False,
        index=True,
    )
    requested_quantity = Column(Integer, nullable=False)
    allocated_quantity = Column(Integer, nullable=False, default=0, server_default=text("0"))
    status = Column(String(30), default="pending", index=True)
    stock_reserved = Column(Boolean, nullable=False, default=False, server_default=false())
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, nullable=True, server_default=func.now(), onupdate=func.now())


class Transfer(Base):
    __tablename__ = "transfers"

    id = Column(Integer, primary_key=True, index=True)
    request_id = Column(
        Integer,
        ForeignKey("redistribution_requests.id"),
        nullable=False,
        index=True,
    )
    allocation_id = Column(Integer, nullable=True, index=True)
    sender_organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=True, index=True)
    recipient_organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=True, index=True)
    batch_id = Column(Integer, ForeignKey("medicine_batches.id"), nullable=True)

    dispatched_quantity = Column(Integer, nullable=False, default=0, server_default=text("0"))
    received_quantity = Column(Integer, nullable=False, default=0, server_default=text("0"))
    damaged_quantity = Column(Integer, nullable=False, default=0, server_default=text("0"))
    missing_quantity = Column(Integer, nullable=False, default=0, server_default=text("0"))
    discrepancy_notes = Column(Text, nullable=True)
    carrier_info = Column(String(200), nullable=True)
    tracking_reference = Column(String(120), nullable=True)

    status = Column(String(30), default="approved", index=True)
    dispatched_at = Column(DateTime, nullable=True)
    received_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, nullable=True, server_default=func.now(), onupdate=func.now())
