import unittest
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.models.admin import AdminUser
from app.models.coordination import BloodAvailability
import app.models.medicine  # noqa: F401
import app.models.redistribution  # noqa: F401
import app.models.redistribution_v2  # noqa: F401
from app.routes.auth import admin_router, router as auth_router
from app.routes.blood_bank import router as blood_bank_router
from app.routes.ngo import router as ngo_router
from app.routes.specialists import admin_specialists_router, router as specialists_router
from app.security import hash_password


class Phase4And5Tests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=self.engine)
        self.Session = sessionmaker(bind=self.engine)

        db = self.Session()
        db.add(
            AdminUser(
                email="admin@p4.test",
                display_name="Admin",
                role="PLATFORM_ADMIN",
                password_hash=hash_password("admin-pass-1234"),
                is_active=True,
            )
        )
        db.commit()
        db.close()

        app = FastAPI()
        app.include_router(auth_router)
        app.include_router(admin_router)
        app.include_router(blood_bank_router)
        app.include_router(ngo_router)
        app.include_router(specialists_router)
        app.include_router(admin_specialists_router)

        def override_get_db():
            db = self.Session()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db
        self.client = TestClient(app)
        login = self.client.post(
            "/api/admin/auth/login",
            json={"email": "admin@p4.test", "password": "admin-pass-1234"},
        )
        self.admin_h = {"Authorization": f"Bearer {login.json()['access_token']}"}

    def tearDown(self):
        self.client.close()
        Base.metadata.drop_all(bind=self.engine)
        self.engine.dispose()

    def _org(self, name, role, email, verify=True):
        reg = self.client.post(
            "/api/auth/register",
            json={
                "organization_name": name,
                "organization_type": role,
                "role": role,
                "email": email,
                "contact": "9876500000",
                "address": "Main Rd",
                "city": "Kakinada",
                "password": "password-123",
            },
        )
        oid = reg.json()["organization_id"]
        if verify:
            self.client.post(f"/api/admin/organizations/{oid}/verify", headers=self.admin_h)
        tok = self.client.post("/api/auth/login", json={"email": email, "password": "password-123"}).json()["access_token"]
        return oid, {"Authorization": f"Bearer {tok}"}

    def test_blood_bank_freshness_safety_and_ngo_camps(self):
        h_id, h_h = self._org("General Hospital", "HOSPITAL", "h@t.local")
        b_id, b_h = self._org("Red Cross BB", "BLOOD_BANK", "b@t.local")
        p_id, p_h = self._org("Local Pharmacy", "PHARMACY", "p@t.local")
        _, ngo_h = self._org("Seva NGO", "NGO", "ngo@t.local")

        # Pharmacy cannot update blood availability
        self.assertEqual(
            self.client.post(
                "/api/blood-bank/availability",
                headers=p_h,
                json={"blood_group": "O+", "component_type": "WHOLE_BLOOD", "available_units": 5},
            ).status_code,
            403,
        )

        # Blood bank updates availability -> LIVE
        up = self.client.post(
            "/api/blood-bank/availability",
            headers=b_h,
            json={"blood_group": "O+", "component_type": "WHOLE_BLOOD", "available_units": 12},
        )
        self.assertEqual(up.status_code, 201, up.text)
        self.assertEqual(up.json()["freshness"], "LIVE")

        # Mark an older record -> STALE
        db = self.Session()
        stale = BloodAvailability(
            organization_id=b_id,
            blood_group="A-",
            component_type="PLATELETS",
            available_units=3,
            city="Kakinada",
            is_synthetic=False,
            last_updated_at=(datetime.now(timezone.utc) - timedelta(hours=72)).replace(tzinfo=None),
        )
        db.add(stale)
        db.commit()
        db.close()

        search = self.client.get("/api/blood-bank/availability", headers=h_h).json()
        by_group = {r["blood_group"]: r["freshness"] for r in search["records"]}
        self.assertEqual(by_group["O+"], "LIVE")
        self.assertEqual(by_group["A-"], "STALE")
        self.assertIn("No compatibility", search["safety_notice"])

        # Hospital creates emergency blood request
        breq = self.client.post(
            "/api/blood-bank/requests",
            headers=h_h,
            json={
                "blood_group": "O+",
                "component_type": "PACKED_RED_CELLS",
                "required_units": 2,
                "urgency": "CRITICAL",
            },
        )
        self.assertEqual(breq.status_code, 201)

        # Blood bank can see hospital request
        bb_reqs = self.client.get("/api/blood-bank/requests", headers=b_h).json()
        self.assertEqual(bb_reqs["total"], 1)

        # NGO creates health camp; Pharmacy cannot
        self.assertEqual(
            self.client.post(
                "/api/ngo/camps",
                headers=p_h,
                json={"title": "Camp X", "service_area": "District A"},
            ).status_code,
            403,
        )
        camp = self.client.post(
            "/api/ngo/camps",
            headers=ngo_h,
            json={"title": "Rural Blood Drive", "camp_type": "BLOOD_DRIVE", "service_area": "Kakinada Rural"},
        )
        self.assertEqual(camp.status_code, 201)

    def test_specialist_verification_matching_response_fee_and_audit(self):
        h1_id, h1_h = self._org("Apollo Trauma", "HOSPITAL", "h1@t.local")
        h2_id, h2_h = self._org("Metro Care", "HOSPITAL", "h2@t.local")

        # Specialist registers (unverified initially)
        reg = self.client.post(
            "/api/specialists/register",
            json={
                "email": "dr.kumar@t.local",
                "password": "doctor-password-123",
                "full_name": "Dr. Arun Kumar",
                "medical_registration_number": "APMC-12345",
                "registration_authority": "Andhra Pradesh Medical Council",
                "specialty": "Cardiology",
                "subspecialty": "Interventional Cardiology",
                "qualifications": "MD, DM (Cardiology)",
                "years_experience": 12,
                "hospital_organization_id": h2_id,
                "city": "Kakinada",
                "supports_remote": True,
                "supports_in_person": True,
            },
        )
        self.assertEqual(reg.status_code, 201, reg.text)
        sp_id = reg.json()["specialist_id"]
        self.assertEqual(reg.json()["verification_status"], "PENDING")

        sp_tok = self.client.post(
            "/api/specialists/login",
            json={"email": "dr.kumar@t.local", "password": "doctor-password-123"},
        ).json()["access_token"]
        sp_h = {"Authorization": f"Bearer {sp_tok}"}

        # Hospital creates emergency specialist request
        sreq = self.client.post(
            "/api/specialists/requests",
            headers=h1_h,
            json={
                "specialty": "Cardiology",
                "subspecialty": "Interventional Cardiology",
                "assistance_type": "Emergency Consultation",
                "emergency_level": "CRITICAL",
                "consultation_mode": "EITHER",
                "case_context": "Acute chest pain requiring interventional cardiologist review.",
                "patient_consent_confirmed": True,
            },
        )
        self.assertEqual(sreq.status_code, 201, sreq.text)
        sreq_id = sreq.json()["id"]
        # Unverified specialist cannot respond or see requests
        self.assertEqual(self.client.get("/api/specialists/requests/incoming", headers=sp_h).json()["total"], 0)
        self.assertEqual(
            self.client.post(
                f"/api/specialists/requests/{sreq_id}/respond",
                headers=sp_h,
                json={"decision": "ACCEPTED"},
            ).status_code,
            403,
        )

        # Admin verifies specialist credentials & hospital affiliation
        v = self.client.post(f"/api/admin/specialists/{sp_id}/verify", headers=self.admin_h)
        self.assertEqual(v.status_code, 200, v.text)
        self.assertEqual(v.json()["verification_status"], "VERIFIED")
        self.assertTrue(v.json()["hospital_affiliation_verified"])

        # Hospital discovers verified match with explanation
        matches = self.client.get(f"/api/specialists/requests/{sreq_id}/matches", headers=h1_h).json()
        self.assertEqual(matches["total"], 1)
        self.assertTrue(len(matches["matches"][0]["reasons"]) >= 3)

        # Specialist accepts with fee proposal
        resp = self.client.post(
            f"/api/specialists/requests/{sreq_id}/respond",
            headers=sp_h,
            json={
                "decision": "ACCEPTED",
                "availability_note": "Available within 30 mins",
                "proposed_fee_amount": 5000,
                "service_type": "Emergency Consultation",
            },
        )
        self.assertEqual(resp.status_code, 201, resp.text)
        resp_id = resp.json()["response_id"]
        self.assertEqual(resp.json()["payment_status"], "PROPOSED")

        # Other hospital (h2) CANNOT confirm h1's engagement
        self.assertEqual(
            self.client.post(
                f"/api/specialists/responses/{resp_id}/confirm",
                headers=h2_h,
                json={"agreed_fee_amount": 5000},
            ).status_code,
            403,
        )

        # Requesting hospital confirms engagement & tracks external payment status
        conf = self.client.post(
            f"/api/specialists/responses/{resp_id}/confirm",
            headers=h1_h,
            json={"agreed_fee_amount": 5000, "payment_responsibility": "Hospital", "invoice_reference": "INV-001"},
        )
        self.assertEqual(conf.status_code, 200, conf.text)
        self.assertEqual(conf.json()["status"], "ENGAGEMENT_CONFIRMED")
        self.assertEqual(conf.json()["payment_status"], "INVOICED")

        # Audit log tracks full lifecycle
        audit = self.client.get(f"/api/specialists/requests/{sreq_id}/audit", headers=h1_h).json()
        self.assertTrue(len(audit["logs"]) >= 3)


if __name__ == "__main__":
    unittest.main()
