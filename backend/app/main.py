
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv

from app.database import Base, engine
from app.admin_bootstrap import bootstrap_admin_user
from app.migrations import (
    migrate_medicine_offer_quantity,
    migrate_medicine_reserved_quantity,
    migrate_legacy_organizations,
    migrate_open_redistribution_requests,
    migrate_organization_auth_columns,
    migrate_organization_coordinates,
)

# Import all database models before create_all
from app.models.auth_session import AuthSession
from app.models.admin import AdminSession, AdminUser
from app.models.medicine import MedicineBatch
from app.models.organization import Organization
from app.models.organization_certificate import OrganizationCertificate
from app.models.consumption import ConsumptionRecord
from app.models.redistribution import (
    RedistributionRequest,
    Transfer
)

from app.routes.inventory import router as inventory_router
from app.routes.consumption import router as consumption_router
from app.routes.expiry import router as expiry_router
from app.routes.organizations import router as organizations_router
from app.routes.auth import admin_router, router as auth_router
from app.routes.organization_profile import (
    admin_documents_router,
    router as organization_profile_router,
)
from app.routes.forecast import router as forecast_router
from app.routes.ai_chat import router as ai_chat_router
from app.routes.redistribution import (
    admin_router as admin_redistribution_router,
    router as redistribution_router
)

load_dotenv()

migrate_legacy_organizations(engine)
migrate_organization_auth_columns(engine)
migrate_organization_coordinates(engine)
migrate_medicine_offer_quantity(engine)
migrate_medicine_reserved_quantity(engine)
migrate_open_redistribution_requests(engine)
Base.metadata.create_all(bind=engine)
bootstrap_admin_user()


app = FastAPI(
    title="MedConnect",
    description=(
        "Medicine inventory, forecasting and responsible redistribution "
        "coordination prototype"
    ),
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173"
    ],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["Authorization", "Content-Type", "X-Admin-Key"]
)


@app.get("/")
def home():
    return {
        "message": "MedConnect API is running!",
        "status": "success"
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
app.include_router(admin_documents_router)
app.include_router(forecast_router)
app.include_router(ai_chat_router)
app.include_router(redistribution_router)
app.include_router(admin_redistribution_router)
