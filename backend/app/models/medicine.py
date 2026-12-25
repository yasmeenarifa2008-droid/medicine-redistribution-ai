from sqlalchemy import CheckConstraint, Column, Date, DateTime, ForeignKey, Integer, String, text
from sqlalchemy.sql import func

from app.database import Base


class MedicineBatch(Base):
    __tablename__ = "medicine_batches"

    id = Column(Integer, primary_key=True, index=True)
    medicine_name = Column(String(150), nullable=False, index=True)
    manufacturer = Column(String(150), nullable=False)
    batch_number = Column(String(100), nullable=False)
    composition = Column(String(250), nullable=True)
    strength = Column(String(80), nullable=True)
    dosage_form = Column(String(80), nullable=True)
    packaging = Column(String(120), nullable=True)
    unit_of_measurement = Column(String(40), nullable=True, default="units", server_default="units")
    location = Column(String(150), nullable=True)
    manufacturing_date = Column(Date, nullable=False)
    expiry_date = Column(Date, nullable=False, index=True)
    quantity = Column(Integer, nullable=False)
    storage_requirements = Column(String(250))
    organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=True, index=True)
    batch_status = Column(String(30), default="unlisted")
    offered_quantity = Column(Integer, nullable=True)
    reserved_quantity = Column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    updated_at = Column(DateTime, nullable=True, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        CheckConstraint("quantity >= 0", name="check_quantity_nonnegative"),
        CheckConstraint(
            "reserved_quantity >= 0",
            name="check_reserved_quantity_nonnegative",
        ),
        CheckConstraint(
            "reserved_quantity <= quantity",
            name="check_reserved_quantity_within_stock",
        ),
    )
