"""Comprehensive End-to-End Acceptance Tests — Workflows A through F."""
import io
import unittest
import zipfile
from datetime import date, datetime, timedelta, timezone

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.models.admin import AdminUser
from app.models.coordination import BloodAvailability
from app.models.medicine import MedicineBatch
import app.models.redistribution  # noqa: F401
import app.models.redistribution_v2  # noqa: F401
import app.models.communication  # noqa: F401
import app.models.imports  # noqa: F401
import app.models.specialist  # noqa: F401
from app.routes.auth import admin_router, router as auth_router
from app.routes.blood_bank import router as blood_bank_router
from app.routes.imports import router as imports_router
from app.routes.inventory import router as inventory_router
from app.routes.ngo import router as ngo_router
from app.routes.redistribution_v2 import router as redistribution_v2_router
from app.routes.specialists import admin_specialists_router, router as specialists_router
from app.security import hash_password


def _make_xlsx(headers, rows):
    def _cell(ci, ri, val):
        col = chr(ord("A") + ci)
        return f'<c r="{col}{ri}" t="inlineStr"><is><t>{val}</t></is></c>'

    xml_rows = "".join(
        f'<row r="{ri}">{"".join(_cell(ci, ri, v) for ci, v in enumerate(row))}</row>'
        for ri, row in enumerate([headers] + rows, start=1)
    )
    sheet = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{xml_rows}</sheetData></worksheet>'
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        zf.writestr("xl/worksheets/sheet1.xml", sheet)
    return buf.getvalue()


