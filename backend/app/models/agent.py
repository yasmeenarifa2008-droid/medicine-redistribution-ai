from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text, text
from sqlalchemy.sql import func

from app.database import Base


class AgentActivityLog(Base):
    """Transparent audit trail of deterministic AI agent recommendations (never auto-executes)."""

    __tablename__ = "agent_activity_logs"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=True, index=True)
    action_type = Column(String(60), nullable=False, index=True)
    entity_type = Column(String(60), nullable=True)
    entity_id = Column(Integer, nullable=True)
    explanation = Column(Text, nullable=False)
    recommendation_json = Column(Text, nullable=True)
    human_approved = Column(Boolean, nullable=False, default=False, server_default=text("0"))
    created_at = Column(DateTime, nullable=False, server_default=func.now())
