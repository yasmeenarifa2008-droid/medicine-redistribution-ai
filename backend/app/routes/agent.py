from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.ai.agent_engine import (
    generate_organization_recommendations,
    get_platform_metrics,
)
from app.database import get_db
from app.models.agent import AgentActivityLog
from app.models.organization import Organization
from app.security import get_current_organization

router = APIRouter(prefix="/api/agent", tags=["AI Agent Recommendations & Metrics"])


@router.get("/recommendations")
def get_recommendations(
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    return generate_organization_recommendations(db, organization, log_activity=False)


@router.post("/recommendations/refresh")
def refresh_recommendations(
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    return generate_organization_recommendations(db, organization, log_activity=True)


@router.get("/metrics")
def get_metrics(
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    return get_platform_metrics(db, organization)


@router.get("/activity")
def get_agent_activity(
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    rows = (
        db.query(AgentActivityLog)
        .filter(AgentActivityLog.organization_id == organization.id)
        .order_by(AgentActivityLog.id.desc())
        .limit(50)
        .all()
    )
    return {
        "total": len(rows),
        "logs": [
            {
                "id": l.id,
                "action_type": l.action_type,
                "explanation": l.explanation,
                "human_approved": bool(l.human_approved),
                "created_at": l.created_at,
            }
            for l in rows
        ],
    }
