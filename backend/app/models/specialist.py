from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.sql import func

from app.database import Base


class SpecialistProfile(Base):
    """Individual medical specialist account normally affiliated with a verified hospital."""

    __tablename__ = "specialist_profiles"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(150), nullable=False, unique=True, index=True)
    password_hash = Column(String(255), nullable=False)
    full_name = Column(String(150), nullable=False)
    role = Column(String(30), nullable=False, default="SPECIALIST", server_default="SPECIALIST")

    medical_registration_number = Column(String(80), nullable=False, index=True)
    registration_authority = Column(String(150), nullable=False)
    verification_status = Column(
        String(20),
        nullable=False,
        default="PENDING",
        server_default="PENDING",
        index=True,
    )
    specialty = Column(String(120), nullable=False, index=True)
    subspecialty = Column(String(120), nullable=True)
    qualifications = Column(String(250), nullable=False)
    years_experience = Column(Integer, nullable=True)

    hospital_organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=True, index=True)
    hospital_affiliation_verified = Column(Boolean, nullable=False, default=False, server_default=text("0"))
    designation = Column(String(120), nullable=True)
    contact_phone = Column(String(30), nullable=True)
    availability_status = Column(String(30), nullable=False, default="AVAILABLE", server_default="AVAILABLE", index=True)
    supports_remote = Column(Boolean, nullable=False, default=True, server_default=text("1"))
    supports_in_person = Column(Boolean, nullable=False, default=True, server_default=text("1"))
    location = Column(String(150), nullable=True)
    city = Column(String(100), nullable=True, index=True)
    state = Column(String(100), nullable=True)
    languages_spoken = Column(String(200), nullable=True)
    services_offered = Column(Text, nullable=True)
    preferred_language = Column(String(10), nullable=False, default="en", server_default="en")

    is_active = Column(Boolean, nullable=False, default=True, server_default=text("1"))
    verified_at = Column(DateTime, nullable=True)
    verified_by_admin_id = Column(Integer, nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=True, server_default=func.now(), onupdate=func.now())


class SpecialistSession(Base):
    __tablename__ = "specialist_sessions"

    id = Column(Integer, primary_key=True, index=True)
    specialist_id = Column(Integer, ForeignKey("specialist_profiles.id"), nullable=False, index=True)
    token_hash = Column(String(64), nullable=False, unique=True, index=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    expires_at = Column(DateTime, nullable=False)


class SpecialistRequest(Base):
    """Emergency specialist coordination request submitted by an authorized hospital."""

    __tablename__ = "specialist_requests"

    id = Column(Integer, primary_key=True, index=True)
    requesting_hospital_id = Column(Integer, ForeignKey("organizations.id"), nullable=False, index=True)
    specialty = Column(String(120), nullable=False, index=True)
    subspecialty = Column(String(120), nullable=True)
    assistance_type = Column(String(120), nullable=False)
    emergency_level = Column(String(20), nullable=False, default="HIGH", server_default="HIGH")
    required_by = Column(DateTime, nullable=True)
    consultation_mode = Column(String(20), nullable=False, default="EITHER", server_default="EITHER")
    location = Column(String(150), nullable=True)
    city = Column(String(100), nullable=True, index=True)
    case_context = Column(Text, nullable=False)
    authorized_contact_name = Column(String(120), nullable=True)
    authorized_contact_phone = Column(String(30), nullable=True)
    patient_consent_confirmed = Column(Boolean, nullable=False, default=False, server_default=text("0"))

    status = Column(String(40), nullable=False, default="OPEN", server_default="OPEN", index=True)
    confirmed_specialist_id = Column(Integer, ForeignKey("specialist_profiles.id"), nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=True, server_default=func.now(), onupdate=func.now())


class SpecialistResponse(Base):
    """Specialist's response, alternative time, fee proposal, and engagement/payment status."""

    __tablename__ = "specialist_responses"

    id = Column(Integer, primary_key=True, index=True)
    request_id = Column(Integer, ForeignKey("specialist_requests.id"), nullable=False, index=True)
    specialist_id = Column(Integer, ForeignKey("specialist_profiles.id"), nullable=False, index=True)
    decision = Column(String(30), nullable=False)  # ACCEPTED, DECLINED, CLARIFICATION_REQUESTED
    availability_note = Column(String(250), nullable=True)
    proposed_time = Column(DateTime, nullable=True)
    proposed_fee_amount = Column(Float, nullable=True)
    agreed_fee_amount = Column(Float, nullable=True)
    fee_currency = Column(String(10), nullable=False, default="INR", server_default="INR")
    service_type = Column(String(120), nullable=True)
    payment_responsibility = Column(String(120), nullable=True)
    payment_status = Column(String(30), nullable=False, default="NOT_PROPOSED", server_default="NOT_PROPOSED")
    invoice_reference = Column(String(120), nullable=True)
    hospital_confirmed = Column(Boolean, nullable=False, default=False, server_default=text("0"))
    engagement_status = Column(String(40), nullable=False, default="AWAITING_HOSPITAL_CONFIRMATION")
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=True, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        CheckConstraint("proposed_fee_amount IS NULL OR proposed_fee_amount >= 0", name="check_spec_fee_nonneg"),
        CheckConstraint("agreed_fee_amount IS NULL OR agreed_fee_amount >= 0", name="check_spec_agreed_fee_nonneg"),
    )


class SpecialistEngagementLog(Base):
    """Immutable timestamped transition history for specialist requests."""

    __tablename__ = "specialist_engagement_logs"

    id = Column(Integer, primary_key=True, index=True)
    request_id = Column(Integer, ForeignKey("specialist_requests.id"), nullable=False, index=True)
    actor_type = Column(String(30), nullable=False)
    actor_id = Column(Integer, nullable=True)
    from_status = Column(String(40), nullable=True)
    to_status = Column(String(40), nullable=False)
    note = Column(String(300), nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
