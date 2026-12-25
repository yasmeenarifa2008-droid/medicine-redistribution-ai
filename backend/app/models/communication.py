from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.sql import false, func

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


class OrganizationConversation(Base):
    """Central organization-to-organization conversation (direct or linked to a request/transfer)."""

    __tablename__ = "organization_conversations"

    id = Column(Integer, primary_key=True, index=True)
    context_key = Column(String(140), nullable=False, unique=True, index=True)
    org_a_id = Column(Integer, ForeignKey("organizations.id"), nullable=False, index=True)
    org_b_id = Column(Integer, ForeignKey("organizations.id"), nullable=False, index=True)
    conversation_type = Column(String(40), nullable=False, default="DIRECT", server_default="DIRECT", index=True)
    linked_entity_type = Column(String(40), nullable=True, index=True)
    linked_entity_id = Column(Integer, nullable=True, index=True)
    last_message_preview = Column(String(240), nullable=True)
    last_message_at = Column(DateTime, nullable=True, index=True)
    org_a_last_read_msg_id = Column(Integer, nullable=False, default=0, server_default=text("0"))
    org_b_last_read_msg_id = Column(Integer, nullable=False, default=0, server_default=text("0"))
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=True, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        CheckConstraint("org_a_id < org_b_id", name="check_org_conv_canonical_order"),
    )


class OrganizationMessage(Base):
    """Immutable message belonging to an OrganizationConversation."""

    __tablename__ = "organization_messages"

    id = Column(Integer, primary_key=True, index=True)
    conversation_id = Column(Integer, ForeignKey("organization_conversations.id"), nullable=False, index=True)
    sender_organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=True, index=True)
    message_type = Column(String(20), nullable=False, default="TEXT", server_default="TEXT")
    body = Column(Text, nullable=False)
    created_at = Column(DateTime, nullable=False, server_default=func.now(), index=True)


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
    is_read = Column(Boolean, nullable=False, default=False, server_default=false(), index=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now(), index=True)
