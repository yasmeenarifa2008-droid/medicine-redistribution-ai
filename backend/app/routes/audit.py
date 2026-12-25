from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.audit_log import AuditLog
from app.models.organization import Organization
from app.security import get_current_organization, require_admin_access

router = APIRouter(prefix="/api/audit", tags=["Audit Logs"])
admin_audit_router = APIRouter(prefix="/api/admin/audit-logs", tags=["Admin audit logs"])


def _serialize(entry: AuditLog) -> dict:
    return {
        "id": entry.id,
        "actor_type": entry.actor_type,
        "actor_id": entry.actor_id,
        "actor_role": entry.actor_role,
        "organization_id": entry.organization_id,
        "action": entry.action,
        "entity_type": entry.entity_type,
        "entity_id": entry.entity_id,
        "summary": entry.summary,
        "details_json": entry.details_json,
        "created_at": entry.created_at,
    }


@router.get("/my-activity")
def get_my_audit_logs(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    entity_type: str | None = Query(default=None, max_length=60),
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    query = db.query(AuditLog).filter(AuditLog.organization_id == organization.id)
    if entity_type:
        query = query.filter(AuditLog.entity_type == entity_type.strip())
    total = query.count()
    entries = (
        query.order_by(AuditLog.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return {"total": total, "logs": [_serialize(e) for e in entries]}


@admin_audit_router.get("/")
def get_all_audit_logs(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    organization_id: int | None = Query(default=None, gt=0),
    action: str | None = Query(default=None, max_length=80),
    entity_type: str | None = Query(default=None, max_length=60),
    db: Session = Depends(get_db),
    _: None = Depends(require_admin_access),
):
    query = db.query(AuditLog)
    if organization_id is not None:
        query = query.filter(AuditLog.organization_id == organization_id)
    if action:
        query = query.filter(AuditLog.action == action.strip())
    if entity_type:
        query = query.filter(AuditLog.entity_type == entity_type.strip())
    total = query.count()
    entries = (
        query.order_by(AuditLog.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return {"total": total, "logs": [_serialize(e) for e in entries]}
