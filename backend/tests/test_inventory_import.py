import unittest
from datetime import date

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.models.medicine import MedicineBatch
from app.models.organization import Organization
from app.routes.inventory import router as inventory_router
from app.security import create_session_token


class InventoryImportTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=self.engine)
        self.session_factory = sessionmaker(bind=self.engine)
        db = self.session_factory()
        self.organization = Organization(
            name="Import Clinic",
            organization_type="Hospital",
            location="Central",
            is_active=True,
            is_verified=False,
        )
        self.other_organization = Organization(
            name="Other Clinic",
            organization_type="Hospital",
            location="West",
            is_active=True,
            is_verified=True,
        )
        db.add_all([self.organization, self.other_organization])
        db.commit()
        self.organization_token = create_session_token(db, self.organization)
        self.other_token = create_session_token(db, self.other_organization)
        self.organization_id = self.organization.id
        self.other_organization_id = self.other_organization.id
        db.close()

        app = FastAPI()
        app.include_router(inventory_router)

        def override_get_db():
            session = self.session_factory()
            try:
                yield session
            finally:
                session.close()

        app.dependency_overrides[get_db] = override_get_db
        self.client = TestClient(app)
        self.organization_headers = {
            "Authorization": f"Bearer {self.organization_token}",
            "Content-Type": "text/csv",
        }
        self.other_headers = {
            "Authorization": f"Bearer {self.other_token}",
            "Content-Type": "text/csv",
        }

    def tearDown(self):
        self.client.close()
        Base.metadata.drop_all(bind=self.engine)
        self.engine.dispose()

    def csv_body(self, rows):
        return (
            "medicine_name,manufacturer,batch_number,manufacturing_date,"
            "expiry_date,quantity,storage_requirements\n"
            + rows
        )

    def test_preview_then_import_creates_unlisted_batches_for_current_org(self):
        body = self.csv_body(
            "Paracetamol,Acme,PAR-001,2025-01-01,2027-01-01,120,Store dry\n"
            "Amoxicillin,MedCo,AMX-002,2025-02-01,2027-02-01,80,Room temperature\n"
        )
        preview = self.client.post(
            "/api/inventory/import/preview?filename=stock.csv",
            headers=self.organization_headers,
            content=body,
        )
        self.assertEqual(preview.status_code, 200, preview.text)
        self.assertTrue(preview.json()["importable"])
        self.assertEqual(preview.json()["total_rows"], 2)
        self.assertEqual(preview.json()["valid_rows"], 2)
        self.assertEqual(len(preview.json()["sample"]), 2)

        imported = self.client.post(
            "/api/inventory/import?filename=stock.csv",
            headers=self.organization_headers,
            content=body,
        )
        self.assertEqual(imported.status_code, 200, imported.text)
        self.assertEqual(imported.json()["imported_count"], 2)
        self.assertEqual(imported.json()["batch_status"], "unlisted")

        own_inventory = self.client.get(
            "/api/inventory/",
            headers={"Authorization": f"Bearer {self.organization_token}"},
        )
        other_inventory = self.client.get(
            "/api/inventory/",
            headers=self.other_headers,
        )
        self.assertEqual(own_inventory.status_code, 200)
        self.assertEqual(len(own_inventory.json()), 2)
        self.assertTrue(
            all(item["batch_status"] == "unlisted" for item in own_inventory.json())
        )
        self.assertEqual(other_inventory.json(), [])

    def test_any_invalid_or_duplicate_row_blocks_the_whole_import(self):
        body = self.csv_body(
            "Paracetamol,Acme,PAR-001,2025-01-01,2027-01-01,120,\n"
            "Paracetamol,Acme,PAR-001,2025-01-01,2027-01-01,120,\n"
            "Invalid,Acme,BAD-003,2025-01-01,2024-01-01,not-a-number,\n"
        )
        preview = self.client.post(
            "/api/inventory/import/preview?filename=invalid.csv",
            headers=self.organization_headers,
            content=body,
        )
        self.assertEqual(preview.status_code, 200, preview.text)
        result = preview.json()
        self.assertFalse(result["importable"])
        self.assertEqual(result["valid_rows"], 1)
        self.assertEqual(result["invalid_rows"], 2)

        imported = self.client.post(
            "/api/inventory/import?filename=invalid.csv",
            headers=self.organization_headers,
            content=body,
        )
        self.assertEqual(imported.status_code, 409)

        db = self.session_factory()
        self.assertEqual(db.query(MedicineBatch).count(), 0)
        db.close()

    def test_existing_batches_and_other_organizations_are_not_overwritten(self):
        db = self.session_factory()
        db.add(
            MedicineBatch(
                medicine_name="Paracetamol",
                manufacturer="Acme",
                batch_number="PAR-001",
                manufacturing_date=date(2025, 1, 1),
                expiry_date=date(2027, 1, 1),
                quantity=10,
                organization_id=self.organization_id,
                batch_status="available",
            )
        )
        db.commit()
        db.close()

        body = self.csv_body(
            "Paracetamol,Acme,PAR-001,2025-01-01,2027-01-01,120,\n"
        )
        preview = self.client.post(
            "/api/inventory/import/preview?filename=duplicate.csv",
            headers=self.organization_headers,
            content=body,
        )
        self.assertEqual(preview.status_code, 200, preview.text)
        self.assertFalse(preview.json()["importable"])

        other_preview = self.client.post(
            "/api/inventory/import/preview?filename=other.csv",
            headers=self.other_headers,
            content=body,
        )
        self.assertEqual(other_preview.status_code, 200, other_preview.text)
        self.assertTrue(other_preview.json()["importable"])

    def test_template_and_file_validation(self):
        template = self.client.get(
            "/api/inventory/import-template",
            headers={"Authorization": f"Bearer {self.organization_token}"},
        )
        self.assertEqual(template.status_code, 200, template.text)
        self.assertIn("medicine_name,manufacturer,batch_number", template.text)

        wrong_type = self.client.post(
            "/api/inventory/import/preview?filename=stock.csv",
            headers={
                "Authorization": f"Bearer {self.organization_token}",
                "Content-Type": "application/json",
            },
            content=b"{}",
        )
        self.assertEqual(wrong_type.status_code, 415)

        wrong_encoding = self.client.post(
            "/api/inventory/import/preview?filename=stock.csv",
            headers=self.organization_headers,
            content=b"\xff\xfe",
        )
        self.assertEqual(wrong_encoding.status_code, 400)

    def test_import_row_limit_accepts_ten_thousand_and_rejects_more(self):
        valid_row = (
            "Medicine,Manufacturer,{batch},2025-01-01,2027-01-01,1,\n"
        )
        rows_at_limit = "".join(
            valid_row.format(batch=f"BATCH-{index:05d}")
            for index in range(10_000)
        )
        accepted = self.client.post(
            "/api/inventory/import/preview?filename=large-stock.csv",
            headers=self.organization_headers,
            content=self.csv_body(rows_at_limit),
        )
        self.assertEqual(accepted.status_code, 200, accepted.text)
        self.assertEqual(accepted.json()["valid_rows"], 10_000)
        self.assertEqual(len(accepted.json()["sample"]), 10)

        rows_over_limit = rows_at_limit + valid_row.format(batch="BATCH-10000")
        rejected = self.client.post(
            "/api/inventory/import/preview?filename=too-large.csv",
            headers=self.organization_headers,
            content=self.csv_body(rows_over_limit),
        )
        self.assertEqual(rejected.status_code, 413)


if __name__ == "__main__":
    unittest.main()
