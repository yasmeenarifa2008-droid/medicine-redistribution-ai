
from sqlalchemy import Column, Integer, String, Date, CheckConstraint
from app.database import Base


class MedicineBatch(Base):
    __tablename__ = "medicine_batches"

    id = Column(Integer, primary_key=True, index=True)
    medicine_name = Column(String(150), nullable=False)
    manufacturer = Column(String(150), nullable=False)
    batch_number = Column(String(100), nullable=False)
    manufacturing_date = Column(Date, nullable=False)
    expiry_date = Column(Date, nullable=False)
    quantity = Column(Integer, nullable=False)
    storage_requirements = Column(String(250))
    organization_id = Column(Integer, nullable=True)
    batch_status = Column(String(30), default="unlisted")
    offered_quantity = Column(Integer, nullable=True)

    __table_args__ = (
        CheckConstraint("quantity >= 0", name="check_quantity_nonnegative"),
    )
