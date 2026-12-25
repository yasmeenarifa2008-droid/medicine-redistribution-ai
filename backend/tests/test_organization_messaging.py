"""Tests for the Central Organization-to-Organization Messaging Workspace."""
import unittest
from datetime import date, timedelta

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models.audit_log  # noqa: F401
import app.models.communication  # noqa: F401
import app.models.coordination  # noqa: F401
import app.models.imports  # noqa: F401
import app.models.medicine  # noqa: F401
import app.models.oxygen  # noqa: F401
import app.models.redistribution  # noqa: F401
import app.models.redistribution_v2  # noqa: F401
import app.models.specialist  # noqa: F401
from app.database import Base, get_db
from app.models.admin import AdminUser
from app.models.audit_log import AuditLog
from app.models.communication import Notification
from app.routes.auth import admin_router, router as auth_router
from app.routes.inventory import router as inventory_router
from app.routes.messages import router as messages_router
from app.routes.oxygen import router as oxygen_router
from app.routes.redistribution_v2 import router as redistribution_v2_router
from app.routes.specialists import router as specialists_router
from app.security import hash_password


class OrganizationMessagingTests(unittest.TestCase):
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
                email="admin@msg.test",
                display_name="Msg Admin",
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
            oxygen_router,
            messages_router,
            specialists_router,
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

        adm = self.client.post(
            "/api/admin/auth/login",
            json={"email": "admin@msg.test", "password": "admin-secret-1234"},
        )
        self.assertEqual(adm.status_code, 200)
        self.admin_h = {"Authorization": f"Bearer {adm.json()['access_token']}"}

    def tearDown(self):
        self.client.close()
        Base.metadata.drop_all(bind=self.engine)
        self.engine.dispose()

    def _register_org(self, email: str, name: str, role: str, verify: bool = True):
        reg = self.client.post(
            "/api/auth/register",
            json={
                "organization_name": name,
                "organization_type": role,
                "role": role,
                "email": email,
                "contact": "9876543210",
                "address": "10 Main Road",
                "city": "Hyderabad",
                "state": "Telangana",
                "country": "India",
                "password": "Password123!",
            },
        )
        self.assertEqual(reg.status_code, 201, reg.text)
        oid = reg.json()["organization_id"]
        if verify:
            self.assertEqual(
                self.client.post(f"/api/admin/organizations/{oid}/verify", headers=self.admin_h).status_code,
                200,
            )
        tok = self.client.post("/api/auth/login", json={"email": email, "password": "Password123!"})
        self.assertEqual(tok.status_code, 200)
        return oid, {"Authorization": f"Bearer {tok.json()['access_token']}"}

    def test_direct_messaging_directory_privacy_unread_and_rbac(self):
        pa_id, pa = self._register_org("pa@msg.test", "Pharmacy A", "PHARMACY")
        hb_id, hb = self._register_org("hb@msg.test", "Hospital B", "HOSPITAL")
        _pc_id, pc = self._register_org("pc@msg.test", "Third Pharmacy", "PHARMACY")
        unv_id, _unv = self._register_org("unv@msg.test", "Pending NGO", "NGO", verify=False)

        # Specialist cannot access org messaging
        sp_reg = self.client.post(
            "/api/specialists/register",
            json={
                "full_name": "Dr. Msg",
                "email": "sp@msg.test",
                "password": "Password123!",
                "medical_registration_number": "REG-M-1",
                "registration_authority": "TSMC",
                "specialty": "Medicine",
                "qualifications": "MBBS",
            },
        )
        self.assertEqual(sp_reg.status_code, 201)
        sp_tok = self.client.post("/api/specialists/login", json={"email": "sp@msg.test", "password": "Password123!"})
        sp_h = {"Authorization": f"Bearer {sp_tok.json()['access_token']}"}
        self.assertIn(self.client.get("/api/messages/conversations", headers=sp_h).status_code, (401, 403))
        self.assertIn(self.client.get("/api/messages/directory", headers=sp_h).status_code, (401, 403))

        # Directory hides private email/phone and flags unverified orgs clearly
        dir_res = self.client.get("/api/messages/directory", headers=pa)
        self.assertEqual(dir_res.status_code, 200)
        entries = dir_res.json()["organizations"]
        ids = {e["id"] for e in entries}
        self.assertNotIn(pa_id, ids)
        self.assertIn(hb_id, ids)
        self.assertIn(unv_id, ids)
        for e in entries:
            self.assertNotIn("email", e)
            self.assertNotIn("contact_email", e)
            self.assertNotIn("phone", e)
            if e["id"] == unv_id:
                self.assertFalse(e["is_verified"])
                self.assertEqual(e["verification_status"], "PENDING")

        # Self-conversation blocked
        self.assertEqual(
            self.client.post("/api/messages/conversations", json={"recipient_organization_id": pa_id}, headers=pa).status_code,
            400,
        )

        # Create direct conversation Pharmacy A -> Hospital B
        c1 = self.client.post(
            "/api/messages/conversations",
            json={"recipient_organization_id": hb_id},
            headers=pa,
        )
        self.assertEqual(c1.status_code, 201, c1.text)
        conv_id = c1.json()["id"]
        self.assertTrue(c1.json()["created"])

        # Reverse creation returns EXACT same conversation (no duplicate!)
        c2 = self.client.post(
            "/api/messages/conversations",
            json={"recipient_organization_id": pa_id},
            headers=hb,
        )
        self.assertEqual(c2.status_code, 201)
        self.assertEqual(c2.json()["id"], conv_id)
        self.assertFalse(c2.json()["created"])

        # Invalid message handling (whitespace / empty / too long)
        self.assertEqual(
            self.client.post(f"/api/messages/conversations/{conv_id}/messages", json={"body": "   "}, headers=pa).status_code,
            422,
        )
        self.assertEqual(
            self.client.post(f"/api/messages/conversations/{conv_id}/messages", json={"body": "a" * 2001}, headers=pa).status_code,
            422,
        )

        # Pharmacy A sends 2 messages
        m1 = self.client.post(
            f"/api/messages/conversations/{conv_id}/messages",
            json={"body": "Hello Hospital B, checking pickup schedule."},
            headers=pa,
        )
        self.assertEqual(m1.status_code, 201, m1.text)
        m2 = self.client.post(
            f"/api/messages/conversations/{conv_id}/messages",
            json={"body": "We can dispatch after 3 PM."},
            headers=pa,
        )
        self.assertEqual(m2.status_code, 201)

        # Immutability: no DELETE / PATCH endpoint exists for messages (404 / 405)
        self.assertIn(self.client.delete(f"/api/messages/conversations/{conv_id}/messages/{m1.json()['id']}", headers=pa).status_code, (404, 405))
        self.assertIn(self.client.patch(f"/api/messages/conversations/{conv_id}/messages/{m1.json()['id']}", json={"body": "edited"}, headers=pa).status_code, (404, 405))

        # Third-party Pharmacy C CANNOT read, send, or mark-read this conversation!
        self.assertEqual(self.client.get(f"/api/messages/conversations/{conv_id}", headers=pc).status_code, 403)
        self.assertEqual(
            self.client.post(f"/api/messages/conversations/{conv_id}/messages", json={"body": "intrude"}, headers=pc).status_code,
            403,
        )
        self.assertEqual(self.client.post(f"/api/messages/conversations/{conv_id}/read", headers=pc).status_code, 403)

        # Hospital B sees exact unread_count == 2, sender sees is_read_by_partner == False
        b_list = self.client.get("/api/messages/conversations", headers=hb).json()
        self.assertEqual(b_list["total_unread"], 2)
        self.assertEqual(b_list["conversations"][0]["unread_count"], 2)

        # Hospital B marks read -> unread == 0 and Pharmacy A sees read receipt True
        rd = self.client.post(f"/api/messages/conversations/{conv_id}/read", headers=hb)
        self.assertEqual(rd.status_code, 200)
        self.assertEqual(rd.json()["unread_count"], 0)
        a_detail = self.client.get(f"/api/messages/conversations/{conv_id}", headers=pa).json()
        self.assertTrue(all(m["is_read_by_partner"] for m in a_detail["messages"]))

        # Notifications & audit logs recorded
        with self.Session() as db:
            notes = db.query(Notification).filter_by(recipient_organization_id=hb_id).all()
            event_types = {n.event_type for n in notes}
            self.assertIn("NEW_CONVERSATION", event_types)
            self.assertIn("ORG_MESSAGE", event_types)
            audits = {a.action for a in db.query(AuditLog).all()}
            self.assertIn("ORG_CONVERSATION_CREATED", audits)
            self.assertIn("ORG_MESSAGE_SENT", audits)

    def test_linked_redistribution_and_oxygen_conversations(self):
        pa_id, pa = self._register_org("reqp@msg.test", "Requester Pharm", "PHARMACY")
        pb_id, pb = self._register_org("supp@msg.test", "Supplier Pharm", "PHARMACY")
        pc_id, pc = self._register_org("outp@msg.test", "Outsider Pharm", "PHARMACY")
        ha_id, ha = self._register_org("ha@msg.test", "Hosp A", "HOSPITAL")
        hb_id, hb = self._register_org("hb@msg.test", "Hosp B", "HOSPITAL")
        hc_id, hc = self._register_org("hc@msg.test", "Hosp C", "HOSPITAL")

        # Supplier adds valid non-expired batch
        batch = self.client.post(
            "/api/inventory/",
            json={
                "medicine_name": "Paracetamol 500mg",
                "manufacturer": "Cipla",
                "batch_number": "PCM-MSG-1",
                "manufacturing_date": str(date.today() - timedelta(days=30)),
                "expiry_date": str(date.today() + timedelta(days=180)),
                "quantity": 100,
            },
            headers=pb,
        )
        self.assertIn(batch.status_code, (200, 201), batch.text)
        batch_id = batch.json()["id"]

        # Requester creates requirement for 40 units (inventory must NOT be deducted!)
        req = self.client.post(
            "/api/redistribution/v2/requests",
            json={"medicine_name": "Paracetamol 500mg", "requested_quantity": 40, "urgency": "HIGH"},
            headers=pa,
        )
        self.assertEqual(req.status_code, 201, req.text)
        req_id = req.json()["id"]

        # Supplier submits offer for 40 units
        off = self.client.post(
            f"/api/redistribution/v2/requests/{req_id}/offers",
            json={"batch_id": batch_id, "offered_quantity": 40},
            headers=pb,
        )
        self.assertEqual(off.status_code, 201, off.text)

        # Third-party Pharmacy C CANNOT open a conversation linked to this request!
        self.assertEqual(
            self.client.post(
                "/api/messages/conversations",
                json={"recipient_organization_id": pa_id, "linked_entity_type": "request", "linked_entity_id": req_id},
                headers=pc,
            ).status_code,
            403,
        )

        # Authorized participants open linked conversation (idempotent!)
        lc1 = self.client.post(
            "/api/messages/conversations",
            json={
                "recipient_organization_id": pb_id,
                "linked_entity_type": "request",
                "linked_entity_id": req_id,
                "initial_message": "Can you share batch storage details?",
            },
            headers=pa,
        )
        self.assertEqual(lc1.status_code, 201, lc1.text)
        self.assertEqual(lc1.json()["conversation_type"], "REDISTRIBUTION_REQUEST")
        self.assertEqual(lc1.json()["linked_summary"]["medicine_name"], "Paracetamol 500mg")

        lc2 = self.client.post(
            "/api/messages/conversations",
            json={
                "recipient_organization_id": pa_id,
                "linked_entity_type": "request",
                "linked_entity_id": req_id,
            },
            headers=pb,
        )
        self.assertEqual(lc2.json()["id"], lc1.json()["id"])

        # Oxygen request linked conversation authorization
        ox_req = self.client.post(
            "/api/oxygen/requests",
            json={
                "cylinder_capacity": "46.7L (Type D)",
                "cylinder_specification": "IS 7285 Medical Oxygen Bullnose Valve",
                "fill_requirement": "FILLED",
                "required_quantity": 4,
            },
            headers=ha,
        )
        ox_id = ox_req.json()["id"]
        av_b = self.client.post(
            "/api/oxygen/availability",
            json={
                "cylinder_capacity": "46.7L (Type D)",
                "cylinder_specification": "IS 7285 Medical Oxygen Bullnose Valve",
                "filled_quantity": 6,
            },
            headers=hb,
        )
        self.client.post(
            f"/api/oxygen/requests/{ox_id}/offers",
            json={"availability_id": av_b.json()["id"], "offered_quantity": 4},
            headers=hb,
        )

        # Outsider hospital C blocked (403); participating A & B succeed
        self.assertEqual(
            self.client.post(
                "/api/messages/conversations",
                json={"recipient_organization_id": ha_id, "linked_entity_type": "oxygen_request", "linked_entity_id": ox_id},
                headers=hc,
            ).status_code,
            403,
        )
        ox_conv = self.client.post(
            "/api/messages/conversations",
            json={"recipient_organization_id": hb_id, "linked_entity_type": "oxygen_request", "linked_entity_id": ox_id},
            headers=ha,
        )
        self.assertEqual(ox_conv.status_code, 201, ox_conv.text)
        self.assertEqual(ox_conv.json()["conversation_type"], "OXYGEN_REQUEST")
        self.assertEqual(ox_conv.json()["linked_summary"]["cylinder_capacity"], "46.7L (Type D)")


if __name__ == "__main__":
    unittest.main()
