
from sqlalchemy import Boolean, Column, Float, Integer, String, text
from app.database import Base


class Organization(Base):
    __tablename__ = "organizations"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(150), nullable=False)
    organization_type = Column(String(50), nullable=False)
    location = Column(String(150), nullable=False)
    contact_email = Column(String(150), nullable=True, unique=True)
    phone = Column(String(20), nullable=True)
    password_hash = Column(String(255), nullable=True)
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    is_verified = Column(Boolean, default=False)
    is_active = Column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("1")
    )
