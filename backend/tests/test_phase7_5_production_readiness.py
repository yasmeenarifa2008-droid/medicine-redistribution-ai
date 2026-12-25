"""Phase 7.5 Production Readiness Tests:
- Pure read-only GET /api/agent/recommendations (no DB mutation!)
- Explicit POST /api/agent/recommendations/refresh (logs AgentActivityLog)
- Minimal /health response + HTTP security headers
- Production CORS wildcard stripping
- HSTS gating (off locally unless ENABLE_HSTS=true / ENV=production)
"""
import os
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.main as main_mod
import app.models.audit_log  # noqa: F401
import app.models.communication  # noqa: F401
import app.models.coordination  # noqa: F401
import app.models.imports  # noqa: F401
import app.models.medicine  # noqa: F401
import app.models.oxygen  # noqa: F401
import app.models.redistribution  # noqa: F401
import app.models.redistribution_v2  # noqa: F401
import app.models.specialist  # noqa: F401
from app.database import Base, get_db
from app.models.agent import AgentActivityLog
from app.models.organization import Organization
from app.routes.agent import router as agent_router
from app.security import get_current_organization


class Phase75ProductionReadinessTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=self.engine)
        self.Session = sessionmaker(bind=self.engine)
        with self.Session() as db:
            org = Organization(
                name="Readiness Pharmacy",
                organization_type="PHARMACY",
                role="PHARMACY",
                location="Test City",
                is_verified=True,
                is_active=True,
            )
            db.add(org)
            db.commit()
            db.refresh(org)
            self.org_id = org.id

        app = FastAPI()
        app.include_router(agent_router)

        def override_db():
            db = self.Session()
            try:
                yield db
            finally:
                db.close()

        def override_org():
            with self.Session() as db:
                return db.query(Organization).filter_by(id=self.org_id).first()

        app.dependency_overrides[get_db] = override_db
        app.dependency_overrides[get_current_organization] = override_org
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()
        Base.metadata.drop_all(bind=self.engine)
        self.engine.dispose()

    def test_get_recommendations_has_zero_side_effects(self):
        r = self.client.get("/api/agent/recommendations")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertFalse(r.json()["autonomous_action_taken"])
        with self.Session() as db:
            self.assertEqual(db.query(AgentActivityLog).count(), 0)

    def test_post_recommendations_refresh_logs_activity(self):
        r = self.client.post("/api/agent/recommendations/refresh")
        self.assertEqual(r.status_code, 200, r.text)
        with self.Session() as db:
            self.assertEqual(db.query(AgentActivityLog).count(), 1)

    def test_health_minimal_and_security_headers(self):
        client = TestClient(main_mod.app)
        with patch.dict(os.environ, {"ENV": "development", "ENABLE_HSTS": "false"}, clear=False):
            r = client.get("/health")
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.json(), {"status": "healthy"})
            self.assertEqual(r.headers.get("X-Content-Type-Options"), "nosniff")
            self.assertEqual(r.headers.get("X-Frame-Options"), "DENY")
            self.assertEqual(r.headers.get("Referrer-Policy"), "strict-origin-when-cross-origin")
            self.assertIsNone(r.headers.get("Strict-Transport-Security"))

        with patch.dict(os.environ, {"ENV": "production"}, clear=False):
            r_prod = client.get("/health")
            self.assertIn("max-age=31536000", r_prod.headers.get("Strict-Transport-Security", ""))

    def test_production_cors_strips_wildcard(self):
        with patch.dict(os.environ, {"ENV": "production", "CORS_ORIGINS": "*, https://app.example.vercel.app/"}, clear=False):
            origins = main_mod._parse_cors_origins()
            self.assertEqual(origins, ["https://app.example.vercel.app"])
        with patch.dict(os.environ, {"ENV": "production", "CORS_ORIGINS": "*"}, clear=False):
            self.assertEqual(main_mod._parse_cors_origins(), [])


if __name__ == "__main__":
    unittest.main()
