import io
import unittest
import zipfile
from datetime import date, timedelta

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.models.admin import AdminUser
from app.models.medicine import MedicineBatch
from app.routes.agent import router as agent_router
from app.routes.auth import admin_router, router as auth_router
from app.routes.imports import router as imports_router
import app.models.coordination  # noqa: F401
import app.models.redistribution  # noqa: F401
import app.models.redistribution_v2  # noqa: F401
import app.models.specialist  # noqa: F401
from app.security import hash_password


def _make_minimal_xlsx(headers: list[str], rows: list[list[str]]) -> bytes:
    """Build a valid minimal XLSX archive using stdlib zipfile for testing."""
    def _cell(col_idx: int, row_idx: int, value: str) -> str:
        col_letter = chr(ord("A") + col_idx)
        return (
            f'<c r="{col_letter}{row_idx}" t="inlineStr">'
            f'<is><t>{value}</t></is></c>'
        )

    all_rows = [headers] + rows
    sheet_rows = []
    for r_i, row in enumerate(all_rows, start=1):
        cells = "".join(_cell(c_i, r_i, v) for c_i, v in enumerate(row))
        sheet_rows.append(f'<row r="{r_i}">{cells}</row>')

    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(sheet_rows)}</sheetData></worksheet>'
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return buf.getvalue()


class Phase7And8Tests(unittest.TestCase):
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
                email="admin@p7.test",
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
        app.include_router(imports_router)
        app.include_router(agent_router)

        def override_get_db():
            db = self.Session()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db
        self.client = TestClient(app)
        login = self.client.post("/api/admin/auth/login", json={"email": "admin@p7.test", "password": "admin-pass-1234"})
        self.admin_h = {"Authorization": f"Bearer {login.json()['access_token']}"}

    def tearDown(self):
        self.client.close()
        Base.metadata.drop_all(bind=self.engine)
        self.engine.dispose()

    def _org(self, name, email):
        reg = self.client.post(
            "/api/auth/register",
            json={
                "organization_name": name,
                "organization_type": "Pharmacy",
                "role": "PHARMACY",
                "email": email,
                "contact": "9999988888",
                "address": "Main Rd",
                "password": "password-123",
            },
        )
        oid = reg.json()["organization_id"]
        self.client.post(f"/api/admin/organizations/{oid}/verify", headers=self.admin_h)
        tok = self.client.post("/api/auth/login", json={"email": email, "password": "password-123"}).json()["access_token"]
        return oid, {"Authorization": f"Bearer {tok}"}

    def test_csv_alias_mapping_partial_errors_duplicates_and_error_download(self):
        oid, h = self._org("Import Pharmacy", "imp@t.local")
        csv_data = (
            "Drug Name,Company,Batch No,Qty,Mfg Date,Exp Date\n"
            "Paracetamol 500mg,Cipla,B1,100,2026-01-01,2027-12-31\n"
            "Paracetamol 500mg,Cipla,B1,50,2026-01-01,2027-12-31\n"  # duplicate
            "X,Cipla,B2,-5,2026-01-01,2027-12-31\n"  # invalid name & qty
            "Amoxicillin 250mg,Sun,B3,40,2026-01-01,2027-06-30\n"
        ).encode("utf-8")

        resp = self.client.post(
            "/api/imports/upload?filename=stock.csv&dataset_type=inventory",
            headers={**h, "Content-Type": "text/csv"},
            content=csv_data,
        )
        self.assertEqual(resp.status_code, 201, resp.text)
        job = resp.json()
        self.assertEqual(job["status"], "COMPLETED")
        self.assertEqual(job["imported_rows"], 2)
        self.assertEqual(job["duplicate_rows"], 1)
        self.assertEqual(job["rejected_rows"], 1)

        err_csv = self.client.get(f"/api/imports/jobs/{job['id']}/errors.csv", headers=h)
        self.assertEqual(err_csv.status_code, 200)
        self.assertIn("DUPLICATE", err_csv.text)
        self.assertIn("VALIDATION", err_csv.text)

    def test_xlsx_import_and_catalogue_separation(self):
        _, h = self._org("XLSX Pharmacy", "xlsx@t.local")
        xlsx_bytes = _make_minimal_xlsx(
            ["Product Name", "Strength", "Dosage Form", "Company"],
            [
                ["Cetirizine", "10mg", "Tablet", "Cipla"],
                ["Azithromycin", "500mg", "Tablet", "Dr Reddy"],
            ],
        )
        resp = self.client.post(
            "/api/imports/upload?filename=catalogue.xlsx&dataset_type=catalogue&source_name=test_cat",
            headers={**h, "Content-Type": "application/octet-stream"},
            content=xlsx_bytes,
        )
        self.assertEqual(resp.status_code, 201, resp.text)
        self.assertEqual(resp.json()["imported_rows"], 2)

        # Catalogue search returns records, NEVER creates inventory batches!
        cat = self.client.get("/api/imports/catalogue?q=cetirizine", headers=h).json()
        self.assertEqual(cat["total"], 1)
        db = self.Session()
        self.assertEqual(db.query(MedicineBatch).count(), 0)
        db.close()

    def test_agent_recommendations_and_metrics_are_deterministic_and_non_autonomous(self):
        oid, h = self._org("Agent Pharmacy", "agent@t.local")
        db = self.Session()
        db.add(
            MedicineBatch(
                medicine_name="Ibuprofen",
                manufacturer="Sun",
                batch_number="EXP-SOON",
                manufacturing_date=date.today() - timedelta(days=300),
                expiry_date=date.today() + timedelta(days=10),
                quantity=25,
                organization_id=oid,
                batch_status="unlisted",
                reserved_quantity=0,
            )
        )
        db.commit()
        db.close()

        rec = self.client.get("/api/agent/recommendations", headers=h)
        self.assertEqual(rec.status_code, 200, rec.text)
        body = rec.json()
        self.assertFalse(body["autonomous_action_taken"])
        types = {r["type"] for r in body["recommendations"]}
        self.assertIn("EXPIRY_RISK", types)

        metrics = self.client.get("/api/agent/metrics", headers=h).json()
        self.assertEqual(metrics["expiring_within_30d_batches"], 1)


if __name__ == "__main__":
    unittest.main()
