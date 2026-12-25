import os
import shutil
import sqlite3
import tempfile
import unittest
from datetime import date, timedelta

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.migrations import (
    migrate_phase1_admin_users,
    migrate_phase1_medicine_batches,
    migrate_phase1_organization_profile,
)
from app.models.admin import AdminUser
from app.models.audit_log import AuditLog
from app.models.medicine import MedicineBatch
from app.models.organization import Organization
from app.routes.audit import admin_audit_router, router as audit_router
from app.routes.auth import admin_router, router as auth_router
from app.routes.organization_profile import (
    admin_documents_router,
    router as profile_router,
)
from app.routes.organizations import router as organizations_router
from app.routes.redistribution import (
    admin_router as admin_redistribution_router,
    router as redistribution_router,
)
from app.security import hash_password


class Phase1RolesProfilesTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=self.engine)
        self.session_factory = sessionmaker(bind=self.engine)

        db = self.session_factory()
        db.add(
            AdminUser(
                email="admin@medconnect.test",
                display_name="Platform Admin",
                role="PLATFORM_ADMIN",
                password_hash=hash_password("admin-secret-1234"),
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
        app.include_router(organizations_router)
        app.include_router(audit_router)
        app.include_router(admin_audit_router)
        app.include_router(redistribution_router)
        app.include_router(admin_redistribution_router)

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

    def _admin_headers(self):
        resp = self.client.post(
            "/api/admin/auth/login",
            json={"email": "admin@medconnect.test", "password": "admin-secret-1234"},
        )
        self.assertEqual(resp.status_code, 200, resp.text)
        return {"Authorization": f"Bearer {resp.json()['access_token']}"}

    def _register_and_login(self, name, org_type, role, email, city="Kakinada", lang="te"):
        reg = self.client.post(
            "/api/auth/register",
            json={
                "organization_name": name,
                "organization_type": org_type,
                "role": role,
                "email": email,
                "contact": "9876543210",
                "contact_person_name": "Dr. Rao",
                "contact_designation": "Director",
                "address": f"Main Road, {city}",
                "city": city,
                "state": "Andhra Pradesh",
                "postal_code": "533001",
                "operating_hours": "9 AM - 9 PM",
                "preferred_language": lang,
                "password": "secure-password-123",
            },
        )
        self.assertEqual(reg.status_code, 201, reg.text)
        login = self.client.post(
            "/api/auth/login",
            json={"email": email, "password": "secure-password-123"},
        )
        self.assertEqual(login.status_code, 200, login.text)
        return reg.json()["organization_id"], {
            "Authorization": f"Bearer {login.json()['access_token']}"
        }

    def test_all_four_roles_register_and_directory_filters_and_privacy(self):
        p_id, p_headers = self._register_and_login(
            "Apollo Care Pharmacy", "Pharmacy", "PHARMACY", "apollo@test.local", city="Kakinada", lang="te"
        )
        h_id, h_headers = self._register_and_login(
            "City Hospital", "Hospital", "HOSPITAL", "cityhosp@test.local", city="Vijayawada", lang="hi"
        )
        b_id, _ = self._register_and_login(
            "RedCross Blood Bank", "Blood Bank", "BLOOD_BANK", "blood@test.local", city="Hyderabad", lang="en"
        )
        n_id, _ = self._register_and_login(
            "Seva Health NGO", "NGO", "NGO", "seva@test.local", city="Kakinada", lang="ta"
        )

        admin_headers = self._admin_headers()
        for oid in (p_id, h_id, b_id, n_id):
            resp = self.client.post(f"/api/admin/organizations/{oid}/verify", headers=admin_headers)
            self.assertEqual(resp.status_code, 200, resp.text)
            self.assertEqual(resp.json()["verification_status"], "VERIFIED")

        # Filter by role
        blood_only = self.client.get("/api/organizations/?role=BLOOD_BANK", headers=p_headers)
        self.assertEqual(blood_only.status_code, 200)
        self.assertEqual(blood_only.json()["total"], 1)
        self.assertEqual(blood_only.json()["organizations"][0]["id"], b_id)

        # Contact details hidden for unrelated org, visible for self
        directory = self.client.get("/api/organizations/", headers=p_headers).json()["organizations"]
        by_id = {org["id"]: org for org in directory}
        self.assertTrue(by_id[p_id]["contact_details_visible"])
        self.assertEqual(by_id[p_id]["contact_email"], "apollo@test.local")
        self.assertFalse(by_id[h_id]["contact_details_visible"])
        self.assertIsNone(by_id[h_id]["contact_email"])
        self.assertIsNone(by_id[h_id]["phone"])

        # Filter by city/location
        kakinada = self.client.get("/api/organizations/?location=Kakinada", headers=h_headers)
        self.assertEqual(kakinada.json()["total"], 2)

        # Non-location profile edit (language, operating hours) preserves verification
        patch_lang = self.client.patch(
            "/api/organization-profile/",
            headers=p_headers,
            json={
                "location": "Main Road, Kakinada",
                "operating_hours": "24x7",
                "preferred_language": "kn",
            },
        )
        self.assertEqual(patch_lang.status_code, 200, patch_lang.text)
        self.assertTrue(patch_lang.json()["is_verified"])
        self.assertEqual(patch_lang.json()["organization"]["preferred_language"], "kn")

        # Location change resets verification to PENDING
        patch_loc = self.client.patch(
            "/api/organization-profile/",
            headers=p_headers,
            json={"location": "New Street, Kakinada"},
        )
        self.assertEqual(patch_loc.status_code, 200)
        self.assertFalse(patch_loc.json()["is_verified"])
        self.assertEqual(patch_loc.json()["verification_status"], "PENDING")

        # Audit logs recorded
        logs = self.client.get("/api/admin/audit-logs/", headers=admin_headers)
        self.assertEqual(logs.status_code, 200)
        actions = {log["action"] for log in logs.json()["logs"]}
        self.assertIn("ORGANIZATION_REGISTERED", actions)
        self.assertIn("ORGANIZATION_VERIFIED", actions)
        self.assertIn("ORGANIZATION_PROFILE_UPDATED", actions)

    def test_admin_bearer_can_review_pending_offers(self):
        p_id, _ = self._register_and_login(
            "Donor Pharmacy", "Pharmacy", "PHARMACY", "donor@test.local"
        )
        admin_headers = self._admin_headers()
        self.client.post(f"/api/admin/organizations/{p_id}/verify", headers=admin_headers)

        db = self.session_factory()
        batch = MedicineBatch(
            medicine_name="Paracetamol 500mg",
            manufacturer="Cipla",
            batch_number="PCM-100",
            manufacturing_date=date.today() - timedelta(days=10),
            expiry_date=date.today() + timedelta(days=180),
            quantity=100,
            offered_quantity=40,
            organization_id=p_id,
            batch_status="pending_review",
        )
        db.add(batch)
        db.commit()
        batch_id = batch.id
        db.close()

        pending = self.client.get("/api/admin/redistribution/offers/pending", headers=admin_headers)
        self.assertEqual(pending.status_code, 200, pending.text)
        self.assertEqual(pending.json()["total"], 1)

        approved = self.client.post(
            f"/api/admin/redistribution/offers/{batch_id}/approve",
            headers=admin_headers,
        )
        self.assertEqual(approved.status_code, 200, approved.text)
        self.assertEqual(approved.json()["status"], "available")

    def test_phase1_migrations_preserve_copy_of_live_database(self):
        live_db = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..", "medicine.db")
        )
        if not os.path.exists(live_db):
            self.skipTest("medicine.db not present")

        with tempfile.TemporaryDirectory() as tmpdir:
            copy_db = os.path.join(tmpdir, "copy.db")
            shutil.copy2(live_db, copy_db)

            pre_conn = sqlite3.connect(copy_db)
            try:
                pre_cur = pre_conn.cursor()
                before_orgs = pre_cur.execute("SELECT COUNT(*) FROM organizations").fetchone()[0]
                before_batches = pre_cur.execute("SELECT COUNT(*) FROM medicine_batches").fetchone()[0]
                before_consumption = pre_cur.execute("SELECT COUNT(*) FROM consumption_records").fetchone()[0]
                before_requests = pre_cur.execute("SELECT COUNT(*) FROM redistribution_requests").fetchone()[0]
            finally:
                pre_conn.close()

            eng = create_engine(f"sqlite:///{copy_db}", connect_args={"check_same_thread": False})
            migrate_phase1_organization_profile(eng)
            migrate_phase1_admin_users(eng)
            migrate_phase1_medicine_batches(eng)
            # Idempotency check
            migrate_phase1_organization_profile(eng)
            migrate_phase1_admin_users(eng)
            migrate_phase1_medicine_batches(eng)
            eng.dispose()

            conn = sqlite3.connect(copy_db)
            try:
                cur = conn.cursor()
                self.assertGreaterEqual(before_orgs, 3)
                self.assertGreaterEqual(before_batches, 7)
                self.assertEqual(cur.execute("SELECT COUNT(*) FROM organizations").fetchone()[0], before_orgs)
                self.assertEqual(cur.execute("SELECT COUNT(*) FROM medicine_batches").fetchone()[0], before_batches)
                self.assertEqual(cur.execute("SELECT COUNT(*) FROM consumption_records").fetchone()[0], before_consumption)
                self.assertEqual(cur.execute("SELECT COUNT(*) FROM redistribution_requests").fetchone()[0], before_requests)
                self.assertEqual(cur.execute("PRAGMA foreign_key_check").fetchall(), [])

                roles = {
                    r[0]: r[1]
                    for r in cur.execute("SELECT id, role FROM organizations").fetchall()
                }
                self.assertEqual(roles[1], "HOSPITAL")
                self.assertEqual(roles[2], "HOSPITAL")
                self.assertEqual(roles[3], "PHARMACY")

                batch_sql = cur.execute(
                    "SELECT sql FROM sqlite_master WHERE type='table' AND name='medicine_batches'"
                ).fetchone()[0]
            finally:
                conn.close()
            self.assertIn("check_reserved_quantity_nonnegative", batch_sql)
            self.assertIn("check_reserved_quantity_within_stock", batch_sql)
            self.assertIn("REFERENCES organizations", batch_sql)
            conn.close()


if __name__ == "__main__":
    unittest.main()
