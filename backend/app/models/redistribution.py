
from sqlalchemy import Boolean, Column, Integer, String, DateTime, ForeignKey, text
from sqlalchemy.sql import func
from app.database import Base


class RedistributionRequest(Base):
    __tablename__ = "redistribution_requests"

    id = Column(Integer, primary_key=True, index=True)

    batch_id = Column(
        Integer,
        ForeignKey("medicine_batches.id"),
        nullable=True
    )

    medicine_name = Column(String(150), nullable=True)

    requesting_organization_id = Column(
        Integer,
        ForeignKey("organizations.id"),
        nullable=False
    )

    requested_quantity = Column(Integer, nullable=False)

    status = Column(String(30), default="pending")

    stock_reserved = Column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("0")
    )

    created_at = Column(DateTime, server_default=func.now())


class Transfer(Base):
    __tablename__ = "transfers"

    id = Column(Integer, primary_key=True, index=True)

    request_id = Column(
        Integer,
        ForeignKey("redistribution_requests.id"),
        nullable=False
    )

    status = Column(String(30), default="approved")

    created_at = Column(DateTime, server_default=func.now())
