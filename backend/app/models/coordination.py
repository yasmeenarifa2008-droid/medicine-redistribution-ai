from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.sql import false, func

from app.database import Base


class BloodAvailability(Base):
    """Blood bank availability record or clearly labelled NGO unverified lead.

    NEVER used for automated blood compatibility or transfusion authorization.
    Freshness status is computed dynamically from last_updated_at & verification.
    """

    __tablename__ = "blood_availability"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=False, index=True)
    blood_group = Column(String(10), nullable=False, index=True)
    component_type = Column(String(40), nullable=False, index=True)
    available_units = Column(Integer, nullable=False, default=0)
    location = Column(String(150), nullable=True)
    city = Column(String(100), nullable=True, index=True)
    state = Column(String(100), nullable=True)
    is_synthetic = Column(Boolean, nullable=False, default=False, server_default=false())
    source_label = Column(String(40), nullable=False, default="ORGANIZATION_ENTRY", server_default="ORGANIZATION_ENTRY")
    notes = Column(Text, nullable=True)
    last_updated_at = Column(DateTime, nullable=False, server_default=func.now())
    created_at = Column(DateTime, nullable=False, server_default=func.now())

    __table_args__ = (
        CheckConstraint("available_units >= 0", name="check_blood_units_nonnegative"),
    )


class BloodRequest(Base):
    """Emergency blood requirement submitted by an authorized hospital."""

    __tablename__ = "blood_requests"

    id = Column(Integer, primary_key=True, index=True)
    requesting_organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=False, index=True)
    blood_group = Column(String(10), nullable=False, index=True)
    component_type = Column(String(40), nullable=False, index=True)
    required_units = Column(Integer, nullable=False)
    urgency = Column(String(20), nullable=False, default="HIGH", server_default="HIGH")
    required_by = Column(DateTime, nullable=True)
    location = Column(String(150), nullable=True)
    city = Column(String(100), nullable=True, index=True)
    contact_name = Column(String(120), nullable=True)
    contact_phone = Column(String(30), nullable=True)
    status = Column(String(30), nullable=False, default="OPEN", server_default="OPEN", index=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=True, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        CheckConstraint("required_units > 0", name="check_blood_request_positive"),
    )


class BloodRequestResponse(Base):
    """Authorized response from a verified blood bank to an emergency hospital request."""

    __tablename__ = "blood_request_responses"

    id = Column(Integer, primary_key=True, index=True)
    request_id = Column(Integer, ForeignKey("blood_requests.id"), nullable=False, index=True)
    blood_bank_id = Column(Integer, ForeignKey("organizations.id"), nullable=False, index=True)
    response_status = Column(String(30), nullable=False)  # CAN_SUPPLY | PARTIAL | UNAVAILABLE
    offered_units = Column(Integer, nullable=False, default=0)
    contact_name = Column(String(120), nullable=True)
    contact_phone = Column(String(30), nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())


class NgoCamp(Base):
    """NGO coordination activity / donation camp / assistance initiative."""

    __tablename__ = "ngo_camps"

    id = Column(Integer, primary_key=True, index=True)
    ngo_organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=False, index=True)
    title = Column(String(180), nullable=False)
    camp_type = Column(String(40), nullable=False, default="HEALTH_CAMP")
    service_area = Column(String(180), nullable=False)
    city = Column(String(100), nullable=True, index=True)
    state = Column(String(100), nullable=True)
    event_date = Column(Date, nullable=True)
    contact_name = Column(String(120), nullable=True)
    contact_phone = Column(String(30), nullable=True)
    status = Column(String(30), nullable=False, default="PLANNED", server_default="PLANNED")
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())


class NgoAssistanceRequest(Base):
    """NGO support/coordination request visible to relevant verified organizations."""

    __tablename__ = "ngo_assistance_requests"

    id = Column(Integer, primary_key=True, index=True)
    ngo_organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=False, index=True)
    assistance_type = Column(String(60), nullable=False, index=True)
    title = Column(String(180), nullable=False)
    description = Column(Text, nullable=False)
    location = Column(String(150), nullable=False)
    city = Column(String(100), nullable=True, index=True)
    state = Column(String(100), nullable=True)
    required_by_date = Column(Date, nullable=True)
    urgency = Column(String(20), nullable=False, default="NORMAL", server_default="NORMAL")
    status = Column(String(30), nullable=False, default="OPEN", server_default="OPEN", index=True)
    accepted_response_id = Column(Integer, nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=True, server_default=func.now(), onupdate=func.now())


class NgoAssistanceResponse(Base):
    """Offer/response from an eligible verified organization to an NGO assistance request."""

    __tablename__ = "ngo_assistance_responses"

    id = Column(Integer, primary_key=True, index=True)
    request_id = Column(Integer, ForeignKey("ngo_assistance_requests.id"), nullable=False, index=True)
    responding_organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=False, index=True)
    offer_details = Column(Text, nullable=False)
    contact_name = Column(String(120), nullable=True)
    contact_phone = Column(String(30), nullable=True)
    status = Column(String(30), nullable=False, default="PENDING", server_default="PENDING")  # PENDING|ACCEPTED|DECLINED
    created_at = Column(DateTime, nullable=False, server_default=func.now())


class NgoAssistanceMessage(Base):
    """Permission-scoped communication thread for an NGO assistance request."""

    __tablename__ = "ngo_assistance_messages"

    id = Column(Integer, primary_key=True, index=True)
    request_id = Column(Integer, ForeignKey("ngo_assistance_requests.id"), nullable=False, index=True)
    sender_organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=False)
    body = Column(Text, nullable=False)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
