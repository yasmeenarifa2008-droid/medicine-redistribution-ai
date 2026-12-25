from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.communication import Notification
from app.models.organization import Organization
from app.security import get_current_organization

router = APIRouter(prefix="/api/notifications", tags=["Notifications"])


@router.get("/")
def list_notifications(
    unread_only: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    query = db.query(Notification).filter(
        Notification.recipient_organization_id == organization.id
    )
    unread_count = query.filter(Notification.is_read.is_(False)).count()
    if unread_only:
        query = query.filter(Notification.is_read.is_(False))

    items = query.order_by(Notification.id.desc()).limit(limit).all()
    return {
        "unread_count": unread_count,
        "total": len(items),
        "notifications": [
            {
                "id": n.id,
                "event_type": n.event_type,
                "title": n.title,
                "body": n.body,
                "entity_type": n.entity_type,
                "entity_id": n.entity_id,
                "is_read": n.is_read,
                "created_at": n.created_at,
            }
            for n in items
        ],
    }


@router.post("/{notification_id}/read")
def mark_notification_read(
    notification_id: int,
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    note = db.query(Notification).filter(
        Notification.id == notification_id,
        Notification.recipient_organization_id == organization.id,
    ).first()
    if note is None:
        raise HTTPException(status_code=404, detail="Notification not found.")
    note.is_read = True
    db.commit()
    return {"id": note.id, "is_read": True}


@router.post("/read-all")
def mark_all_notifications_read(
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    count = (
        db.query(Notification)
        .filter(
            Notification.recipient_organization_id == organization.id,
            Notification.is_read.is_(False),
        )
        .update({Notification.is_read: True}, synchronize_session=False)
    )
    db.commit()
    return {"marked_read": count}