class FinalE2EWorkflowTests(unittest.TestCase):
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
                email="admin@e2e.test",
                display_name="E2E Admin",
                role="PLATFORM_ADMIN",
                password_hash=hash_password("admin-secret-1234"),
                is_active=True,
            )
        )
        db.commit()
        db.close()

        app = FastAPI()
        for r in (
            auth_router,
            admin_router,
            inventory_router,
            redistribution_v2_router,
            blood_bank_router,
            ngo_router,
            specialists_router,
            admin_specialists_router,
            imports_router,
        ):
            app.include_router(r)

        def override_get_db():
            db = self.Session()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db
        self.client = TestClient(app)
        self.admin_h = {
            "Authorization": f"Bearer {self.client.post('/api/admin/auth/login', json={'email': 'admin@e2e.test', 'password': 'admin-secret-1234'}).json()['access_token']}"
        }

    def tearDown(self):
        self.client.close()
        Base.metadata.drop_all(bind=self.engine)
        self.engine.dispose()

    def _org(self, name, role, email, verify=True, lat=16.9891, lon=82.2475):
        reg = self.client.post(
            "/api/auth/register",
            json={
                "organization_name": name,
                "organization_type": role,
                "role": role,
                "email": email,
                "contact": "9876543210",
                "address": "Main Rd",
                "city": "Kakinada",
                "latitude": lat,
                "longitude": lon,
                "password": "password-123",
            },
        )
        self.assertEqual(reg.status_code, 201, reg.text)
        oid = reg.json()["organization_id"]
        if verify:
            self.client.post(f"/api/admin/organizations/{oid}/verify", headers=self.admin_h)
        tok = self.client.post("/api/auth/login", json={"email": email, "password": "password-123"}).json()["access_token"]
        return oid, {"Authorization": f"Bearer {tok}"}

    def test_workflow_b_blood_bank_distance_responses_and_rbac(self):
        bb_id, bb_h = self._org("RedCross BB", "BLOOD_BANK", "bb@e2e.local", lat=16.99, lon=82.25)
        _, unv_bb_h = self._org("Unverified BB", "BLOOD_BANK", "ubb@e2e.local", verify=False)
        h_id, h_h = self._org("City Hospital", "HOSPITAL", "hosp@e2e.local", lat=17.00, lon=82.26)
        _, p_h = self._org("Med Pharm", "PHARMACY", "pharm@e2e.local")
        _, ngo_h = self._org("Help NGO", "NGO", "ngo@e2e.local")

        # Empty search returns 0 confirmed (NEVER fake records)
        empty = self.client.get("/api/blood-bank/availability?verified_only=true", headers=h_h).json()
        self.assertEqual(empty["total"], 0)
        self.assertIn("No confirmed availability", empty["message"])

        # Strict RBAC: Hospital, Pharmacy, NGO, and unverified BB CANNOT publish confirmed blood stock
        for label, hdr in (("hospital", h_h), ("pharmacy", p_h), ("ngo", ngo_h), ("unverified_bb", unv_bb_h)):
            r = self.client.post(
                "/api/blood-bank/availability",
                headers=hdr,
                json={"blood_group": "O+", "component_type": "WHOLE_BLOOD", "available_units": 5},
            )
            self.assertEqual(r.status_code, 403, f"{label} should be forbidden: {r.text}")

        # NGO submits unverified lead — excluded from verified_only=true!
        lead = self.client.post(
            "/api/blood-bank/leads",
            headers=ngo_h,
            json={"blood_group": "O+", "component_type": "WHOLE_BLOOD", "available_units": 3},
        )
        self.assertEqual(lead.status_code, 201)
        self.assertFalse(lead.json()["confirmed"])
        self.assertEqual(
            self.client.get("/api/blood-bank/availability?verified_only=true", headers=h_h).json()["total"],
            0,
        )

        # Verified BB publishes availability
        pub = self.client.post(
            "/api/blood-bank/availability",
            headers=bb_h,
            json={"blood_group": "O+", "component_type": "WHOLE_BLOOD", "available_units": 15},
        )
        self.assertEqual(pub.status_code, 201)
        rec_id = pub.json()["id"]

        # Hospital searches nearby with lat/lon distance calculation
        nearby = self.client.get(
            "/api/blood-bank/availability?verified_only=true&lat=17.00&lon=82.26&max_distance_km=10",
            headers=h_h,
        ).json()
        self.assertEqual(nearby["total"], 1)
        self.assertIsNotNone(nearby["records"][0]["distance_km"])
        self.assertTrue(nearby["records"][0]["is_confirmed_blood_bank_stock"])

        # Out-of-range distance search returns empty
        far = self.client.get(
            "/api/blood-bank/availability?verified_only=true&lat=10.00&lon=75.00&max_distance_km=5",
            headers=h_h,
        ).json()
        self.assertEqual(far["total"], 0)

        # Stale record excluded when include_stale=false
        db = self.Session()
        db.add(
            BloodAvailability(
                organization_id=bb_id,
                blood_group="AB-",
                component_type="PLATELETS",
                available_units=2,
                is_synthetic=False,
                source_label="ORGANIZATION_ENTRY",
                last_updated_at=(datetime.now(timezone.utc) - timedelta(hours=72)).replace(tzinfo=None),
            )
        )
        db.commit()
        db.close()
        self.assertEqual(
            self.client.get("/api/blood-bank/availability?blood_group=AB-&include_stale=false", headers=h_h).json()["total"],
            0,
        )

        # Hospital submits emergency blood request; Blood bank responds
        breq = self.client.post(
            "/api/blood-bank/requests",
            headers=h_h,
            json={"blood_group": "O+", "component_type": "WHOLE_BLOOD", "required_units": 4, "urgency": "CRITICAL"},
        ).json()
        resp = self.client.post(
            f"/api/blood-bank/requests/{breq['id']}/respond",
            headers=bb_h,
            json={"response_status": "CAN_SUPPLY", "offered_units": 4, "notes": "Ready for pickup after cross-match"},
        )
        self.assertEqual(resp.status_code, 201, resp.text)
        self.assertEqual(resp.json()["request_status"], "RESPONDED")

        # Hospital sees BB response
        h_reqs = self.client.get("/api/blood-bank/requests", headers=h_h).json()["requests"]
        self.assertEqual(h_reqs[0]["responses"][0]["response_status"], "CAN_SUPPLY")

        # Hospital cannot delete BB's record; BB can remove its own
        self.assertEqual(self.client.delete(f"/api/blood-bank/availability/{rec_id}", headers=h_h).status_code, 403)
        self.assertEqual(self.client.delete(f"/api/blood-bank/availability/{rec_id}", headers=bb_h).status_code, 200)

    def test_workflow_c_ngo_assistance_full_lifecycle(self):
        _, ngo_h = self._org("Seva Foundation", "NGO", "seva@e2e.local")
        _, hosp_h = self._org("Apollo Care", "HOSPITAL", "apollo@e2e.local")
        _, pharm_h = self._org("Other Pharm", "PHARMACY", "op@e2e.local")

        # Non-NGO cannot create NGO assistance request
        self.assertEqual(
            self.client.post(
                "/api/ngo/assistance-requests",
                headers=hosp_h,
                json={"assistance_type": "CAMP_ARRANGEMENT", "title": "Camp", "description": "Help needed", "location": "Town"},
            ).status_code,
            403,
        )

        # NGO creates support request
        req = self.client.post(
            "/api/ngo/assistance-requests",
            headers=ngo_h,
            json={
                "assistance_type": "CAMP_ARRANGEMENT",
                "title": "Community Blood Donation Camp",
                "description": "Need medical team support and venue coordination.",
                "location": "Kakinada Town Hall",
            },
        )
        self.assertEqual(req.status_code, 201, req.text)
        rid = req.json()["id"]

        # Hospital discovers & responds
        disc = self.client.get("/api/ngo/assistance-requests", headers=hosp_h).json()
        self.assertEqual(disc["total"], 1)
        resp = self.client.post(
            f"/api/ngo/assistance-requests/{rid}/respond",
            headers=hosp_h,
            json={"offer_details": "Can send 2 doctors and 1 nurse."},
        )
        self.assertEqual(resp.status_code, 201)
        resp_id = resp.json()["response_id"]

        # NGO accepts offer
        acc = self.client.post(f"/api/ngo/assistance-responses/{resp_id}/accept", headers=ngo_h)
        self.assertEqual(acc.status_code, 200)
        self.assertEqual(acc.json()["request_status"], "ACCEPTED")

        # Authorized communication works; unrelated pharmacy blocked!
        self.assertEqual(
            self.client.post(f"/api/ngo/assistance-requests/{rid}/messages", headers=ngo_h, json={"body": "Confirming arrival 9 AM."}).status_code,
            201,
        )
        self.assertEqual(
            self.client.get(f"/api/ngo/assistance-requests/{rid}/messages", headers=hosp_h).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(f"/api/ngo/assistance-requests/{rid}/messages", headers=pharm_h).status_code,
            403,
        )

        # Mark completed
        done = self.client.patch(f"/api/ngo/assistance-requests/{rid}/status/COMPLETED", headers=ngo_h)
        self.assertEqual(done.json()["status"], "COMPLETED")

    def test_workflow_e_f_large_bulk_import_preview_and_role_rbac(self):
        p1_id, p1_h = self._org("Pharm One", "PHARMACY", "p1@e2e.local")
        _, p2_h = self._org("Pharm Two", "PHARMACY", "p2@e2e.local")
        _, h_h = self._org("Hosp Only", "HOSPITAL", "honly@e2e.local")
        _, bb_h = self._org("BB Only", "BLOOD_BANK", "bbonly@e2e.local")

        # Role RBAC: Hospital & Blood Bank CANNOT access pharmacy inventory or bulk inventory import
        self.assertEqual(self.client.get("/api/inventory/", headers=h_h).status_code, 403)
        self.assertEqual(self.client.get("/api/inventory/", headers=bb_h).status_code, 403)
        self.assertEqual(
            self.client.post(
                "/api/imports/upload?filename=bad.csv&dataset_type=inventory",
                headers={**h_h, "Content-Type": "text/csv"},
                content=b"medicine_name,batch_number,quantity,expiry_date\nTest,B1,10,2027-12-31\n",
            ).status_code,
            403,
        )

        # Preview CSV with aliases
        csv_lines = ["Drug Name,Company,Batch No,Qty,Mfg Date,Exp Date"]
        for i in range(1, 2501):
            csv_lines.append(f"Medicine {i},Cipla,BATCH-{i:04d},50,2026-01-01,2027-12-31")
        csv_lines.append("Medicine 1,Cipla,BATCH-0001,10,2026-01-01,2027-12-31")  # duplicate
        csv_lines.append("X,Cipla,BAD-1,-1,2026-01-01,2027-12-31")  # invalid
        large_csv = "\n".join(csv_lines).encode("utf-8")

        preview = self.client.post(
            "/api/imports/preview?filename=large.csv&dataset_type=inventory",
            headers={**p1_h, "Content-Type": "text/csv"},
            content=large_csv,
        )
        self.assertEqual(preview.status_code, 200, preview.text)
        self.assertEqual(preview.json()["detected_mapping"]["medicine_name"], "Drug Name")
        self.assertEqual(preview.json()["missing_required_fields"], [])

        # Execute 2,502-row bulk import in chunks
        job = self.client.post(
            "/api/imports/upload?filename=large.csv&dataset_type=inventory",
            headers={**p1_h, "Content-Type": "text/csv"},
            content=large_csv,
        )
        self.assertEqual(job.status_code, 201, job.text)
        body = job.json()
        self.assertEqual(body["imported_rows"], 2500)
        self.assertEqual(body["duplicate_rows"], 1)
        self.assertEqual(body["rejected_rows"], 1)

        # Download error report
        err = self.client.get(f"/api/imports/jobs/{body['id']}/errors.csv", headers=p1_h)
        self.assertEqual(err.status_code, 200)
        self.assertIn("DUPLICATE", err.text)
        self.assertIn("VALIDATION", err.text)

        # Tenant isolation: Pharmacy 2 cannot see Pharmacy 1's 2,500 batches or import job
        self.assertEqual(len(self.client.get("/api/inventory/", headers=p2_h).json()), 0)
        self.assertEqual(self.client.get(f"/api/imports/jobs/{body['id']}", headers=p2_h).status_code, 404)

        # XLSX inventory import check
        xlsx_bytes = _make_xlsx(
            ["Product Name", "Company", "Lot No", "Stock", "Mfg Date", "Expiry"],
            [["Ibuprofen", "Sun", "XLSX-1", "75", "2026-01-01", "2027-10-10"]],
        )
        xjob = self.client.post(
            "/api/imports/upload?filename=stock.xlsx&dataset_type=inventory",
            headers={**p1_h, "Content-Type": "application/octet-stream"},
            content=xlsx_bytes,
        )
        self.assertEqual(xjob.status_code, 201, xjob.text)
        self.assertEqual(xjob.json()["imported_rows"], 1)


if __name__ == "__main__":
    unittest.main()
