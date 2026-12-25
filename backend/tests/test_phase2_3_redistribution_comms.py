import unittest
from datetime import date, timedelta

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.models.admin import AdminUser
from app.models.medicine import MedicineBatch
from app.models.organization import Organization
from app.routes.auth import admin_router, router as auth_router
from app.routes.messages import router as messages_router
from app.routes.notifications import router as notifications_router
from app.routes.organizations import router as organizations_router
from app.routes.redistribution_v2 import router as redistribution_v2_router
from app.security import hash_password


class Phase2And3RedistributionTests(unittest.TestCase):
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
                email="admin@p2.test",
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
        app.include_router(organizations_router)
        app.include_router(redistribution_v2_router)
        app.include_router(messages_router)
        app.include_router(notifications_router)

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
            json={"email": "admin@p2.test", "password": "admin-pass-1234"},
        )
        self.admin_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    def tearDown(self):
        self.client.close()
        Base.metadata.drop_all(bind=self.engine)
        self.engine.dispose()

    def _create_pharmacy(self, name, email, verify=True):
        reg = self.client.post(
            "/api/auth/register",
            json={
                "organization_name": name,
                "organization_type": "Pharmacy",
                "role": "PHARMACY",
                "email": email,
                "contact": "9999999999",
                "address": "Main St",
                "city": "Kakinada",
                "password": "password-123",
            },
        )
        self.assertEqual(reg.status_code, 201, reg.text)
        oid = reg.json()["organization_id"]
        if verify:
            v = self.client.post(f"/api/admin/organizations/{oid}/verify", headers=self.admin_headers)
            self.assertEqual(v.status_code, 200, v.text)
        login = self.client.post("/api/auth/login", json={"email": email, "password": "password-123"})
        return oid, {"Authorization": f"Bearer {login.json()['access_token']}"}

    def _add_batch(self, org_id, name="Paracetamol", qty=100, strength="500mg", form="Tablet", pkg="Strip of 10", bnum="B-001", exp_days=180):
        db = self.Session()
        batch = MedicineBatch(
            medicine_name=name,
            manufacturer="Cipla",
            batch_number=bnum,
            composition="Paracetamol",
            strength=strength,
            dosage_form=form,
            packaging=pkg,
            manufacturing_date=date.today() - timedelta(days=30),
            expiry_date=date.today() + timedelta(days=exp_days),
            quantity=qty,
            organization_id=org_id,
            batch_status="unlisted",
            reserved_quantity=0,
        )
        db.add(batch)
        db.commit()
        db.refresh(batch)
        bid = batch.id
        db.close()
        return bid

    def test_exact_50_30_20_partial_fulfilment_dispatch_receipt_and_audit(self):
        a_id, a_h = self._create_pharmacy("Pharmacy A", "a@test.local")
        b_id, b_h = self._create_pharmacy("Pharmacy B", "b@test.local")
        c_id, c_h = self._create_pharmacy("Pharmacy C", "c@test.local")

        b_batch = self._add_batch(b_id, qty=40, bnum="B-PCM-1")
        c_batch = self._add_batch(c_id, qty=25, bnum="C-PCM-1")

        # Pharmacy A requests 50 units
        req_resp = self.client.post(
            "/api/redistribution/v2/requests",
            headers=a_h,
            json={
                "medicine_name": "Paracetamol",
                "composition": "Paracetamol",
                "strength": "500mg",
                "dosage_form": "Tablet",
                "packaging": "Strip of 10",
                "requested_quantity": 50,
                "urgency": "HIGH",
            },
        )
        self.assertEqual(req_resp.status_code, 201, req_resp.text)
        req_id = req_resp.json()["id"]
        self.assertEqual(req_resp.json()["remaining_quantity"], 50)
        self.assertEqual(req_resp.json()["status"], "OPEN")

        # Pharmacy B offers 30 units
        offer_b = self.client.post(
            f"/api/redistribution/v2/requests/{req_id}/offers",
            headers=b_h,
            json={"batch_id": b_batch, "offered_quantity": 30, "notes": "Can dispatch today"},
        )
        self.assertEqual(offer_b.status_code, 201, offer_b.text)
        alloc_b = offer_b.json()["allocation_id"]
        # Unaccepted offer does NOT reduce remaining quantity
        self.assertEqual(offer_b.json()["remaining_quantity"], 50)

        # Pharmacy B CANNOT approve its own offer
        self_approve = self.client.post(
            f"/api/redistribution/v2/allocations/{alloc_b}/accept",
            headers=b_h,
        )
        self.assertEqual(self_approve.status_code, 403)

        # Pharmacy A accepts B's offer of 30 units -> stock RESERVED (not deducted yet!)
        acc_b = self.client.post(
            f"/api/redistribution/v2/allocations/{alloc_b}/accept",
            headers=a_h,
        )
        self.assertEqual(acc_b.status_code, 200, acc_b.text)
        self.assertEqual(acc_b.json()["allocated_quantity"], 30)
        self.assertEqual(acc_b.json()["remaining_quantity"], 20)
        transfer_b = acc_b.json()["transfer_id"]

        db = self.Session()
        batch_b_row = db.query(MedicineBatch).filter_by(id=b_batch).one()
        self.assertEqual(batch_b_row.quantity, 40)  # NOT prematurely deducted
        self.assertEqual(batch_b_row.reserved_quantity, 30)
        db.close()

        # Pharmacy C sees remaining_quantity == 20, NOT 50
        open_for_c = self.client.get("/api/redistribution/v2/requests/open", headers=c_h)
        self.assertEqual(open_for_c.status_code, 200)
        c_view = open_for_c.json()["requests"][0]
        self.assertEqual(c_view["remaining_quantity"], 20)
        self.assertEqual(c_view["allocated_quantity"], 30)
        self.assertEqual(c_view["status"], "PARTIALLY_ALLOCATED")

        # Pharmacy C cannot over-offer 25 against remaining 20
        over_c = self.client.post(
            f"/api/redistribution/v2/requests/{req_id}/offers",
            headers=c_h,
            json={"batch_id": c_batch, "offered_quantity": 25},
        )
        self.assertEqual(over_c.status_code, 409)

        # Pharmacy C offers 20 units
        offer_c = self.client.post(
            f"/api/redistribution/v2/requests/{req_id}/offers",
            headers=c_h,
            json={"batch_id": c_batch, "offered_quantity": 20},
        )
        self.assertEqual(offer_c.status_code, 201, offer_c.text)
        alloc_c = offer_c.json()["allocation_id"]

        # Pharmacy A accepts C's offer -> FULLY_ALLOCATED, remaining == 0
        acc_c = self.client.post(
            f"/api/redistribution/v2/allocations/{alloc_c}/accept",
            headers=a_h,
        )
        self.assertEqual(acc_c.status_code, 200, acc_c.text)
        self.assertEqual(acc_c.json()["remaining_quantity"], 0)
        transfer_c = acc_c.json()["transfer_id"]
        self.assertNotEqual(transfer_b, transfer_c)

        # Both pharmacies can communicate via request messages; contacts revealed
        msg_resp = self.client.post(
            f"/api/messages/requests/{req_id}",
            headers=a_h,
            json={"body": "Please include batch temperature note."},
        )
        self.assertEqual(msg_resp.status_code, 201)
        thread = self.client.get(f"/api/messages/requests/{req_id}", headers=b_h)
        self.assertEqual(thread.status_code, 200)
        self.assertTrue(len(thread.json()["messages"]) >= 4)

        # Pharmacy B dispatches 30 units
        disp_b = self.client.post(
            f"/api/redistribution/v2/transfers/{transfer_b}/dispatch",
            headers=b_h,
            json={"dispatched_quantity": 30, "carrier_info": "Express Courier", "tracking_reference": "TRK-B1"},
        )
        self.assertEqual(disp_b.status_code, 200, disp_b.text)
        self.assertEqual(disp_b.json()["status"], "DISPATCHED")

        # Sender B CANNOT confirm recipient receipt
        fake_rcv = self.client.post(
            f"/api/redistribution/v2/transfers/{transfer_b}/confirm-receipt",
            headers=b_h,
            json={"received_quantity": 30},
        )
        self.assertEqual(fake_rcv.status_code, 403)

        # Pharmacy A confirms receipt of 30 units
        rcv_b = self.client.post(
            f"/api/redistribution/v2/transfers/{transfer_b}/confirm-receipt",
            headers=a_h,
            json={"received_quantity": 30},
        )
        self.assertEqual(rcv_b.status_code, 200, rcv_b.text)
        self.assertEqual(rcv_b.json()["transfer_status"], "COMPLETED")

        # Duplicate receipt confirmation rejected
        dup_rcv = self.client.post(
            f"/api/redistribution/v2/transfers/{transfer_b}/confirm-receipt",
            headers=a_h,
            json={"received_quantity": 30},
        )
        self.assertEqual(dup_rcv.status_code, 409)

        # Pharmacy C dispatches 20 units and A confirms 20 units
        self.client.post(
            f"/api/redistribution/v2/transfers/{transfer_c}/dispatch",
            headers=c_h,
            json={"dispatched_quantity": 20},
        )
        rcv_c = self.client.post(
            f"/api/redistribution/v2/transfers/{transfer_c}/confirm-receipt",
            headers=a_h,
            json={"received_quantity": 20},
        )
        self.assertEqual(rcv_c.status_code, 200, rcv_c.text)
        self.assertEqual(rcv_c.json()["transfer_status"], "COMPLETED")

        # Final request status == COMPLETED, received == 50, inventories & movements exact
        detail = self.client.get(f"/api/redistribution/v2/requests/{req_id}", headers=a_h).json()["request"]
        self.assertEqual(detail["status"], "COMPLETED")
        self.assertEqual(detail["received_quantity"], 50)
        self.assertEqual(detail["remaining_quantity"], 0)

        db = self.Session()
        self.assertEqual(db.query(MedicineBatch).filter_by(id=b_batch).one().quantity, 10)
        self.assertEqual(db.query(MedicineBatch).filter_by(id=b_batch).one().reserved_quantity, 0)
        self.assertEqual(db.query(MedicineBatch).filter_by(id=c_batch).one().quantity, 5)
        self.assertEqual(db.query(MedicineBatch).filter_by(id=c_batch).one().reserved_quantity, 0)
        a_total = sum(b.quantity for b in db.query(MedicineBatch).filter_by(organization_id=a_id).all())
        self.assertEqual(a_total, 50)
        db.close()

        # Notifications received
        a_notes = self.client.get("/api/notifications/", headers=a_h).json()
        self.assertTrue(a_notes["unread_count"] >= 1)

    def test_rejection_cancellation_discrepancy_and_guards(self):
        a_id, a_h = self._create_pharmacy("Req Pharm", "req@test.local")
        b_id, b_h = self._create_pharmacy("Sup1 Pharm", "s1@test.local")
        c_id, c_h = self._create_pharmacy("Sup2 Pharm", "s2@test.local")
        _, u_h = self._create_pharmacy("Unverified Pharm", "unv@test.local", verify=False)

        b_batch = self._add_batch(b_id, qty=20, strength="500mg", bnum="S1-1")
        wrong_strength = self._add_batch(b_id, qty=20, strength="250mg", bnum="S1-2")
        c_batch = self._add_batch(c_id, qty=20, strength="500mg", bnum="S2-1")

        # Unverified org cannot create v2 request
        self.assertEqual(
            self.client.post(
                "/api/redistribution/v2/requests",
                headers=u_h,
                json={"medicine_name": "Paracetamol", "requested_quantity": 20},
            ).status_code,
            403,
        )

        req_id = self.client.post(
            "/api/redistribution/v2/requests",
            headers=a_h,
            json={"medicine_name": "Paracetamol", "strength": "500mg", "requested_quantity": 20},
        ).json()["id"]

        # Strength mismatch rejected
        mismatch = self.client.post(
            f"/api/redistribution/v2/requests/{req_id}/offers",
            headers=b_h,
            json={"batch_id": wrong_strength, "offered_quantity": 10},
        )
        self.assertEqual(mismatch.status_code, 400)

        # Two offers for 15 each against 20 remaining
        o1 = self.client.post(
            f"/api/redistribution/v2/requests/{req_id}/offers",
            headers=b_h,
            json={"batch_id": b_batch, "offered_quantity": 15},
        ).json()["allocation_id"]
        o2 = self.client.post(
            f"/api/redistribution/v2/requests/{req_id}/offers",
            headers=c_h,
            json={"batch_id": c_batch, "offered_quantity": 15},
        ).json()["allocation_id"]

        # Rejecting o1 does not reduce remaining
        rej = self.client.post(f"/api/redistribution/v2/allocations/{o1}/reject", headers=a_h)
        self.assertEqual(rej.status_code, 200)
        self.assertEqual(
            self.client.get(f"/api/redistribution/v2/requests/{req_id}", headers=a_h).json()["request"]["remaining_quantity"],
            20,
        )

        # Accept o2 (15) -> cancel releases reservation back to 20
        acc2 = self.client.post(f"/api/redistribution/v2/allocations/{o2}/accept", headers=a_h)
        self.assertEqual(acc2.json()["remaining_quantity"], 5)
        can2 = self.client.post(f"/api/redistribution/v2/allocations/{o2}/cancel", headers=a_h)
        self.assertEqual(can2.json()["remaining_quantity"], 20)
        db = self.Session()
        self.assertEqual(db.query(MedicineBatch).filter_by(id=c_batch).one().reserved_quantity, 0)
        db.close()

        # Partial receipt & discrepancy (damaged/missing)
        o3 = self.client.post(
            f"/api/redistribution/v2/requests/{req_id}/offers",
            headers=b_h,
            json={"batch_id": b_batch, "offered_quantity": 10},
        ).json()["allocation_id"]
        t3 = self.client.post(f"/api/redistribution/v2/allocations/{o3}/accept", headers=a_h).json()["transfer_id"]
        self.client.post(
            f"/api/redistribution/v2/transfers/{t3}/dispatch",
            headers=b_h,
            json={"dispatched_quantity": 10},
        )
        # Receive 6 now (partial)
        r1 = self.client.post(
            f"/api/redistribution/v2/transfers/{t3}/confirm-receipt",
            headers=a_h,
            json={"received_quantity": 6},
        )
        self.assertEqual(r1.json()["transfer_status"], "RECEIVED")
        # Account remaining 4 as 2 damaged + 2 missing -> DISPUTED
        r2 = self.client.post(
            f"/api/redistribution/v2/transfers/{t3}/confirm-receipt",
            headers=a_h,
            json={"received_quantity": 0, "damaged_quantity": 2, "missing_quantity": 2, "discrepancy_notes": "Box crushed"},
        )
        self.assertEqual(r2.json()["transfer_status"], "DISPUTED")
        self.assertEqual(r2.json()["damaged_quantity"], 2)
        self.assertEqual(r2.json()["missing_quantity"], 2)

        # Third-party org cannot read private thread
        self.assertEqual(
            self.client.get(f"/api/messages/requests/{req_id}", headers=u_h).status_code,
            403,
        )


if __name__ == "__main__":
    unittest.main()
