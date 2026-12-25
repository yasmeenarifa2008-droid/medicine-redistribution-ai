from __future__ import annotations

# Standardized organization roles
ROLE_PHARMACY = "PHARMACY"
ROLE_HOSPITAL = "HOSPITAL"
ROLE_SPECIALIST = "SPECIALIST"
ROLE_BLOOD_BANK = "BLOOD_BANK"
ROLE_NGO = "NGO"
ROLE_PLATFORM_ADMIN = "PLATFORM_ADMIN"

ORGANIZATION_ROLES = (
    ROLE_PHARMACY,
    ROLE_HOSPITAL,
    ROLE_BLOOD_BANK,
    ROLE_NGO,
)

ALL_ROLES = ORGANIZATION_ROLES + (ROLE_SPECIALIST, ROLE_PLATFORM_ADMIN)

ROLE_LABELS = {
    ROLE_PHARMACY: "Pharmacy",
    ROLE_HOSPITAL: "Hospital",
    ROLE_SPECIALIST: "Specialist",
    ROLE_BLOOD_BANK: "Blood Bank",
    ROLE_NGO: "NGO",
    ROLE_PLATFORM_ADMIN: "Platform Admin",
}

# Verification statuses
VERIFICATION_PENDING = "PENDING"
VERIFICATION_VERIFIED = "VERIFIED"
VERIFICATION_REJECTED = "REJECTED"
VERIFICATION_SUSPENDED = "SUSPENDED"

VERIFICATION_STATUSES = (
    VERIFICATION_PENDING,
    VERIFICATION_VERIFIED,
    VERIFICATION_REJECTED,
    VERIFICATION_SUSPENDED,
)

# Redistribution request / allocation / transfer lifecycle states
STATUS_OPEN = "OPEN"
STATUS_PARTIALLY_ALLOCATED = "PARTIALLY_ALLOCATED"
STATUS_FULLY_ALLOCATED = "FULLY_ALLOCATED"
STATUS_AWAITING_APPROVAL = "AWAITING_APPROVAL"
STATUS_APPROVED = "APPROVED"
STATUS_DISPATCHED = "DISPATCHED"
STATUS_IN_TRANSIT = "IN_TRANSIT"
STATUS_RECEIVED = "RECEIVED"
STATUS_COMPLETED = "COMPLETED"
STATUS_REJECTED = "REJECTED"
STATUS_CANCELLED = "CANCELLED"
STATUS_EXPIRED = "EXPIRED"
STATUS_DISPUTED = "DISPUTED"

ACTIVE_ALLOCATION_STATUSES = (
    STATUS_APPROVED,
    STATUS_DISPATCHED,
    STATUS_IN_TRANSIT,
    STATUS_RECEIVED,
    STATUS_COMPLETED,
    STATUS_DISPUTED,
)

PENDING_OFFER_STATUSES = (STATUS_AWAITING_APPROVAL, "COUNTERED")

INACTIVE_ALLOCATION_STATUSES = (
    STATUS_REJECTED,
    STATUS_CANCELLED,
    STATUS_EXPIRED,
)

# Specialist coordination request lifecycle states
SPEC_OPEN = "OPEN"
SPEC_MATCHES_FOUND = "MATCHES_FOUND"
SPEC_AWAITING_RESPONSE = "AWAITING_SPECIALIST_RESPONSE"
SPEC_ACCEPTED = "ACCEPTED"
SPEC_DECLINED = "DECLINED"
SPEC_AWAITING_HOSPITAL_CONFIRMATION = "AWAITING_HOSPITAL_CONFIRMATION"
SPEC_ENGAGEMENT_CONFIRMED = "ENGAGEMENT_CONFIRMED"
SPEC_IN_PROGRESS = "IN_PROGRESS"
SPEC_COMPLETED = "COMPLETED"
SPEC_CANCELLED = "CANCELLED"
SPEC_EXPIRED = "EXPIRED"

SPECIALIST_LIFECYCLE_STATUSES = (
    SPEC_OPEN,
    SPEC_MATCHES_FOUND,
    SPEC_AWAITING_RESPONSE,
    SPEC_ACCEPTED,
    SPEC_DECLINED,
    SPEC_AWAITING_HOSPITAL_CONFIRMATION,
    SPEC_ENGAGEMENT_CONFIRMED,
    SPEC_IN_PROGRESS,
    SPEC_COMPLETED,
    SPEC_CANCELLED,
    SPEC_EXPIRED,
)

# Blood groups & components
BLOOD_GROUPS = ("A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-")
BLOOD_COMPONENTS = (
    "WHOLE_BLOOD",
    "PACKED_RED_CELLS",
    "FRESH_FROZEN_PLASMA",
    "PLATELETS",
    "CRYOPRECIPITATE",
)

URGENCY_LEVELS = ("LOW", "NORMAL", "HIGH", "CRITICAL")

# Supported UI & chatbot languages (must match actual translations)
SUPPORTED_LANGUAGES = (
    {"code": "en", "name": "English", "native_name": "English", "speech_code": "en-IN", "dir": "ltr"},
    {"code": "te", "name": "Telugu", "native_name": "తెలుగు", "speech_code": "te-IN", "dir": "ltr"},
    {"code": "hi", "name": "Hindi", "native_name": "हिन्दी", "speech_code": "hi-IN", "dir": "ltr"},
    {"code": "ta", "name": "Tamil", "native_name": "தமிழ்", "speech_code": "ta-IN", "dir": "ltr"},
    {"code": "kn", "name": "Kannada", "native_name": "ಕನ್ನಡ", "speech_code": "kn-IN", "dir": "ltr"},
    {"code": "ml", "name": "Malayalam", "native_name": "മലയാളം", "speech_code": "ml-IN", "dir": "ltr"},
    {"code": "bn", "name": "Bengali", "native_name": "বাংলা", "speech_code": "bn-IN", "dir": "ltr"},
    {"code": "mr", "name": "Marathi", "native_name": "मराठी", "speech_code": "mr-IN", "dir": "ltr"},
    {"code": "ur", "name": "Urdu", "native_name": "اردو", "speech_code": "ur-PK", "dir": "rtl"},
)

SUPPORTED_LANGUAGE_CODES = tuple(item["code"] for item in SUPPORTED_LANGUAGES)
LANGUAGE_NAMES = {item["code"]: item["name"] for item in SUPPORTED_LANGUAGES}


def normalize_role(raw_role: str | None = None, raw_org_type: str | None = None) -> str:
    """Map standardized or legacy organization_type strings to a canonical role."""
    for candidate in (raw_role, raw_org_type):
        if not candidate:
            continue
        cleaned = " ".join(str(candidate).strip().upper().replace("-", "_").split())
        if cleaned in ORGANIZATION_ROLES:
            return cleaned
        compact = cleaned.replace(" ", "_")
        if compact in ORGANIZATION_ROLES:
            return compact
        if "BLOOD" in cleaned:
            return ROLE_BLOOD_BANK
        if "NGO" in cleaned or "CHARITY" in cleaned or "FOUNDATION" in cleaned:
            return ROLE_NGO
        if "PHARM" in cleaned and "HOSPITAL" not in cleaned:
            return ROLE_PHARMACY
        if "HOSPITAL" in cleaned or "CLINIC" in cleaned or "HEALTH" in cleaned:
            return ROLE_HOSPITAL
    return ROLE_PHARMACY


def normalize_language(language: str | None) -> str:
    if not language:
        return "en"
    cleaned = str(language).strip().lower()
    return cleaned if cleaned in SUPPORTED_LANGUAGE_CODES else "en"
