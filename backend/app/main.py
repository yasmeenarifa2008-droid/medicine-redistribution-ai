import os
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

load_dotenv()

from app.database import Base, IS_SQLITE, engine  # noqa: E402
from app.admin_bootstrap import bootstrap_admin_user  # noqa: E402
from app.migrations import (  # noqa: E402
    migrate_legacy_organizations,
    migrate_medicine_offer_quantity,
    migrate_medicine_reserved_quantity,
    migrate_open_redistribution_requests,
    migrate_organization_auth_columns,
    migrate_organization_coordinates,
    migrate_phase1_admin_users,
    migrate_phase1_medicine_batches,
    migrate_phase1_organization_profile,
    migrate_phase2_redistribution_extensions,
)

# Import all database models before create_all
from app.models.admin import AdminSession, AdminUser  # noqa: E402, F401
from app.models.agent import AgentActivityLog  # noqa: E402, F401
from app.models.audit_log import AuditLog  # noqa: E402, F401
from app.models.auth_session import AuthSession  # noqa: E402, F401
from app.models.communication import (  # noqa: E402, F401
    Notification,
    OrganizationConversation,
    OrganizationMessage,
    RequestMessage,
)
from app.models.consumption import ConsumptionRecord  # noqa: E402, F401
from app.models.coordination import (  # noqa: E402, F401
    BloodAvailability,
    BloodRequest,
    BloodRequestResponse,
    NgoAssistanceMessage,
    NgoAssistanceRequest,
    NgoAssistanceResponse,
    NgoCamp,
)
from app.models.imports import ImportErrorRecord, ImportJob, MedicineCatalogue  # noqa: E402, F401
from app.models.medicine import MedicineBatch  # noqa: E402, F401
from app.models.organization import Organization  # noqa: E402, F401
from app.models.organization_certificate import OrganizationCertificate  # noqa: E402, F401
from app.models.oxygen import (  # noqa: E402, F401
    OxygenAvailability,
    OxygenMessage,
    OxygenOffer,
    OxygenRequest,
    OxygenTransfer,
)
from app.models.redistribution import RedistributionRequest, Transfer  # noqa: E402, F401
from app.models.redistribution_v2 import (  # noqa: E402, F401
    Allocation,
    StockMovement,
    SurplusOffer,
    TransferReceipt,
)
from app.models.specialist import (  # noqa: E402, F401
    SpecialistEngagementLog,
    SpecialistProfile,
    SpecialistRequest,
    SpecialistResponse,
    SpecialistSession,
)

from app.routes.agent import router as agent_router  # noqa: E402
from app.routes.ai_chat import router as ai_chat_router  # noqa: E402
from app.routes.audit import admin_audit_router, router as audit_router  # noqa: E402
from app.routes.auth import admin_router, router as auth_router  # noqa: E402
from app.routes.blood_bank import router as blood_bank_router  # noqa: E402
from app.routes.consumption import router as consumption_router  # noqa: E402
from app.routes.expiry import router as expiry_router  # noqa: E402
from app.routes.forecast import router as forecast_router  # noqa: E402
from app.routes.imports import router as imports_router  # noqa: E402
from app.routes.inventory import router as inventory_router  # noqa: E402
from app.routes.messages import router as messages_router  # noqa: E402
from app.routes.ngo import router as ngo_router  # noqa: E402
from app.routes.notifications import router as notifications_router  # noqa: E402
from app.routes.organization_profile import (  # noqa: E402
    router as organization_profile_router,
)
from app.routes.organizations import router as organizations_router  # noqa: E402
from app.routes.oxygen import router as oxygen_router  # noqa: E402
from app.routes.redistribution import (  # noqa: E402
    admin_router as admin_redistribution_router,
    router as redistribution_router,
)
from app.routes.redistribution_v2 import router as redistribution_v2_router  # noqa: E402
from app.routes.specialists import (  # noqa: E402
    admin_specialists_router,
    router as specialists_router,
)

if IS_SQLITE:
    migrate_legacy_organizations(engine)
    migrate_organization_auth_columns(engine)
    migrate_organization_coordinates(engine)
    migrate_phase1_organization_profile(engine)
    migrate_phase1_admin_users(engine)
    migrate_medicine_offer_quantity(engine)
    migrate_medicine_reserved_quantity(engine)
    migrate_phase1_medicine_batches(engine)
    migrate_open_redistribution_requests(engine)
    migrate_phase2_redistribution_extensions(engine)
    Base.metadata.create_all(bind=engine)
elif os.getenv("AUTO_CREATE_TABLES", "false").strip().lower() == "true":
    Base.metadata.create_all(bind=engine)


def _is_production() -> bool:
    return os.getenv("ENV", "development").strip().lower() == "production"


def _enable_api_docs() -> bool:
    raw = os.getenv("ENABLE_API_DOCS")
    if raw is not None:
        return raw.strip().lower() == "true"
    return not _is_production()


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    bootstrap_admin_user()
    yield


def _parse_cors_origins() -> list[str]:
    raw = os.getenv(
        "CORS_ORIGINS",
        "" if _is_production() else "http://localhost:5173,http://127.0.0.1:5173",
    )
    origins = [origin.strip().rstrip("/") for origin in raw.split(",") if origin.strip()]
    if _is_production():
        # Never allow wildcard origins in production!
        origins = [o for o in origins if o != "*"]
    return origins or ([] if _is_production() else ["http://localhost:5173", "http://127.0.0.1:5173"])


_docs_enabled = _enable_api_docs()
app = FastAPI(
    title="MedConnect",
    description=(
        "Multi-organization healthcare resource coordination platform"
    ),
    version="1.1.0",
    docs_url="/docs" if _docs_enabled else None,
    redoc_url="/redoc" if _docs_enabled else None,
    openapi_url="/openapi.json" if _docs_enabled else None,
    lifespan=_lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_parse_cors_origins(),
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Admin-Key"],
)


@app.middleware("http")
async def add_security_headers(request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(self), geolocation=()")
    enable_hsts = os.getenv("ENABLE_HSTS", "false").strip().lower() == "true" or _is_production()
    if enable_hsts:
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response


@app.get("/")
def home():
    return {
        "message": "MedConnect API is running!",
        "status": "success",
        "version": "1.1.0",
    }


@app.get("/health")
def health_check():
    return {"status": "healthy"}


app.include_router(inventory_router)
app.include_router(consumption_router)
app.include_router(expiry_router)
app.include_router(organizations_router)
app.include_router(auth_router)
app.include_router(admin_router)
app.include_router(organization_profile_router)
app.include_router(audit_router)
app.include_router(admin_audit_router)
app.include_router(forecast_router)
app.include_router(ai_chat_router)
app.include_router(redistribution_router)
app.include_router(redistribution_v2_router)
app.include_router(messages_router)
app.include_router(notifications_router)
app.include_router(blood_bank_router)
app.include_router(oxygen_router)
app.include_router(ngo_router)
app.include_router(specialists_router)
app.include_router(admin_specialists_router)
app.include_router(imports_router)
app.include_router(agent_router)
app.include_router(admin_redistribution_router)
