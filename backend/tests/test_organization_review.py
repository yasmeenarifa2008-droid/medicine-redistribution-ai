import os
import tempfile
import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.models.admin import AdminUser
from app.models.organization import Organization
from app.models.organization_certificate import OrganizationCertificate
from app.routes.auth import admin_router, router as auth_router
from app.routes.organization_profile import (
    admin_documents_router,
    router as profile_router,
)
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
        self.temp_directory = tempfile.TemporaryDirectory()

        self.previous_admin_key = os.environ.get("ADMIN_API_KEY")
        self.previous_upload_directory = os.environ.get("PRIVATE_UPLOAD_DIR")
        os.environ["ADMIN_API_KEY"] = "test-admin-api-key"
        os.environ["PRIVATE_UPLOAD_DIR"] = self.temp_directory.name

        db = self.session_factory()
        db.add(
            AdminUser(
                email="reviewer@example.test",
                display_name="Test Reviewer",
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
        app.include_router(admin_documents_router)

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
        self.temp_directory.cleanup()
        if self.previous_admin_key is None:
            os.environ.pop("ADMIN_API_KEY", None)
        else:
            os.environ["ADMIN_API_KEY"] = self.previous_admin_key
        if self.previous_upload_directory is None:
            os.environ.pop("PRIVATE_UPLOAD_DIR", None)
        else:
            os.environ["PRIVATE_UPLOAD_DIR"] = self.previous_upload_directory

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

    def test_profile_certificates_are_private_and_available_to_admin_review(self):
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

        upload = self.client.post(
            "/api/organization-profile/certificates?filename=license.pdf",
            headers={
                **organization_headers,
                "Content-Type": "application/pdf",
            },
            content=b"%PDF-1.4 private test certificate",
        )
        self.assertEqual(upload.status_code, 201, upload.text)

        db = self.session_factory()
        organization = db.query(Organization).filter_by(id=organization_id).one()
        certificate = db.query(OrganizationCertificate).filter_by(
            organization_id=organization_id
        ).one()
        stored_file = os.path.join(self.temp_directory.name, certificate.storage_key)
        self.assertTrue(os.path.isfile(stored_file))
        self.assertFalse(organization.is_verified)
        db.close()

        pending_without_auth = self.client.get("/api/admin/organizations/pending")
        self.assertEqual(pending_without_auth.status_code, 403)

        headers = self.admin_headers()
        pending = self.client.get(
            "/api/admin/organizations/pending",
            headers=headers,
        )
        self.assertEqual(pending.status_code, 200, pending.text)
        record = pending.json()["organizations"][0]
        self.assertEqual(record["latitude"], 13.0827)
        self.assertEqual(record["certificates"][0]["filename"], "license.pdf")

        downloaded = self.client.get(
            f"/api/admin/organizations/{organization_id}/certificates/{certificate.id}",
            headers=headers,
        )
        self.assertEqual(downloaded.status_code, 200, downloaded.text)
        self.assertEqual(downloaded.content, b"%PDF-1.4 private test certificate")
        self.assertEqual(downloaded.headers["cache-control"], "private, no-store")

        organization_download = self.client.get(
            f"/api/admin/organizations/{organization_id}/certificates/{certificate.id}",
            headers=organization_headers,
        )
        self.assertEqual(organization_download.status_code, 401)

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

    def test_certificate_type_and_coordinate_pair_are_validated(self):
        _, organization_headers = self.register_and_sign_in_organization()
        invalid_upload = self.client.post(
            "/api/organization-profile/certificates?filename=not-a-pdf.pdf",
            headers={
                **organization_headers,
                "Content-Type": "application/pdf",
            },
            content=b"not a PDF",
        )
        self.assertEqual(invalid_upload.status_code, 415)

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
