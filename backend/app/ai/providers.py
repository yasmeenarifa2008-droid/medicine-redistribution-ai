from __future__ import annotations

import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from fastapi import HTTPException

from app.constants import LANGUAGE_NAMES

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"


def get_gemini_config() -> tuple[str, str]:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    model = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
    return api_key, model


def is_gemini_configured() -> bool:
    api_key, _ = get_gemini_config()
    return bool(api_key)


ROLE_GUIDANCE = {
    "PHARMACY": (
        "The signed-in user is a PHARMACY account. Focus on medicine inventory, expiry alerts, "
        "demand forecasting, bulk CSV/XLSX imports, multi-pharmacy partial fulfilment "
        "(offer -> accept & atomically reserve -> dispatch -> recipient receipt confirmation), "
        "and stock movements."
    ),
    "HOSPITAL": (
        "The signed-in user is a HOSPITAL account. Focus on nearby verified blood-bank discovery, "
        "emergency blood requests, hospital-to-hospital medical oxygen cylinder coordination "
        "(create oxygen request, publish availability, exact/partial matches, offers, atomic "
        "reservation, dispatch & receipt tracking), and emergency specialist coordination "
        "(do not mix pharmacy stock management into hospital workflows). "
        "Never invent oxygen cylinder quantities, prescribe clinical oxygen flow rates, "
        "determine cylinder valve/medical compatibility, or give unsafe handling instructions."
    ),
    "BLOOD_BANK": (
        "The signed-in user is a BLOOD_BANK account. Focus on publishing/updating/removing "
        "confirmed blood availability with freshness timestamps and responding to emergency "
        "hospital blood requests (never determine blood compatibility or authorize transfusions)."
    ),
    "NGO": (
        "The signed-in user is an NGO account. Focus on community assistance requests, "
        "donation camps, collaboration with verified organizations, community blood requirements, "
        "and submitting unverified leads (NGOs cannot publish confirmed blood-bank inventory)."
    ),
    "SPECIALIST": (
        "The signed-in user is an individual SPECIALIST account. Focus on credential verification, "
        "hospital affiliation, availability management, responding to emergency hospital requests, "
        "and fee-proposal / payment-status tracking."
    ),
}


def build_system_instruction(language_code: str, role: str | None = None) -> str:
    language_name = LANGUAGE_NAMES.get(language_code, "English")
    role_note = ROLE_GUIDANCE.get((role or "").upper(), "")
    return (
        "You are MedConnect's multi-organization healthcare resource coordination assistant. "
        f"Reply in {language_name}. "
        f"{role_note} "
        "You receive only the conversation text; you cannot directly read private accounts, "
        "live inventory quantities, patient records, or databases, and you must NEVER invent "
        "live stock counts, blood availability, or private organization details. "
        "You cannot approve transfers, authorize blood release, or assign specialists. "
        "Safety rules: Never diagnose illnesses, prescribe medicines, recommend clinical "
        "treatments, determine blood compatibility, or replace qualified healthcare professionals. "
        "Never ask for passwords, API keys, or patient identifiers."
    )


def call_gemini(
    messages: list[dict[str, str]],
    language_code: str,
    role: str | None = None,
    timeout_seconds: int = 30,
    max_output_tokens: int = 600,
) -> tuple[str, str]:
    """Call Google Gemini generateContent API using x-goog-api-key header (key never in URL)."""
    api_key, model = get_gemini_config()
    if not api_key:
        raise HTTPException(
            status_code=503,
            detail="Gemini API is not configured on this server. Set GEMINI_API_KEY in the server environment (e.g., Render Dashboard or local backend/.env) and restart.",
        )

    contents = [
        {
            "role": "model" if msg["role"] == "assistant" else "user",
            "parts": [{"text": msg["content"]}],
        }
        for msg in messages
    ]

    payload = json.dumps(
        {
            "system_instruction": {
                "parts": [{"text": build_system_instruction(language_code, role=role)}],
            },
            "contents": contents,
            "generationConfig": {
                "maxOutputTokens": max_output_tokens,
                "temperature": 0.4,
            },
        }
    ).encode("utf-8")

    # API key passed strictly in header, never query string, so it cannot leak into URL logs.
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    request = Request(
        url,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        },
        method="POST",
    )

    try:
        with urlopen(request, timeout=timeout_seconds) as response:
            result = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        if error.code in (400, 401, 403):
            detail = "Gemini API rejected the request or API key. Verify GEMINI_API_KEY and GEMINI_MODEL."
        elif error.code == 404:
            detail = (
                f"Configured Gemini model '{model}' was not found or is unavailable. "
                "Verify GEMINI_MODEL in backend/.env and restart the backend server."
            )
        elif error.code == 429:
            detail = "Gemini API rate or quota limit reached. Try again later or check your quota."
        else:
            detail = f"Gemini API request failed with HTTP status {error.code}."
        raise HTTPException(status_code=502, detail=detail) from error
    except URLError as error:
        raise HTTPException(
            status_code=502,
            detail="Could not connect to Gemini API. Check the backend network connection.",
        ) from error
    except TimeoutError as error:
        raise HTTPException(
            status_code=504,
            detail="Gemini API did not respond before the request timed out.",
        ) from error
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise HTTPException(
            status_code=502,
            detail="Gemini API returned an unreadable response.",
        ) from error

    candidates = result.get("candidates") if isinstance(result, dict) else None
    if not isinstance(candidates, list) or not candidates:
        raise HTTPException(status_code=502, detail="Gemini API returned no answer candidates.")

    parts = candidates[0].get("content", {}).get("parts", [])
    answer = "\n".join(
        part.get("text", "") for part in parts if isinstance(part, dict) and part.get("text")
    ).strip()
    if not answer:
        raise HTTPException(status_code=502, detail="Gemini API returned an empty response.")
    return answer, model


