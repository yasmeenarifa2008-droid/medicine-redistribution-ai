import unittest
from datetime import date, timedelta

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models.medicine import MedicineBatch
from app.models.organization import Organization
from app.models.redistribution import RedistributionRequest, Transfer
from app.routes.redistribution import (
    approve_request,
    approve_batch_offer,
    complete_transfer,
    create_request,
    get_available_batches,
    submit_batch_offer,
)
from app.schemas.redistribution import (
    RedistributionOfferCreate,
    RedistributionRequestCreate,
)


class RedistributionWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool
        )
        Base.metadata.create_all(bind=self.engine)
        self.session = sessionmaker(bind=self.engine)()

        owner = Organization(
            name="Donor Clinic",
            organization_type="Clinic",
            location="North",
            is_verified=True,
            is_active=True
        )
        recipient = Organization(
            name="Recipient Clinic",
            organization_type="Clinic",
            location="South",
            is_verified=True,
            is_active=True
        )
        self.session.add_all([owner, recipient])
        self.session.commit()

        batch = MedicineBatch(
            medicine_name="Paracetamol",
            manufacturer="Test Manufacturer",
            batch_number="TEST-001",
            manufacturing_date=date.today() - timedelta(days=30),
            expiry_date=date.today() + timedelta(days=365),
            quantity=20,
            organization_id=owner.id,
            batch_status="available",
            offered_quantity=20
        )
        self.session.add(batch)
        self.session.commit()

        request = RedistributionRequest(
            batch_id=batch.id,
            requesting_organization_id=recipient.id,
            requested_quantity=5,
            status="pending"
        )
        self.session.add(request)
        self.session.commit()
        self.session.refresh(request)

        self.owner = owner
        self.recipient = recipient
        self.request = request

    def tearDown(self):
        self.session.close()
        Base.metadata.drop_all(bind=self.engine)
        self.engine.dispose()

    def test_completion_updates_request_and_cannot_be_repeated(self):
        approved = approve_request(self.request.id, self.session, None)

        self.assertEqual(approved["remaining_quantity"], 15)
        self.assertEqual(self.request.status, "approved")

        with self.assertRaises(HTTPException) as duplicate_approval:
            approve_request(self.request.id, self.session, None)
        self.assertEqual(duplicate_approval.exception.status_code, 400)
        self.assertEqual(
            self.session.query(MedicineBatch).one().quantity,
            15
        )

        with self.assertRaises(HTTPException) as wrong_recipient:
            complete_transfer(approved["transfer_id"], self.session, self.owner)
        self.assertEqual(wrong_recipient.exception.status_code, 403)

        completed = complete_transfer(
            approved["transfer_id"],
            self.session,
            self.recipient
        )
        self.assertEqual(completed["status"], "completed")
        self.session.refresh(self.request)
        self.assertEqual(self.request.status, "completed")

        with self.assertRaises(HTTPException) as duplicate_completion:
            complete_transfer(
                approved["transfer_id"],
                self.session,
                self.recipient
            )
        self.assertEqual(duplicate_completion.exception.status_code, 400)

        transfer = self.session.query(Transfer).one()
        self.assertEqual(transfer.status, "completed")

    def test_unverified_recipient_can_request_but_cannot_receive_stock(self):
        self.recipient.is_verified = False
        self.session.commit()
        batch = self.session.query(MedicineBatch).one()

        created = create_request(
            RedistributionRequestCreate(
                batch_id=batch.id,
                requested_quantity=1
            ),
            self.session,
            self.recipient
        )
        self.assertEqual(created["status"], "pending")
        self.assertEqual(batch.quantity, 20)

        with self.assertRaises(HTTPException) as approval_error:
            approve_request(created["request_id"], self.session, None)
        self.assertEqual(approval_error.exception.status_code, 400)
        self.assertEqual(batch.quantity, 20)
        saved_request = self.session.query(RedistributionRequest).filter_by(
            id=created["request_id"]
        ).one()
        self.assertEqual(saved_request.status, "pending")
        self.assertEqual(self.session.query(Transfer).count(), 0)

    def test_batch_offer_requires_verification_and_reviewer_approval(self):
        batch = self.session.query(MedicineBatch).one()
        batch.batch_status = "unlisted"
        batch.offered_quantity = None
        self.owner.is_verified = False
        self.session.commit()

        with self.assertRaises(HTTPException) as excessive_offer:
            submit_batch_offer(
                batch.id,
                RedistributionOfferCreate(offered_quantity=21),
                self.session,
                self.owner
            )
        self.assertEqual(excessive_offer.exception.status_code, 400)

        submitted = submit_batch_offer(
            batch.id,
            RedistributionOfferCreate(offered_quantity=7),
            self.session,
            self.owner
        )
        self.assertEqual(submitted["status"], "pending_review")
        self.assertEqual(submitted["offered_quantity"], 7)
        self.session.refresh(batch)
        self.assertEqual(batch.batch_status, "pending_review")
        self.assertEqual(batch.offered_quantity, 7)
        self.assertEqual(
            get_available_batches(self.session, self.recipient)["total"],
            0
        )

        with self.assertRaises(HTTPException) as unverified_owner:
            approve_batch_offer(batch.id, self.session, None)
        self.assertEqual(unverified_owner.exception.status_code, 400)
        self.assertEqual(batch.batch_status, "pending_review")

        self.owner.is_verified = True
        self.session.commit()
        approved = approve_batch_offer(batch.id, self.session, None)
        self.assertEqual(approved["status"], "available")
        self.session.refresh(batch)
        self.assertEqual(batch.batch_status, "available")
        self.assertEqual(batch.offered_quantity, 7)

        partner_stock = get_available_batches(
            self.session,
            self.recipient
        )
        self.assertEqual(partner_stock["total"], 1)
        self.assertEqual(partner_stock["batches"][0]["quantity"], 7)

        with self.assertRaises(HTTPException) as over_offer:
            create_request(
                RedistributionRequestCreate(
                    batch_id=batch.id,
                    requested_quantity=8
                ),
                self.session,
                self.recipient
            )
        self.assertEqual(over_offer.exception.status_code, 400)

        request = create_request(
            RedistributionRequestCreate(
                batch_id=batch.id,
                requested_quantity=7
            ),
            self.session,
            self.recipient
        )
        transfer = approve_request(
            request["request_id"],
            self.session,
            None
        )
        self.assertEqual(transfer["remaining_quantity"], 13)
        self.session.refresh(batch)
        self.assertEqual(batch.quantity, 13)
        self.assertEqual(batch.offered_quantity, 0)


if __name__ == "__main__":
    unittest.main()
