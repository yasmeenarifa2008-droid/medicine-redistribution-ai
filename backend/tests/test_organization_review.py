import os
import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.models.admin import AdminUser
from app.models.organization import Organization
from app.routes.auth import admin_router, router as auth_router
from app.routes.organization_profile import router as profile_router
from app.security import hash_password


class OrganizationReviewTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=self.engine)
        self.session_factory = sessionmaker(bind=self.engine)

        self.previous_admin_key = os.environ.get("ADMIN_API_KEY")
        os.environ["ADMIN_API_KEY"] = "test-admin-api-key"

        db = self.session_factory()
        db.add(
            AdminUser(
                email="reviewer@example.test",
                display_name="Test Reviewer",
                role="PLATFORM_ADMIN",
                password_hash=hash_password("reviewer-password-123"),
                is_active=True,
            )
        )
        db.commit()
        db.close()

        app = FastAPI()
        app.include_router(auth_router)
        app.include_router(admin_router)
        app.include_router(profile_router)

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
        if self.previous_admin_key is None:
            os.environ.pop("ADMIN_API_KEY", None)
        else:
            os.environ["ADMIN_API_KEY"] = self.previous_admin_key

    def register_and_sign_in_organization(self):
        registration = {
            "organization_name": "North Clinic",
            "organization_type": "Hospital",
            "email": "north@example.test",
            "contact": "555-0101",
            "address": "12 Health Road",
            "password": "organization-password-123",
        }
        created = self.client.post("/api/auth/register", json=registration)
        self.assertEqual(created.status_code, 201, created.text)
        login = self.client.post(
            "/api/auth/login",
            json={
                "email": registration["email"],
                "password": registration["password"],
            },
        )
        self.assertEqual(login.status_code, 200, login.text)
        return created.json()["organization_id"], {
            "Authorization": f"Bearer {login.json()['access_token']}"
        }

    def admin_headers(self):
        response = self.client.post(
            "/api/admin/auth/login",
            json={
                "email": "reviewer@example.test",
                "password": "reviewer-password-123",
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        return {"Authorization": f"Bearer {response.json()['access_token']}"}

    def test_manual_admin_verification_works_without_certificate_uploads(self):
        organization_id, organization_headers = self.register_and_sign_in_organization()

        update = self.client.patch(
            "/api/organization-profile/",
            headers=organization_headers,
            json={
                "location": "12 Health Road, North City",
                "latitude": 13.0827,
                "longitude": 80.2707,
            },
        )
        self.assertEqual(update.status_code, 200, update.text)
        self.assertNotIn("certificates", update.json()["organization"])

        # Certificate upload and admin download routes must be unavailable (404)
        upload = self.client.post(
            "/api/organization-profile/certificates?filename=license.pdf",
            headers={
                **organization_headers,
                "Content-Type": "application/pdf",
            },
            content=b"%PDF-1.4 test",
        )
        self.assertEqual(upload.status_code, 404)

        pending_without_auth = self.client.get("/api/admin/organizations/pending")
        self.assertEqual(pending_without_auth.status_code, 403)

        headers = self.admin_headers()
        pending = self.client.get("/api/admin/organizations/pending", headers=headers)
        self.assertEqual(pending.status_code, 200, pending.text)
        record = pending.json()["organizations"][0]
        self.assertEqual(record["latitude"], 13.0827)
        self.assertNotIn("certificates", record)

        admin_download = self.client.get(
            f"/api/admin/organizations/{organization_id}/certificates/1",
            headers=headers,
        )
        self.assertEqual(admin_download.status_code, 404)

        legacy_key_verify = self.client.post(
            f"/api/admin/organizations/{organization_id}/verify",
            headers={"X-Admin-Key": "test-admin-api-key"},
        )
        self.assertEqual(legacy_key_verify.status_code, 200)

        verified = self.client.post(
            f"/api/admin/organizations/{organization_id}/verify",
            headers=headers,
        )
        self.assertEqual(verified.status_code, 200, verified.text)
        self.assertTrue(verified.json()["is_verified"])

        # Changing address returns a verified organization to pending review
        profile_update = self.client.patch(
            "/api/organization-profile/",
            headers=organization_headers,
            json={
                "location": "14 Health Road, North City",
                "latitude": 13.0827,
                "longitude": 80.2707,
            },
        )
        self.assertEqual(profile_update.status_code, 200, profile_update.text)
        self.assertFalse(profile_update.json()["is_verified"])

    def test_coordinate_pair_is_validated(self):
        _, organization_headers = self.register_and_sign_in_organization()
        invalid_coordinates = self.client.patch(
            "/api/organization-profile/",
            headers=organization_headers,
            json={
                "location": "12 Health Road",
                "latitude": 13.0,
                "longitude": None,
            },
        )
        self.assertEqual(invalid_coordinates.status_code, 422)

    def test_authenticated_admin_can_create_another_named_admin(self):
        headers = self.admin_headers()
        created = self.client.post(
            "/api/admin/users",
            headers=headers,
            json={
                "email": "second-reviewer@example.test",
                "display_name": "Second Reviewer",
                "password": "another-password-123",
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        self.assertEqual(created.json()["display_name"], "Second Reviewer")

        login = self.client.post(
            "/api/admin/auth/login",
            json={
                "email": "second-reviewer@example.test",
                "password": "another-password-123",
            },
        )
        self.assertEqual(login.status_code, 200, login.text)

    def test_admin_directory_separates_verified_and_rejected_organizations(self):
        db = self.session_factory()
        db.add_all(
            [
                Organization(
                    name="Verified Pharmacy",
                    organization_type="Pharmacy",
                    location="North Road",
                    contact_email="verified@example.test",
                    phone="555-0123",
                    is_verified=True,
                    is_active=True,
                ),
                Organization(
                    name="Rejected NGO",
                    organization_type="NGO",
                    location="South Road",
                    contact_email="rejected@example.test",
                    phone="555-0456",
                    is_verified=False,
                    is_active=False,
                ),
                Organization(
                    name="Pending Center",
                    organization_type="Healthcare Center",
                    location="East Road",
                    contact_email="pending@example.test",
                    is_verified=False,
                    is_active=True,
                ),
            ]
        )
        db.commit()
        db.close()
        headers = self.admin_headers()

        verified = self.client.get(
            "/api/admin/organizations/directory?status=verified",
            headers=headers,
        )
        self.assertEqual(verified.status_code, 200, verified.text)
        self.assertEqual(
            [item["name"] for item in verified.json()["organizations"]],
            ["Verified Pharmacy"],
        )
        self.assertEqual(
            verified.json()["organizations"][0]["contact_email"],
            "verified@example.test",
        )

        rejected = self.client.get(
            "/api/admin/organizations/directory?status=rejected",
            headers=headers,
        )
        self.assertEqual(rejected.status_code, 200, rejected.text)
        self.assertEqual(
            [item["name"] for item in rejected.json()["organizations"]],
            ["Rejected NGO"],
        )

        unauthorized = self.client.get(
            "/api/admin/organizations/directory?status=verified",
        )
        self.assertEqual(unauthorized.status_code, 403)


if __name__ == "__main__":
    unittest.main()
