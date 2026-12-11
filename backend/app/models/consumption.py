
from sqlalchemy import Column, Integer, String, Date, ForeignKey
from app.database import Base


class ConsumptionRecord(Base):
    __tablename__ = "consumption_records"

    id = Column(Integer, primary_key=True, index=True)

    organization_id = Column(
        Integer,
        ForeignKey("organizations.id"),
        nullable=False
    )

    medicine_name = Column(String(150), nullable=False)
    consumption_date = Column(Date, nullable=False)
    quantity_used = Column(Integer, nullable=False)
