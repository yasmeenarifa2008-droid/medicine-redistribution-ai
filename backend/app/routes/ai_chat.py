import os
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.ai.providers import (
    build_rule_based_fallback,
    call_gemini,
    get_gemini_config,
    is_gemini_configured,
)
from app.ai.rate_limit import SlidingWindowRateLimiter
from app.constants import SUPPORTED_LANGUAGE_CODES
from app.database import get_db
from app.models.organization import Organization
from app.security import get_current_organization
from app.services.audit_service import record_audit_event

router = APIRouter(prefix="/api/ai", tags=["AI assistant"])

_rate_limiter = SlidingWindowRateLimiter(
    max_requests=int(os.getenv("AI_RATE_LIMIT_PER_MINUTE", "20")),
    window_seconds=60,
)

LanguageLiteral = Literal["en", "te", "hi", "ta", "kn", "ml", "bn", "mr", "ur"]


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=10)
    language: LanguageLiteral = "en"
    allow_fallback: bool = True


class ChatResponse(BaseModel):
    answer: str
    provider: str
    model: str | None = None
    fallback: bool = False


class AIStatusResponse(BaseModel):
    configured: bool
    provider: str
    model: str
    fallback_available: bool = True
    supported_languages: list[str]


@router.get(
    "/status",
    response_model=AIStatusResponse,
    dependencies=[Depends(get_current_organization)],
)
def get_ai_status() -> AIStatusResponse:
    configured = is_gemini_configured()
    _, model = get_gemini_config()
    return AIStatusResponse(
        configured=configured,
        provider="gemini" if configured else "rule_based_fallback",
        model=model,
        fallback_available=True,
        supported_languages=list(SUPPORTED_LANGUAGE_CODES),
    )


@router.post("/chat", response_model=ChatResponse)
def chat_with_gemini(
    payload: ChatRequest,
    organization: Organization = Depends(get_current_organization),
    db: Session = Depends(get_db),
) -> ChatResponse:
    limit = int(os.getenv("AI_RATE_LIMIT_PER_MINUTE", "20"))
    allowed, retry_after = _rate_limiter.allow(f"org:{organization.id}", max_requests=limit)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail=f"Rate limit exceeded. Retry in {retry_after} seconds.",
            headers={"Retry-After": str(retry_after)},
        )

    last_user_msg = next(
        (m.content for m in reversed(payload.messages) if m.role == "user"),
        payload.messages[-1].content,
    )

    if not is_gemini_configured():
        if not payload.allow_fallback:
            raise HTTPException(
                status_code=503,
                detail="Gemini API is not configured on this server. Set GEMINI_API_KEY in the server environment (e.g., Render Dashboard or local backend/.env) and restart.",
            )
        answer = build_rule_based_fallback(last_user_msg, payload.language)
        record_audit_event(
            db,
            action="AI_CHAT_FALLBACK",
            entity_type="ai_chat",
            organization_id=organization.id,
            actor_type="ORGANIZATION",
            actor_id=organization.id,
            summary=f"Rule-based fallback chat (lang={payload.language}, turns={len(payload.messages)})",
            commit=True,
        )
        return ChatResponse(
            answer=answer,
            provider="rule_based_fallback",
            model=None,
            fallback=True,
        )

    try:
        answer, model = call_gemini(
            messages=[{"role": m.role, "content": m.content} for m in payload.messages],
            language_code=payload.language,
            role=getattr(organization, "role", None),
        )
        record_audit_event(
            db,
            action="AI_CHAT_GEMINI",
            entity_type="ai_chat",
            organization_id=organization.id,
            actor_type="ORGANIZATION",
            actor_id=organization.id,
            summary=f"Gemini chat completed (model={model}, lang={payload.language}, turns={len(payload.messages)})",
            commit=True,
        )
        return ChatResponse(
            answer=answer,
            provider="gemini",
            model=model,
            fallback=False,
        )
    except HTTPException:
        raise
