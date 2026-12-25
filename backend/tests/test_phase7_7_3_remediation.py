"""Phase 7.7.3 Free-Only Render Remediation Verification Tests.

Covers:
  - ENABLE_API_DOCS gating (development enabled, production disabled by default, explicit override)
  - Admin bootstrap disabled in production by default, validation errors, explicit PLATFORM_ADMIN
    role, and preservation of existing admin password hashes
  - Removed certificate upload/download endpoints return 404 on the main FastAPI app
  - Missing Gemini key message uses environment-agnostic wording
"""
import importlib
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.admin_bootstrap as bootstrap_mod
import app.main as main_mod
from app.database import Base
from app.models.admin import AdminUser
from app.security import hash_password, verify_password


class Phase773RemediationTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=self.engine)
        self.Session = sessionmaker(bind=self.engine)

    def tearDown(self):
        Base.metadata.drop_all(bind=self.engine)
        self.engine.dispose()

    def test_api_docs_gating_policy(self):
        with patch.dict(os.environ, {"ENV": "development"}, clear=False):
            os.environ.pop("ENABLE_API_DOCS", None)
            self.assertTrue(main_mod._enable_api_docs())

        with patch.dict(os.environ, {"ENV": "production"}, clear=False):
            os.environ.pop("ENABLE_API_DOCS", None)
            self.assertFalse(main_mod._enable_api_docs())

        with patch.dict(os.environ, {"ENV": "production", "ENABLE_API_DOCS": "true"}, clear=False):
            self.assertTrue(main_mod._enable_api_docs())

        with patch.dict(os.environ, {"ENV": "development", "ENABLE_API_DOCS": "false"}, clear=False):
            self.assertFalse(main_mod._enable_api_docs())

        # Verify actual routes are disabled when reloaded in production mode (no DB writes)
        with patch.dict(os.environ, {"ENV": "production", "ENABLE_API_DOCS": "false", "AUTO_CREATE_TABLES": "false"}, clear=False):
            with patch("app.admin_bootstrap.bootstrap_admin_user", return_value=False):
                reloaded = importlib.reload(main_mod)
                client = TestClient(reloaded.app)
                self.assertEqual(client.get("/docs").status_code, 404)
                self.assertEqual(client.get("/redoc").status_code, 404)
                self.assertEqual(client.get("/openapi.json").status_code, 404)
                self.assertEqual(client.get("/health").status_code, 200)
                client.close()
        importlib.reload(main_mod)

    def test_certificate_endpoints_removed_from_main_app(self):
        client = TestClient(main_mod.app)
        self.assertEqual(
            client.post("/api/organization-profile/certificates?filename=a.pdf").status_code,
            404,
        )
        self.assertEqual(
            client.get("/api/admin/organizations/1/certificates/1").status_code,
            404,
        )
        client.close()

    def test_admin_bootstrap_disabled_by_default_in_production(self):
        with patch.dict(
            os.environ,
            {
                "ENV": "production",
                "ADMIN_EMAIL": "prod@example.test",
                "ADMIN_PASSWORD": "VeryLongPassword123!",
            },
            clear=False,
        ):
            os.environ.pop("RUN_ADMIN_BOOTSTRAP", None)
            with patch.object(bootstrap_mod, "SessionLocal", self.Session):
                self.assertFalse(bootstrap_mod.bootstrap_admin_user())
        with self.Session() as db:
            self.assertEqual(db.query(AdminUser).count(), 0)

    def test_admin_bootstrap_validates_and_preserves_existing_admin(self):
        with patch.dict(
            os.environ,
            {"RUN_ADMIN_BOOTSTRAP": "true", "ADMIN_EMAIL": "bad-email", "ADMIN_PASSWORD": "VeryLongPassword123!"},
            clear=False,
        ):
            with self.assertRaises(RuntimeError):
                bootstrap_mod.bootstrap_admin_user()

        with patch.dict(
            os.environ,
            {"RUN_ADMIN_BOOTSTRAP": "true", "ADMIN_EMAIL": "ok@example.test", "ADMIN_PASSWORD": "short"},
            clear=False,
        ):
            with self.assertRaises(RuntimeError):
                bootstrap_mod.bootstrap_admin_user()

        with patch.dict(
            os.environ,
            {
                "RUN_ADMIN_BOOTSTRAP": "true",
                "ADMIN_EMAIL": "initial@example.test",
                "ADMIN_PASSWORD": "InitialStrongPassword123!",
                "ADMIN_DISPLAY_NAME": "Initial Admin",
            },
            clear=False,
        ):
            with patch.object(bootstrap_mod, "SessionLocal", self.Session):
                self.assertTrue(bootstrap_mod.bootstrap_admin_user())
                with self.Session() as db:
                    admin = db.query(AdminUser).filter_by(email="initial@example.test").one()
                    self.assertEqual(admin.role, "PLATFORM_ADMIN")
                    self.assertTrue(verify_password("InitialStrongPassword123!", admin.password_hash))

        # Running again with a DIFFERENT password MUST NOT overwrite the existing admin!
        with patch.dict(
            os.environ,
            {
                "RUN_ADMIN_BOOTSTRAP": "true",
                "ADMIN_EMAIL": "initial@example.test",
                "ADMIN_PASSWORD": "AttemptedOverwritePassword999!",
            },
            clear=False,
        ):
            with patch.object(bootstrap_mod, "SessionLocal", self.Session):
                self.assertFalse(bootstrap_mod.bootstrap_admin_user())
                with self.Session() as db:
                    admin = db.query(AdminUser).filter_by(email="initial@example.test").one()
                    self.assertTrue(verify_password("InitialStrongPassword123!", admin.password_hash))
                    self.assertFalse(verify_password("AttemptedOverwritePassword999!", admin.password_hash))

    def test_ai_missing_key_message_mentions_server_environment(self):
        from app.ai.providers import build_rule_based_fallback

        msg = build_rule_based_fallback("help", "en")
        self.assertIn("server environment", msg)
        self.assertIn("Render Dashboard", msg)


if __name__ == "__main__":
    unittest.main()
