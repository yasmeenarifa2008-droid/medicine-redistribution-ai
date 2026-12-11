import unittest
from datetime import date, timedelta

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models.consumption import ConsumptionRecord
from app.models.medicine import MedicineBatch
from app.models.organization import Organization
from app.routes.consumption import (
    add_consumption_record,
    get_consumption_records,
)
from app.routes.inventory import add_medicine, update_medicine
from app.schemas.consumption import ConsumptionCreate
from app.schemas.medicine import MedicineCreate, MedicineUpdate
from app.services.forecast_service import forecast_demand


class OrganizationDataRouteTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool
        )
        Base.metadata.create_all(bind=self.engine)
        self.session = sessionmaker(bind=self.engine)()

        self.organization = Organization(
            name="Test Clinic",
            organization_type="Clinic",
            location="Central",
            is_verified=True,
            is_active=True
        )
        self.other_organization = Organization(
            name="Other Clinic",
            organization_type="Clinic",
            location="West",
            is_verified=True,
            is_active=True
        )
        self.session.add_all([self.organization, self.other_organization])
        self.session.commit()

        self.batch = MedicineBatch(
            medicine_name="Paracetamol",
            manufacturer="Test Manufacturer",
            batch_number="TEST-001",
            manufacturing_date=date.today() - timedelta(days=30),
            expiry_date=date.today() + timedelta(days=365),
            quantity=20,
            organization_id=self.organization.id,
            batch_status="available"
        )
        self.session.add(self.batch)
        self.session.commit()
        self.session.refresh(self.batch)

    def tearDown(self):
        self.session.close()
        Base.metadata.drop_all(bind=self.engine)
        self.engine.dispose()

    def test_inventory_update_is_tenant_scoped_and_preserves_status(self):
        update = MedicineUpdate(
            medicine_name="Paracetamol 500mg",
            manufacturer="Updated Manufacturer",
            batch_number="TEST-001",
            manufacturing_date=date.today() - timedelta(days=30),
            expiry_date=date.today() + timedelta(days=365),
            quantity=15,
            storage_requirements="Store dry",
            organization_id=self.organization.id
        )

        saved = update_medicine(
            self.batch.id,
            update,
            self.session,
            self.organization
        )
        self.assertEqual(saved.medicine_name, "Paracetamol 500mg")
        self.assertEqual(saved.quantity, 15)
        self.assertEqual(saved.batch_status, "available")

        self.batch.offered_quantity = 12
        self.session.commit()
        with self.assertRaises(HTTPException) as below_offered_stock:
            update_medicine(
                self.batch.id,
                update.model_copy(update={"quantity": 11}),
                self.session,
                self.organization
            )
        self.assertEqual(below_offered_stock.exception.status_code, 409)

        with self.assertRaises(HTTPException) as mismatched_tenant_id:
            update_medicine(
                self.batch.id,
                update,
                self.session,
                self.other_organization
            )
        self.assertEqual(mismatched_tenant_id.exception.status_code, 403)

        with self.assertRaises(HTTPException) as hidden_batch:
            update_medicine(
                self.batch.id,
                update.model_copy(update={"organization_id": None}),
                self.session,
                self.other_organization
            )
        self.assertEqual(hidden_batch.exception.status_code, 404)

    def test_new_inventory_starts_unlisted_until_redistribution_review(self):
        created = add_medicine(
            MedicineCreate(
                medicine_name="Amoxicillin",
                manufacturer="Test Manufacturer",
                batch_number="TEST-NEW",
                manufacturing_date=date.today() - timedelta(days=10),
                expiry_date=date.today() + timedelta(days=180),
                quantity=12
            ),
            self.session,
            self.organization
        )

        self.assertEqual(created.batch_status, "unlisted")
        self.assertIsNone(created.offered_quantity)

    def test_consumption_history_is_scoped_and_exactly_filtered(self):
        record = add_consumption_record(
            ConsumptionCreate(
                medicine_name="  Paracetamol  ",
                consumption_date=date.today() - timedelta(days=1),
                quantity_used=7
            ),
            self.session,
            self.organization
        )

        own_history = get_consumption_records(
            "paracetamol",
            None,
            None,
            100,
            0,
            self.session,
            self.organization
        )
        other_history = get_consumption_records(
            None,
            None,
            None,
            100,
            0,
            self.session,
            self.other_organization
        )

        self.assertEqual(record.organization_id, self.organization.id)
        self.assertEqual(own_history["total"], 1)
        self.assertEqual(own_history["records"][0].quantity_used, 7)
        self.assertEqual(other_history["total"], 0)

    def test_future_consumption_dates_are_rejected(self):
        with self.assertRaises(ValidationError):
            ConsumptionCreate(
                medicine_name="Paracetamol",
                consumption_date=date.today() + timedelta(days=1),
                quantity_used=1
            )
        self.assertEqual(
            self.session.query(ConsumptionRecord).count(),
            0
        )

    def test_forecast_uses_calendar_day_span(self):
        records = [
            ConsumptionRecord(
                organization_id=self.organization.id,
                medicine_name="Paracetamol",
                consumption_date=date(2026, 12, 1),
                quantity_used=10
            ),
            ConsumptionRecord(
                organization_id=self.organization.id,
                medicine_name="Paracetamol",
                consumption_date=date(2026, 12, 2),
                quantity_used=20
            ),
        ]

        forecast = forecast_demand(records, forecast_days=10)

        self.assertEqual(forecast["historical_days"], 2)
        self.assertEqual(forecast["average_daily_demand"], 15)
        self.assertEqual(forecast["predicted_demand"], 150)

    def test_forecast_without_history_returns_zero_demand(self):
        forecast = forecast_demand([], forecast_days=14)

        self.assertEqual(forecast["historical_days"], 0)
        self.assertEqual(forecast["predicted_demand"], 0)


if __name__ == "__main__":
    unittest.main()
