from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from app.models.audit_log import AuditLog


def record_audit_event(
    db: Session,
    *,
    action: str,
    entity_type: str,
    summary: str,
    actor_type: str = "SYSTEM",
    actor_id: int | None = None,
    actor_role: str | None = None,
    organization_id: int | None = None,
    entity_id: int | None = None,
    details: dict[str, Any] | None = None,
    commit: bool = False,
) -> AuditLog:
    """Append an immutable audit log entry within the caller's transaction."""
    entry = AuditLog(
        actor_type=actor_type,
        actor_id=actor_id,
        actor_role=actor_role,
        organization_id=organization_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        summary=summary[:300],
        details_json=json.dumps(details, default=str) if details else None,
    )
    db.add(entry)
    if commit:
        db.commit()
        db.refresh(entry)
    return entry
