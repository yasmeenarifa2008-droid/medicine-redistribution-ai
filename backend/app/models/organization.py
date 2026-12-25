from sqlalchemy import Boolean, Column, DateTime, Float, Integer, String, text
from sqlalchemy.sql import func

from app.database import Base


class Organization(Base):
    __tablename__ = "organizations"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(150), nullable=False)
    organization_type = Column(String(50), nullable=False)
    role = Column(String(30), nullable=False, default="PHARMACY", server_default="PHARMACY", index=True)
    location = Column(String(150), nullable=False)
    address_line = Column(String(250), nullable=True)
    city = Column(String(100), nullable=True, index=True)
    state = Column(String(100), nullable=True, index=True)
    country = Column(String(100), nullable=True, default="India", server_default="India")
    postal_code = Column(String(20), nullable=True)
    contact_email = Column(String(150), nullable=True, unique=True)
    phone = Column(String(20), nullable=True)
    contact_person_name = Column(String(120), nullable=True)
    contact_designation = Column(String(120), nullable=True)
    operating_hours = Column(String(120), nullable=True)
    preferred_language = Column(String(10), nullable=False, default="en", server_default="en")
    password_hash = Column(String(255), nullable=True)
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    is_verified = Column(Boolean, default=False)
    verification_status = Column(
        String(20),
        nullable=False,
        default="PENDING",
        server_default="PENDING",
        index=True,
    )
    is_active = Column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("1"),
    )
    last_inventory_update = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=True, server_default=func.now())
    updated_at = Column(DateTime, nullable=True, server_default=func.now(), onupdate=func.now())
    verified_at = Column(DateTime, nullable=True)
    verified_by_admin_id = Column(Integer, nullable=True)
