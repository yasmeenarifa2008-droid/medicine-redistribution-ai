from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text, text
from sqlalchemy.sql import func

from app.database import Base


class RequestMessage(Base):
    """Request-, offer-, or transfer-scoped communication message."""

    __tablename__ = "request_messages"

    id = Column(Integer, primary_key=True, index=True)
    request_id = Column(Integer, ForeignKey("redistribution_requests.id"), nullable=False, index=True)
    allocation_id = Column(Integer, ForeignKey("allocations.id"), nullable=True, index=True)
    transfer_id = Column(Integer, ForeignKey("transfers.id"), nullable=True, index=True)
    sender_organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=True)
    message_type = Column(String(30), nullable=False, default="CHAT", server_default="CHAT")
    body = Column(Text, nullable=False)
    metadata_json = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())


class Notification(Base):
    """In-app notification delivered to an authorized organization or admin."""

    __tablename__ = "notifications"

    id = Column(Integer, primary_key=True, index=True)
    recipient_organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=True, index=True)
    recipient_admin_id = Column(Integer, ForeignKey("admin_users.id"), nullable=True, index=True)
    event_type = Column(String(60), nullable=False, index=True)
    title = Column(String(160), nullable=False)
    body = Column(String(500), nullable=False)
    entity_type = Column(String(50), nullable=True)
    entity_id = Column(Integer, nullable=True)
    is_read = Column(Boolean, nullable=False, default=False, server_default=text("0"), index=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now(), index=True)