def build_rule_based_fallback(user_message: str, language_code: str) -> str:
    """Deterministic safe fallback help when GEMINI_API_KEY is not configured or unavailable."""
    text = user_message.lower()
    lang_label = LANGUAGE_NAMES.get(language_code, "English")
    prefix = f"[Rule-based offline help — Gemini API is not configured; reply language target: {lang_label}]\n\n"

    if any(k in text for k in ("diagnos", "prescrib", "dosage", "dose", "treat", "symptom")):
        return (
            prefix
            + "MedConnect cannot diagnose conditions, prescribe medicines, or recommend treatments. "
            "Please consult a qualified medical professional or emergency service."
        )
    if any(k in text for k in ("blood", "transfus", "compatib")):
        return (
            prefix
            + "To coordinate blood availability, open Blood Bank or Hospital Coordination from the sidebar. "
            "Check each record's freshness badge (LIVE / RECENTLY_UPDATED / STALE / SYNTHETIC_DEMO). "
            "MedConnect never determines blood compatibility or authorizes transfusions."
        )
    if any(k in text for k in ("specialist", "doctor", "surgeon", "emergency")):
        return (
            prefix
            + "Hospitals can post emergency specialist requests and search verified specialists under "
            "Hospital Coordination. Individual doctors sign in via the Specialist Portal (/specialist). "
            "All engagements require hospital confirmation and verified credentials."
        )
    if any(k in text for k in ("offer", "request", "partial", "redistrib", "transfer", "dispatch", "receipt")):
        return (
            prefix
            + "Pharmacy redistribution flow:\n"
            "1. Open Redistribution → '+ Publish Requirement' to request a quantity (e.g., 50 units).\n"
            "2. Other verified pharmacies offer full or partial quantities (e.g., 30 units).\n"
            "3. Accept the offer to atomically reserve stock; remaining outstanding quantity updates (e.g., 20).\n"
            "4. Sender records dispatch; recipient confirms actual received units (supporting partial/damaged/missing reports)."
        )
    if any(k in text for k in ("csv", "xlsx", "excel", "import", "bulk")):
        return (
            prefix
            + "Open Inventory → Import to upload CSV or XLSX inventory files. "
            "Preview rows, map column names, review validation errors, and download failed-row error reports."
        )
    if any(k in text for k in ("language", "telugu", "hindi", "tamil", "urdu", "kannada", "malayalam", "bengali", "marathi")):
        return (
            prefix
            + "You can change your language anytime from the navbar language selector or Organization Profile. "
            "Supported languages: English, Telugu, Hindi, Tamil, Kannada, Malayalam, Bengali, Marathi, and Urdu (RTL)."
        )
    return (
        prefix
        + "I can help you navigate MedConnect:\n"
        "• Redistribution (partial fulfilment, offers, dispatch & receipt confirmation)\n"
        "• Inventory & bulk CSV/XLSX imports\n"
        "• Hospital & Blood-Bank coordination\n"
        "• Emergency Specialist coordination (/specialist)\n"
        "• NGO camps & Organization profiles\n"
        "Configure GEMINI_API_KEY in the server environment (Render Dashboard or local backend/.env) to enable full multilingual Gemini AI responses."
    )
