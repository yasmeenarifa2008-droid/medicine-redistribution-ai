import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.models.auth_session import AuthSession
from app.models.organization import Organization
from app.routes.auth import admin_router, router as auth_router
from app.security import verify_password


class OrganizationAuthRouteTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool
        )
        Base.metadata.create_all(bind=self.engine)
        self.session_factory = sessionmaker(bind=self.engine)

        app = FastAPI()
        app.include_router(auth_router)
        app.include_router(admin_router)

        def override_get_db():
            db = self.session_factory()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()
        Base.metadata.drop_all(bind=self.engine)
        self.engine.dispose()

    def test_new_registration_can_sign_in_before_admin_verification(self):
        password = "test-password-123"
        registration = {
            "organization_name": "New Clinic",
            "organization_type": "Hospital",
            "email": "new-clinic@example.test",
            "contact": "555-0101",
            "address": "Central",
            "password": password
        }

        created = self.client.post(
            "/api/auth/register",
            json=registration
        )
        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.json()["status"], "active")
        self.assertEqual(created.json()["verification_status"], "pending")

        db = self.session_factory()
        organization = db.query(Organization).filter_by(
            contact_email=registration["email"]
        ).one()
        self.assertFalse(organization.is_verified)
        self.assertNotEqual(organization.password_hash, password)
        self.assertTrue(verify_password(password, organization.password_hash))
        db.close()

        login = self.client.post(
            "/api/auth/login",
            json={
                "email": registration["email"].upper(),
                "password": password
            }
        )
        self.assertEqual(login.status_code, 200, login.text)
        self.assertFalse(login.json()["organization"]["is_verified"])

        token = login.json()["access_token"]
        profile = self.client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {token}"}
        )
        self.assertEqual(profile.status_code, 200, profile.text)
        self.assertEqual(profile.json()["contact_email"], registration["email"])
        self.assertFalse(profile.json()["is_verified"])

        db = self.session_factory()
        self.assertEqual(db.query(AuthSession).count(), 1)
        db.close()

        duplicate = self.client.post(
            "/api/auth/register",
            json=registration
        )
        self.assertEqual(duplicate.status_code, 409)


if __name__ == "__main__":
    unittest.main()
