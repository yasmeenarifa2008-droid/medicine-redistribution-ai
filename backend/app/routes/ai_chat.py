import json
import os
from typing import Literal
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.security import get_current_organization

router = APIRouter(prefix="/api/ai", tags=["AI assistant"])

LANGUAGE_NAMES = {
    "en": "English",
    "hi": "Hindi",
    "te": "Telugu",
    "ur": "Urdu",
    "ta": "Tamil",
}


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=10)
    language: Literal["en", "hi", "te", "ur", "ta"]


class ChatResponse(BaseModel):
    answer: str


class AIStatusResponse(BaseModel):
    configured: bool


def _call_openai(
    prompt: str | list[dict[str, str]],
    instructions: str,
    max_output_tokens: int,
) -> str:
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise HTTPException(
            status_code=503,
            detail="OpenAI is not configured. Add OPENAI_API_KEY to backend/.env and restart the backend.",
        )

    request_body = json.dumps(
        {
            "model": "gpt-4.1-mini",
            "instructions": instructions,
            "input": prompt,
            "max_output_tokens": max_output_tokens,
            "store": False,
        }
    ).encode("utf-8")
    request = Request(
        "https://api.openai.com/v1/responses",
        data=request_body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    try:
        with urlopen(request, timeout=30) as response:
            result = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        if error.code == 401:
            detail = "OpenAI rejected the API key. Check that OPENAI_API_KEY is valid and enabled."
        elif error.code == 429:
            detail = "OpenAI rate or usage limit reached. Check the API project quota and billing."
        else:
            detail = f"OpenAI request failed with HTTP status {error.code}."
        raise HTTPException(
            status_code=502,
            detail=detail,
        ) from error
    except URLError as error:
        raise HTTPException(
            status_code=502,
            detail="Could not connect to OpenAI. Check the backend network connection.",
        ) from error
    except TimeoutError as error:
        raise HTTPException(
            status_code=504,
            detail="OpenAI did not respond before the request timed out.",
        ) from error
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise HTTPException(
            status_code=502,
            detail="OpenAI returned an unreadable response.",
        ) from error

    output = result.get("output") if isinstance(result, dict) else None
    if not isinstance(output, list):
        raise HTTPException(
            status_code=502,
            detail="OpenAI returned an unreadable response.",
        )

    answer_parts = []
    for item in output:
        if not isinstance(item, dict) or item.get("type") != "message":
            continue
        content_items = item.get("content")
        if not isinstance(content_items, list):
            continue
        answer_parts.extend(
            content.get("text", "")
            for content in content_items
            if isinstance(content, dict) and content.get("type") == "output_text"
        )
    answer = "\n".join(answer_parts).strip()
    if not answer:
        raise HTTPException(
            status_code=502,
            detail="OpenAI returned no answer.",
        )
    return answer


@router.get(
    "/status",
    response_model=AIStatusResponse,
    dependencies=[Depends(get_current_organization)],
)
def get_ai_status() -> AIStatusResponse:
    return AIStatusResponse(configured=bool(os.getenv("OPENAI_API_KEY", "").strip()))


@router.post(
    "/chat",
    response_model=ChatResponse,
    dependencies=[Depends(get_current_organization)],
)
def chat_with_openai(payload: ChatRequest) -> ChatResponse:
    language_name = LANGUAGE_NAMES[payload.language]
    answer = _call_openai(
        prompt=[
            {"role": message.role, "content": message.content}
            for message in payload.messages
        ],
        instructions=(
            "You are MedConnect's general medicine-inventory coordination assistant. "
            f"Reply in {language_name}. You receive only the conversation text; you "
            "cannot access MedConnect accounts, inventory, organizations, or databases. "
            "Do not give clinical diagnosis or treatment advice, assess medicine "
            "suitability, approve offers, or claim a transfer occurred. For medical "
            "decisions, direct users to a qualified professional. Do not ask for "
            "passwords, API keys, patient identifiers, or other sensitive information."
        ),
        max_output_tokens=600,
    )
    return ChatResponse(answer=answer)
