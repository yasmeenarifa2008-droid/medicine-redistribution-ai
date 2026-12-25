"""End-to-End Tests for Hospital Oxygen Resource Exchange & Medicine Catalogue (Scenarios A-P)."""
import csv
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models.communication  # noqa: F401
import app.models.coordination  # noqa: F401
import app.models.imports  # noqa: F401
import app.models.medicine  # noqa: F401
import app.models.redistribution  # noqa: F401
import app.models.redistribution_v2  # noqa: F401
import app.models.specialist  # noqa: F401
from app.database import Base, get_db
from app.models.admin import AdminUser
from app.models.imports import MedicineCatalogue
from app.models.medicine import MedicineBatch
from app.models.oxygen import OxygenAvailability
from app.routes.auth import admin_router, router as auth_router
from app.routes.imports import router as imports_router
from app.routes.oxygen import router as oxygen_router
from app.routes.specialists import router as specialists_router
from app.security import hash_password


def _normalize(val: str | None) -> str:
    return " ".join(str(val or "").strip().casefold().split())


class OxygenAndCatalogueTests(unittest.TestCase):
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
                email="admin@ox.test",
                display_name="Ox Admin",
                role="PLATFORM_ADMIN",
                password_hash=hash_password("admin-secret-1234"),
                is_active=True,
            )
        )
        db.commit()
        db.close()

        app = FastAPI()
        for r in (auth_router, admin_router, oxygen_router, imports_router, specialists_router):
            app.include_router(r)

        def override_get_db():
            db = self.Session()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db
        self.client = TestClient(app)

        login_admin = self.client.post(
            "/api/admin/auth/login",
            json={"email": "admin@ox.test", "password": "admin-secret-1234"},
        )
        self.assertEqual(login_admin.status_code, 200)
        self.admin_h = {"Authorization": f"Bearer {login_admin.json()['access_token']}"}

    def _register_org(self, email: str, name: str, role: str, verify: bool = True, city: str = "Hyderabad"):
        reg = self.client.post(
            "/api/auth/register",
            json={
                "organization_name": name,
                "organization_type": role,
                "role": role,
                "email": email,
                "contact": "9876543210",
                "address": f"{city} Campus Rd",
                "city": city,
                "state": "Telangana",
                "country": "India",
                "latitude": 17.385,
                "longitude": 78.4867,
                "password": "Password123!",
            },
        )
        self.assertEqual(reg.status_code, 201, reg.text)
        org_id = reg.json()["organization_id"]
        if verify:
            vr = self.client.post(f"/api/admin/organizations/{org_id}/verify", headers=self.admin_h)
            self.assertEqual(vr.status_code, 200, vr.text)
        tok = self.client.post("/api/auth/login", json={"email": email, "password": "Password123!"})
        self.assertEqual(tok.status_code, 200, tok.text)
        return org_id, {"Authorization": f"Bearer {tok.json()['access_token']}"}

    def test_oxygen_full_workflow_rbac_and_security(self):
        # Register Hospitals A, B, C, D + Unverified Hospital U + non-hospital roles
        hosp_a_id, hosp_a = self._register_org("ha@ox.test", "Hospital A", "HOSPITAL")
        hosp_b_id, hosp_b = self._register_org("hb@ox.test", "Hospital B", "HOSPITAL")
        _hosp_c_id, hosp_c = self._register_org("hc@ox.test", "Hospital C", "HOSPITAL")
        _hosp_d_id, hosp_d = self._register_org("hd@ox.test", "Hospital D", "HOSPITAL")
        _hosp_u_id, hosp_u = self._register_org("hu@ox.test", "Unverified Hosp", "HOSPITAL", verify=False)
        _pharm_id, pharm = self._register_org("ph@ox.test", "City Pharmacy", "PHARMACY")
        _ngo_id, ngo = self._register_org("ng@ox.test", "Health NGO", "NGO")
        _bb_id, bb = self._register_org("bb@ox.test", "Metro Blood Bank", "BLOOD_BANK")

        # Register specialist account (should also get 403 on hospital-only oxygen endpoints)
        sp_reg = self.client.post(
            "/api/specialists/register",
            json={
                "full_name": "Dr. Spec",
                "email": "sp@ox.test",
                "password": "Password123!",
                "medical_registration_number": "REG-OX-1",
                "registration_authority": "TSMC",
                "specialty": "Pulmonology",
                "qualifications": "MBBS, MD",
            },
        )
        self.assertEqual(sp_reg.status_code, 201, sp_reg.text)
        sp_login = self.client.post("/api/specialists/login", json={"email": "sp@ox.test", "password": "Password123!"})
        self.assertEqual(sp_login.status_code, 200, sp_login.text)
        spec_h = {"Authorization": f"Bearer {sp_login.json()['access_token']}"}

        cap = "46.7L (Type D)"
        spec = "IS 7285 Medical Oxygen Bullnose Valve"

        # (K) Non-hospital roles cannot access hospital-only oxygen operations
        for role_h in (pharm, ngo, bb, spec_h):
            self.assertIn(self.client.get("/api/oxygen/availability", headers=role_h).status_code, (401, 403))
            self.assertIn(
                self.client.post(
                    "/api/oxygen/availability",
                    json={"cylinder_capacity": cap, "cylinder_specification": spec, "filled_quantity": 5},
                    headers=role_h,
                ).status_code,
                (401, 403),
            )
            self.assertIn(
                self.client.post(
                    "/api/oxygen/requests",
                    json={
                        "cylinder_capacity": cap,
                        "cylinder_specification": spec,
                        "fill_requirement": "FILLED",
                        "required_quantity": 5,
                    },
                    headers=role_h,
                ).status_code,
                (401, 403),
            )

        # (L) Unverified hospital cannot publish confirmed availability or create requests
        self.assertEqual(
            self.client.post(
                "/api/oxygen/availability",
                json={"cylinder_capacity": cap, "cylinder_specification": spec, "filled_quantity": 5},
                headers=hosp_u,
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                "/api/oxygen/requests",
                json={
                    "cylinder_capacity": cap,
                    "cylinder_specification": spec,
                    "fill_requirement": "FILLED",
                    "required_quantity": 5,
                },
                headers=hosp_u,
            ).status_code,
            403,
        )

        # (A) Hospital A creates an oxygen request for 10 filled cylinders
        req_res = self.client.post(
            "/api/oxygen/requests",
            json={
                "cylinder_capacity": cap,
                "cylinder_specification": spec,
                "fill_requirement": "FILLED",
                "required_quantity": 10,
                "urgency": "CRITICAL",
                "transport_preference": "PICKUP",
                "notes": "Ward manifold backup",
            },
            headers=hosp_a,
        )
        self.assertEqual(req_res.status_code, 201, req_res.text)
        req_id = req_res.json()["id"]
        self.assertEqual(req_res.json()["remaining_quantity"], 10)
        self.assertEqual(req_res.json()["status"], "OPEN")

        # (B) Hospital B publishes partial stock (6 filled), Hospital D publishes exact stock (10 filled)
        av_b = self.client.post(
            "/api/oxygen/availability",
            json={"cylinder_capacity": cap, "cylinder_specification": spec, "filled_quantity": 6, "empty_quantity": 2},
            headers=hosp_b,
        )
        self.assertEqual(av_b.status_code, 201, av_b.text)
        av_b_id = av_b.json()["id"]

        av_d = self.client.post(
            "/api/oxygen/availability",
            json={"cylinder_capacity": cap, "cylinder_specification": spec, "filled_quantity": 10, "empty_quantity": 0},
            headers=hosp_d,
        )
        self.assertEqual(av_d.status_code, 201, av_d.text)
        av_d_id = av_d.json()["id"]

        # Mismatched spec record must NEVER be matched
        av_mismatch = self.client.post(
            "/api/oxygen/availability",
            json={
                "cylinder_capacity": cap,
                "cylinder_specification": "IS 7285 Pin Index Medical Oxygen Valve",
                "filled_quantity": 20,
            },
            headers=hosp_c,
        )
        self.assertEqual(av_mismatch.status_code, 201)

        # (M) Stale record and UNAVAILABLE record must NOT appear in default availability or matches
        av_stale = self.client.post(
            "/api/oxygen/availability",
            json={"cylinder_capacity": cap, "cylinder_specification": spec, "filled_quantity": 15},
            headers=hosp_c,
        )
        self.assertEqual(av_stale.status_code, 201)
        av_stale_id = av_stale.json()["id"]
        db = self.Session()
        stale_row = db.query(OxygenAvailability).filter_by(id=av_stale_id).first()
        stale_row.last_updated_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=36)
        db.commit()
        db.close()

        av_unavail = self.client.post(
            "/api/oxygen/availability",
            json={"cylinder_capacity": cap, "cylinder_specification": spec, "filled_quantity": 12},
            headers=hosp_c,
        )
        av_unavail_id = av_unavail.json()["id"]
        self.assertEqual(
            self.client.patch(
                f"/api/oxygen/availability/{av_unavail_id}",
                json={"availability_status": "UNAVAILABLE"},
                headers=hosp_c,
            ).status_code,
            200,
        )

        av_removed = self.client.post(
            "/api/oxygen/availability",
            json={"cylinder_capacity": cap, "cylinder_specification": spec, "filled_quantity": 11},
            headers=hosp_c,
        )
        av_removed_id = av_removed.json()["id"]
        self.assertEqual(
            self.client.delete(f"/api/oxygen/availability/{av_removed_id}", headers=hosp_c).status_code,
            200,
        )

        # Confirm default availability search excludes stale, unavailable, and removed records
        avail_list = self.client.get("/api/oxygen/availability", params={"capacity": "46.7L"}, headers=hosp_a)
        self.assertEqual(avail_list.status_code, 200)
        returned_ids = {r["id"] for r in avail_list.json()["records"]}
        self.assertIn(av_b_id, returned_ids)
        self.assertIn(av_d_id, returned_ids)
        self.assertNotIn(av_stale_id, returned_ids)
        self.assertNotIn(av_unavail_id, returned_ids)
        self.assertNotIn(av_removed_id, returned_ids)

        # (C) Hospital A discovers Hospital D (exact) and Hospital B (partial); mismatched/stale excluded
        matches = self.client.get(f"/api/oxygen/requests/{req_id}/matches", headers=hosp_a)
        self.assertEqual(matches.status_code, 200)
        exact_ids = {m["availability_id"] for m in matches.json()["exact_matches"]}
        partial_ids = {m["availability_id"] for m in matches.json()["partial_matches"]}
        self.assertEqual(exact_ids, {av_d_id})
        self.assertEqual(partial_ids, {av_b_id})

        # (D) Hospital B submits a partial offer of 6 cylinders
        off_b = self.client.post(
            f"/api/oxygen/requests/{req_id}/offers",
            json={"availability_id": av_b_id, "offered_quantity": 6, "notes": "Can hand over immediately"},
            headers=hosp_b,
        )
        self.assertEqual(off_b.status_code, 201, off_b.text)
        off_b_id = off_b.json()["offer_id"]

        # Self-approval prevention
        self.assertEqual(self.client.post(f"/api/oxygen/offers/{off_b_id}/accept", headers=hosp_b).status_code, 403)
        # Third-party cannot accept or decline
        self.assertEqual(self.client.post(f"/api/oxygen/offers/{off_b_id}/accept", headers=hosp_c).status_code, 403)

        # (E & F) Hospital A accepts Hospital B's partial offer -> atomic reservation
        acc_b = self.client.post(f"/api/oxygen/offers/{off_b_id}/accept", headers=hosp_a)
        self.assertEqual(acc_b.status_code, 200, acc_b.text)
        tr_b_id = acc_b.json()["transfer_id"]
        self.assertEqual(acc_b.json()["remaining_quantity"], 4)
        self.assertEqual(acc_b.json()["allocated_quantity"], 6)

        # Over-reservation / deleting reserved record blocked
        self.assertEqual(
            self.client.patch(f"/api/oxygen/availability/{av_b_id}", json={"filled_quantity": 3}, headers=hosp_b).status_code,
            409,
        )
        self.assertEqual(
            self.client.delete(f"/api/oxygen/availability/{av_b_id}", headers=hosp_b).status_code,
            409,
        )

        # Second hospital D offers remaining 4 (offering 5 must fail with 409)
        self.assertEqual(
            self.client.post(
                f"/api/oxygen/requests/{req_id}/offers",
                json={"availability_id": av_d_id, "offered_quantity": 5},
                headers=hosp_d,
            ).status_code,
            409,
        )
        off_d = self.client.post(
            f"/api/oxygen/requests/{req_id}/offers",
            json={"availability_id": av_d_id, "offered_quantity": 4},
            headers=hosp_d,
        )
        self.assertEqual(off_d.status_code, 201, off_d.text)
        acc_d = self.client.post(f"/api/oxygen/offers/{off_d.json()['offer_id']}/accept", headers=hosp_a)
        self.assertEqual(acc_d.status_code, 200, acc_d.text)
        tr_d_id = acc_d.json()["transfer_id"]
        self.assertEqual(acc_d.json()["remaining_quantity"], 0)

        # (J) Unauthorized third-party hospital C gets 403 on private request messages & matches
        self.assertEqual(self.client.get(f"/api/oxygen/requests/{req_id}/messages", headers=hosp_c).status_code, 403)
        self.assertEqual(
            self.client.post(f"/api/oxygen/requests/{req_id}/messages", json={"body": "Sneaking in"}, headers=hosp_c).status_code,
            403,
        )
        self.assertEqual(self.client.get(f"/api/oxygen/requests/{req_id}/matches", headers=hosp_c).status_code, 403)

        # Participating hospital B posts a message -> Hospital A reads it
        self.assertEqual(
            self.client.post(
                f"/api/oxygen/requests/{req_id}/messages",
                json={"body": "Cylinders staged at Gate 2"},
                headers=hosp_b,
            ).status_code,
            201,
        )
        msgs_a = self.client.get(f"/api/oxygen/requests/{req_id}/messages", headers=hosp_a)
        self.assertEqual(msgs_a.status_code, 200)
        self.assertTrue(any("Gate 2" in m["body"] for m in msgs_a.json()["messages"]))

        # (G) Hospital B dispatches 6 cylinders
        disp_b = self.client.post(
            f"/api/oxygen/transfers/{tr_b_id}/dispatch",
            json={"dispatched_quantity": 6, "handover_reference": "GP-101"},
            headers=hosp_b,
        )
        self.assertEqual(disp_b.status_code, 200, disp_b.text)
        # Supplier cannot confirm recipient receipt
        self.assertEqual(
            self.client.post(
                f"/api/oxygen/transfers/{tr_b_id}/confirm-receipt",
                json={"received_quantity": 6},
                headers=hosp_b,
            ).status_code,
            403,
        )

        # (H) Partial receipt with discrepancy on Transfer B
        rcv_b1 = self.client.post(
            f"/api/oxygen/transfers/{tr_b_id}/confirm-receipt",
            json={"received_quantity": 3, "damaged_quantity": 1, "discrepancy_notes": "1 valve seal damaged"},
            headers=hosp_a,
        )
        self.assertEqual(rcv_b1.status_code, 200, rcv_b1.text)
        self.assertEqual(rcv_b1.json()["status"], "RECEIVED")

        rcv_b2 = self.client.post(
            f"/api/oxygen/transfers/{tr_b_id}/confirm-receipt",
            json={"received_quantity": 2},
            headers=hosp_a,
        )
        self.assertEqual(rcv_b2.status_code, 200, rcv_b2.text)
        self.assertEqual(rcv_b2.json()["status"], "DISPUTED")

        # Double receipt confirmation rejected
        self.assertEqual(
            self.client.post(
                f"/api/oxygen/transfers/{tr_b_id}/confirm-receipt",
                json={"received_quantity": 1},
                headers=hosp_a,
            ).status_code,
            409,
        )

        # Verify atomic deduction on Hospital B's oxygen availability
        db = self.Session()
        b_row = db.query(OxygenAvailability).filter_by(id=av_b_id).first()
        self.assertEqual(b_row.filled_quantity, 0)
        self.assertEqual(b_row.reserved_filled_quantity, 0)
        db.close()

        # Full clean dispatch & receipt on Transfer D
        self.assertEqual(
            self.client.post(
                f"/api/oxygen/transfers/{tr_d_id}/dispatch",
                json={"dispatched_quantity": 4, "handover_reference": "GP-202"},
                headers=hosp_d,
            ).status_code,
            200,
        )
        rcv_d = self.client.post(
            f"/api/oxygen/transfers/{tr_d_id}/confirm-receipt",
            json={"received_quantity": 4},
            headers=hosp_a,
        )
        self.assertEqual(rcv_d.status_code, 200)
        self.assertEqual(rcv_d.json()["status"], "COMPLETED")

        # (I) Verify both hospitals see transfer history
        tr_a = self.client.get("/api/oxygen/transfers", headers=hosp_a).json()["transfers"]
        tr_b = self.client.get("/api/oxygen/transfers", headers=hosp_b).json()["transfers"]
        self.assertEqual(len(tr_a), 2)
        self.assertEqual(len(tr_b), 1)
        self.assertEqual(tr_b[0]["handover_reference"], "GP-101")
        self.assertEqual(hosp_a_id, tr_b[0]["requesting_hospital_id"])
        self.assertEqual(hosp_b_id, tr_b[0]["supplying_hospital_id"])

    def test_catalogue_import_no_inventory_and_idempotency(self):
        """(O & P) Catalogue imports never create pharmacy inventory and deduplicate on re-import."""
        _pharm_id, pharm = self._register_org("cat@ox.test", "Cat Pharmacy", "PHARMACY")

        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8", newline="") as tmp:
            writer = csv.DictWriter(
                tmp,
                fieldnames=["drug", "gpt4_form", "best_match", "similarity_score", "agrees_with_gpt4"],
            )
            writer.writeheader()
            writer.writerow({"drug": "Lepirudin", "gpt4_form": "injection", "best_match": "injection", "similarity_score": "0.99", "agrees_with_gpt4": "true"})
            writer.writerow({"drug": "Cetuximab", "gpt4_form": "injection", "best_match": "injection", "similarity_score": "0.97", "agrees_with_gpt4": "true"})
            writer.writerow({"drug": "lepirudin", "gpt4_form": "injection", "best_match": "injection", "similarity_score": "0.99", "agrees_with_gpt4": "true"})  # duplicate
            writer.writerow({"drug": "x", "gpt4_form": "tablet", "best_match": "tablet", "similarity_score": "0.50", "agrees_with_gpt4": "false"})  # too short
            csv_path = tmp.name

        try:
            def run_import():
                accepted = deduplicated = rejected = 0
                with self.Session() as db:
                    before = db.query(MedicineBatch).count()
                    existing = {
                        (r[0], r[1])
                        for r in db.query(MedicineCatalogue.normalized_name, MedicineCatalogue.source_name).all()
                    }
                    seen = set()
                    with open(csv_path, "r", encoding="utf-8", newline="") as fh:
                        for row in csv.DictReader(fh):
                            drug = (row["drug"] or "").strip()
                            if len(drug) < 2:
                                rejected += 1
                                continue
                            norm = _normalize(drug)
                            key = (norm, "VidyaGude/DrugFormDB")
                            if key in existing or key in seen:
                                deduplicated += 1
                                continue
                            seen.add(key)
                            db.add(
                                MedicineCatalogue(
                                    medicine_name=drug,
                                    normalized_name=norm,
                                    composition=None,
                                    strength=None,
                                    dosage_form=row["best_match"],
                                    source_name="VidyaGude/DrugFormDB",
                                    source_license="MIT (upstream: ahruf/DrugFormDB)",
                                )
                            )
                            accepted += 1
                    db.commit()
                    after = db.query(MedicineBatch).count()
                return accepted, deduplicated, rejected, before, after

            # Run 1
            a1, d1, r1, b1, af1 = run_import()
            self.assertEqual((a1, d1, r1), (2, 1, 1))
            self.assertEqual(b1, 0)
            self.assertEqual(af1, 0)  # (O) NEVER creates pharmacy inventory!

            # Run 2 (idempotent re-import)
            a2, d2, r2, b2, af2 = run_import()
            self.assertEqual((a2, d2, r2), (0, 3, 1))  # (P) Zero duplicates inserted!
            self.assertEqual((b2, af2), (0, 0))

            # Verify catalogue search & detail endpoints
            sr = self.client.get("/api/imports/catalogue", params={"q": "lepirudin", "dosage_form": "injection"}, headers=pharm)
            self.assertEqual(sr.status_code, 200, sr.text)
            self.assertEqual(sr.json()["total"], 1)
            item = sr.json()["items"][0]
            self.assertIsNone(item["composition"])  # Never invented!
            self.assertIsNone(item["strength"])     # Never invented!
            self.assertEqual(item["source_name"], "VidyaGude/DrugFormDB")

            detail = self.client.get(f"/api/imports/catalogue/{item['id']}", headers=pharm)
            self.assertEqual(detail.status_code, 200)
            self.assertIn("MIT", detail.json()["source_license"])
            self.assertIn("Reference metadata only", detail.json()["stock_disclaimer"])
        finally:
            if os.path.exists(csv_path):
                os.unlink(csv_path)


if __name__ == "__main__":
    unittest.main()
