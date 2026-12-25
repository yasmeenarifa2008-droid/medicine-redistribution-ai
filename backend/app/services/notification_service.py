from __future__ import annotations

from sqlalchemy.orm import Session

from app.models.communication import Notification


def notify_organization(
    db: Session,
    *,
    organization_id: int,
    event_type: str,
    title: str,
    body: str,
    entity_type: str | None = None,
    entity_id: int | None = None,
) -> Notification:
    note = Notification(
        recipient_organization_id=organization_id,
        event_type=event_type[:60],
        title=title[:160],
        body=body[:500],
        entity_type=entity_type,
        entity_id=entity_id,
        is_read=False,
    )
    db.add(note)
    return note
