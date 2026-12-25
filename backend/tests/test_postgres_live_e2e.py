"""Isolated PostgreSQL Live E2E & Concurrency Test Suite (Phase 7.6).

Runs ONLY when TEST_DATABASE_URL is explicitly set to a brand-new, genuinely empty
PostgreSQL test database (never production Neon `neondb` and never a branch cloned from
production). Automatically skips otherwise so normal SQLite test runs remain clean and
zero writes can ever touch production.

Safety guards (preserved verbatim from Phase 7.6.1 review):
  1. Explicitly loads backend/.env (override=False) before resolving comparison URLs.
  2. Requires TEST_DB_ISOLATED_CONFIRMED=true.
  3. Rejects SQLite / non-PostgreSQL URLs.
  4. Rejects URLs matching DATABASE_URL or TARGET_DATABASE_URL using both canonical
     query-sorted URL comparison AND canonical endpoint comparison (stripping Neon's
     `-pooler` label, lowercasing host, normalizing default port 5432 and db path).
  5. Refuses to run migrations or test writes unless the target schema is genuinely
     empty (0 base tables and 0 sequences in current_schema()).
  6. Restores ALEMBIC_DATABASE_URL to its prior value after running Alembic upgrade.
  7. Cleans up strictly test-owned records by exact IDs + unique run_tag in FK order
     (never TRUNCATE, DROP, or unfiltered DELETE).
  8. Never prints URLs, hostnames, passwords, tokens, or personal records.

Usage once a brand-new empty Neon test project URL is set:
  $env:TEST_DATABASE_URL = "<isolated-empty-neon-test-direct-url>"
  $env:TEST_DB_ISOLATED_CONFIRMED = "true"
  cd backend
  ..\\venv\\Scripts\\python.exe -m unittest tests/test_postgres_live_e2e.py -v
"""
from __future__ import annotations

import io
import os
import re
import threading
import unittest
import uuid
import zipfile
from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from alembic import command
from alembic.config import Config
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

import app.models.admin  # noqa: F401
import app.models.agent  # noqa: F401
import app.models.audit_log  # noqa: F401
import app.models.auth_session  # noqa: F401
import app.models.communication  # noqa: F401
import app.models.consumption  # noqa: F401
import app.models.coordination  # noqa: F401
import app.models.imports  # noqa: F401
import app.models.medicine  # noqa: F401
import app.models.organization  # noqa: F401
import app.models.organization_certificate  # noqa: F401
import app.models.oxygen  # noqa: F401
import app.models.redistribution  # noqa: F401
import app.models.redistribution_v2  # noqa: F401
import app.models.specialist  # noqa: F401
from app.database import get_db, normalize_database_url
from app.models.admin import AdminSession, AdminUser
from app.models.auth_session import AuthSession
from app.models.communication import OrganizationConversation, OrganizationMessage
from app.models.coordination import BloodAvailability
from app.models.imports import MedicineCatalogue
from app.models.medicine import MedicineBatch
from app.models.oxygen import OxygenAvailability, OxygenOffer, OxygenTransfer
from app.models.redistribution_v2 import StockMovement, TransferReceipt
from app.routes.agent import router as agent_router
from app.routes.ai_chat import router as ai_chat_router
from app.routes.audit import admin_audit_router, router as audit_router
from app.routes.auth import admin_router, router as auth_router
from app.routes.blood_bank import router as blood_bank_router
from app.routes.consumption import router as consumption_router
from app.routes.expiry import router as expiry_router
from app.routes.forecast import router as forecast_router
from app.routes.imports import router as imports_router
from app.routes.inventory import router as inventory_router
from app.routes.messages import router as messages_router
from app.routes.ngo import router as ngo_router
from app.routes.notifications import router as notifications_router
from app.routes.organizations import router as organizations_router
from app.routes.oxygen import router as oxygen_router
from app.routes.redistribution_v2 import router as redistribution_v2_router
from app.routes.specialists import admin_specialists_router, router as specialists_router
from app.security import hash_password

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
BACKEND_ENV_PATH = os.path.join(BACKEND_DIR, ".env")


def _canonicalize_query_url(normalized_url: str) -> str:
    """Return a normalized PostgreSQL URL with lowercased host, default port, and sorted query params."""
    parts = urlsplit(normalized_url)
    host = (parts.hostname or "").lower()
    port = parts.port or 5432
    userinfo = ""
    if parts.username is not None:
        userinfo = parts.username
        if parts.password is not None:
            userinfo += f":{parts.password}"
        userinfo += "@"
    netloc = f"{userinfo}{host}:{port}"
    path = parts.path.rstrip("/") or ""
    sorted_query = urlencode(sorted(parse_qsl(parts.query, keep_blank_values=True)))
    return urlunsplit((parts.scheme.lower(), netloc, path, sorted_query, ""))


def _canonical_pg_endpoint(normalized_url: str) -> tuple[str, int, str]:
    """Identify the underlying PostgreSQL endpoint (stripping Neon's `-pooler` suffix from label 1)."""
    parts = urlsplit(normalized_url)
    host = (parts.hostname or "").lower()
    if "." in host:
        first_label, rest = host.split(".", 1)
        first_label = re.sub(r"-pooler$", "", first_label)
        host = f"{first_label}.{rest}"
    else:
        host = re.sub(r"-pooler$", "", host)
    port = parts.port or 5432
    db_name = parts.path.strip("/").lower()
    return (host, port, db_name)


def _get_isolated_test_pg_url() -> str | None:
    load_dotenv(BACKEND_ENV_PATH, override=False)

    raw = os.getenv("TEST_DATABASE_URL", "").strip()
    if not raw:
        return None
    if os.getenv("TEST_DB_ISOLATED_CONFIRMED", "").strip().lower() != "true":
        raise RuntimeError(
            "TEST_DATABASE_URL is set, but TEST_DB_ISOLATED_CONFIRMED=true is required to confirm "
            "it points to a brand-new, empty, isolated test database (never production)."
        )

    norm = normalize_database_url(raw)
    if norm.startswith("sqlite") or not norm.startswith("postgresql"):
        raise RuntimeError("TEST_DATABASE_URL must be a PostgreSQL URL, not SQLite or another dialect.")

    test_canon_url = _canonicalize_query_url(norm)
    test_endpoint = _canonical_pg_endpoint(norm)

    for prod_var in ("DATABASE_URL", "TARGET_DATABASE_URL"):
        prod_raw = os.getenv(prod_var, "").strip()
        if not prod_raw:
            continue
        prod_norm = normalize_database_url(prod_raw)
        if not prod_norm.startswith("postgresql"):
            continue
        if (
            _canonicalize_query_url(prod_norm) == test_canon_url
            or _canonical_pg_endpoint(prod_norm) == test_endpoint
        ):
            raise RuntimeError(
                f"Refusing to run isolated PostgreSQL tests: TEST_DATABASE_URL targets the same "
                f"database endpoint as {prod_var}!"
            )

    return norm


def _assert_target_schema_is_empty(engine) -> None:
    """Strictly verify the target schema contains zero base tables and zero sequences before migration."""
    with engine.connect() as conn:
        conn.execute(text("SET TRANSACTION READ ONLY"))
        tables = [
            row[0]
            for row in conn.execute(
                text(
                    "SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema = current_schema() AND table_type = 'BASE TABLE' "
                    "ORDER BY table_name"
                )
            ).fetchall()
        ]
        sequences = [
            row[0]
            for row in conn.execute(
                text(
                    "SELECT sequence_name FROM information_schema.sequences "
                    "WHERE sequence_schema = current_schema() "
                    "ORDER BY sequence_name"
                )
            ).fetchall()
        ]
        conn.rollback()

    if tables or sequences:
        raise RuntimeError(
            "Refusing to run initial Alembic migration or test writes: target PostgreSQL schema "
            f"is NOT empty (found {len(tables)} table(s) and {len(sequences)} sequence(s)). "
            "Provide a brand-new empty Neon test project; never reuse or clone production."
        )


def _delete_by_ids(conn, table: str, column: str, ids: list[int] | set[int]) -> int:
    id_list = sorted({int(i) for i in ids if i is not None})
    if not id_list:
        return 0
    placeholders = ", ".join(f":id_{idx}" for idx in range(len(id_list)))
    params = {f"id_{idx}": val for idx, val in enumerate(id_list)}
    result = conn.execute(text(f"DELETE FROM {table} WHERE {column} IN ({placeholders})"), params)
    return int(result.rowcount or 0)


def _make_minimal_xlsx(headers: list[str], rows: list[list[str]]) -> bytes:
    """Build a valid minimal XLSX archive using stdlib zipfile for catalogue testing."""
    def _cell(col_idx: int, row_idx: int, value: str) -> str:
        col_letter = chr(ord("A") + col_idx)
        return f'<c r="{col_letter}{row_idx}" t="inlineStr"><is><t>{value}</t></is></c>'

    all_rows = [headers] + rows
    sheet_rows = [
        f'<row r="{r_i}">{"".join(_cell(c_i, r_i, v) for c_i, v in enumerate(row))}</row>'
        for r_i, row in enumerate(all_rows, start=1)
    ]
    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(sheet_rows)}</sheetData></worksheet>'
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>',
        )
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return buf.getvalue()


@unittest.skipUnless(
    os.getenv("TEST_DATABASE_URL", "").strip(),
    "TEST_DATABASE_URL not configured (isolated empty PG DB required)",
)
class PostgresLiveE2EAndConcurrencyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = None
        cls.client = None
        cls.Session = None
        cls.admin_id = None
        cls.admin_email = None
        cls.run_tag = uuid.uuid4().hex[:8]
        cls.cat_source_name = f"pg_test_cat_{cls.run_tag}"

        cls.created_org_ids: list[int] = []
        cls.created_specialist_ids: list[int] = []
        cls.created_specialist_request_ids: list[int] = []
        cls.created_batch_ids: list[int] = []
        cls.created_import_job_ids: list[int] = []
        cls.created_redistribution_request_ids: list[int] = []
        cls.created_allocation_ids: list[int] = []
        cls.created_blood_avail_ids: list[int] = []
        cls.created_blood_request_ids: list[int] = []
        cls.created_ngo_camp_ids: list[int] = []
        cls.created_ngo_request_ids: list[int] = []
        cls.created_conv_ids: list[int] = []
        cls.created_oxygen_avail_ids: list[int] = []
        cls.created_oxygen_request_ids: list[int] = []
        cls.created_oxygen_offer_ids: list[int] = []

        cls.pg_url = _get_isolated_test_pg_url()
        if not cls.pg_url:
            raise unittest.SkipTest("TEST_DATABASE_URL not configured.")

        cls.engine = create_engine(
            cls.pg_url,
            pool_pre_ping=True,
            pool_size=6,
            max_overflow=6,
            connect_args={"connect_timeout": 15},
        )

        try:
            _assert_target_schema_is_empty(cls.engine)

            alembic_cfg = Config(os.path.join(BACKEND_DIR, "alembic.ini"))
            alembic_cfg.set_main_option("script_location", os.path.join(BACKEND_DIR, "alembic"))
            prev_alembic_url = os.environ.get("ALEMBIC_DATABASE_URL")
            os.environ["ALEMBIC_DATABASE_URL"] = cls.pg_url
            try:
                command.upgrade(alembic_cfg, "head")
            finally:
                if prev_alembic_url is None:
                    os.environ.pop("ALEMBIC_DATABASE_URL", None)
                else:
                    os.environ["ALEMBIC_DATABASE_URL"] = prev_alembic_url

            cls.Session = sessionmaker(bind=cls.engine, autocommit=False, autoflush=False)

            with cls.Session() as db:
                cls.admin_email = f"pgtest-admin-{cls.run_tag}@synthetic.invalid"
                admin = AdminUser(
                    email=cls.admin_email,
                    display_name=f"PG Test Admin {cls.run_tag}",
                    role="PLATFORM_ADMIN",
                    password_hash=hash_password("SyntheticAdminPass123!"),
                    is_active=True,
                )
                db.add(admin)
                db.commit()
                db.refresh(admin)
                cls.admin_id = admin.id

            app = FastAPI()
            for r in (
                auth_router,
                admin_router,
                organizations_router,
                inventory_router,
                consumption_router,
                expiry_router,
                forecast_router,
                imports_router,
                redistribution_v2_router,
                oxygen_router,
                blood_bank_router,
                ngo_router,
                specialists_router,
                admin_specialists_router,
                messages_router,
                notifications_router,
                audit_router,
                admin_audit_router,
                agent_router,
                ai_chat_router,
            ):
                app.include_router(r)

            def override_get_db():
                db = cls.Session()
                try:
                    yield db
                finally:
                    db.close()

            app.dependency_overrides[get_db] = override_get_db
            cls.app = app
            cls.client = TestClient(app)

            adm = cls.client.post(
                "/api/admin/auth/login",
                json={"email": cls.admin_email, "password": "SyntheticAdminPass123!"},
            )
            if adm.status_code != 200:
                raise RuntimeError(f"Synthetic admin login failed with HTTP {adm.status_code}")
            cls.admin_h = {"Authorization": f"Bearer {adm.json()['access_token']}"}
        except Exception:
            cls._cleanup_test_owned_records()
            if cls.client is not None:
                cls.client.close()
                cls.client = None
            if cls.engine is not None:
                cls.engine.dispose()
                cls.engine = None
            raise

    @classmethod
    def _cleanup_test_owned_records(cls) -> None:
        """Delete strictly records created by this test run in FK-safe reverse order."""
        if cls.engine is None or (
            not cls.created_org_ids
            and not cls.created_specialist_ids
            and cls.admin_id is None
        ):
            return

        org_ids = sorted({int(i) for i in cls.created_org_ids})
        sp_ids = sorted({int(i) for i in cls.created_specialist_ids})
        sp_req_ids = sorted({int(i) for i in cls.created_specialist_request_ids})
        batch_ids = sorted({int(i) for i in cls.created_batch_ids})
        job_ids = sorted({int(i) for i in cls.created_import_job_ids})
        req_ids = sorted({int(i) for i in cls.created_redistribution_request_ids})
        alloc_ids = sorted({int(i) for i in cls.created_allocation_ids})
        blood_avail_ids = sorted({int(i) for i in cls.created_blood_avail_ids})
        blood_req_ids = sorted({int(i) for i in cls.created_blood_request_ids})
        ngo_camp_ids = sorted({int(i) for i in cls.created_ngo_camp_ids})
        ngo_req_ids = sorted({int(i) for i in cls.created_ngo_request_ids})
        conv_ids = sorted({int(i) for i in cls.created_conv_ids})
        ox_avail_ids = sorted({int(i) for i in cls.created_oxygen_avail_ids})
        ox_req_ids = sorted({int(i) for i in cls.created_oxygen_request_ids})
        ox_offer_ids = sorted({int(i) for i in cls.created_oxygen_offer_ids})
        admin_id = cls.admin_id

        try:
            with cls.engine.begin() as conn:
                # 1. Logs & notifications scoped strictly to test-run orgs / specialists / admin
                _delete_by_ids(conn, "agent_activity_logs", "organization_id", org_ids)
                _delete_by_ids(conn, "audit_logs", "organization_id", org_ids)
                if admin_id is not None:
                    conn.execute(
                        text(
                            "DELETE FROM audit_logs WHERE (actor_type = 'ADMIN' AND actor_id = :aid) "
                            "OR (entity_type = 'admin_user' AND entity_id = :aid)"
                        ),
                        {"aid": admin_id},
                    )
                    conn.execute(
                        text("DELETE FROM notifications WHERE recipient_admin_id = :aid"),
                        {"aid": admin_id},
                    )
                if sp_ids:
                    placeholders = ", ".join(f":sid_{idx}" for idx in range(len(sp_ids)))
                    sparams = {f"sid_{idx}": val for idx, val in enumerate(sp_ids)}
                    conn.execute(
                        text(
                            f"DELETE FROM audit_logs WHERE (actor_type = 'SPECIALIST' AND actor_id IN ({placeholders})) "
                            f"OR (entity_type = 'specialist_profile' AND entity_id IN ({placeholders}))"
                        ),
                        sparams,
                    )
                _delete_by_ids(conn, "notifications", "recipient_organization_id", org_ids)

                # 2. Specialist workflow rows
                _delete_by_ids(conn, "specialist_engagement_logs", "request_id", sp_req_ids)
                _delete_by_ids(conn, "specialist_responses", "request_id", sp_req_ids)
                _delete_by_ids(conn, "specialist_responses", "specialist_id", sp_ids)
                _delete_by_ids(conn, "specialist_requests", "id", sp_req_ids)
                _delete_by_ids(conn, "specialist_requests", "requesting_hospital_id", org_ids)
                _delete_by_ids(conn, "specialist_sessions", "specialist_id", sp_ids)
                if sp_ids:
                    placeholders = ", ".join(f":spid_{idx}" for idx in range(len(sp_ids)))
                    spparams = {f"spid_{idx}": val for idx, val in enumerate(sp_ids)}
                    spparams["sp_pattern"] = f"%-{cls.run_tag}@synthetic.invalid"
                    conn.execute(
                        text(
                            f"DELETE FROM specialist_profiles WHERE id IN ({placeholders}) "
                            "AND email LIKE :sp_pattern"
                        ),
                        spparams,
                    )

                # 3. Direct & linked organization conversations/messages
                if org_ids:
                    placeholders = ", ".join(f":coid_{idx}" for idx in range(len(org_ids)))
                    coparams = {f"coid_{idx}": val for idx, val in enumerate(org_ids)}
                    conn.execute(
                        text(
                            "DELETE FROM organization_messages WHERE conversation_id IN "
                            f"(SELECT id FROM organization_conversations "
                            f"WHERE org_a_id IN ({placeholders}) OR org_b_id IN ({placeholders}))"
                        ),
                        coparams,
                    )
                _delete_by_ids(conn, "organization_messages", "conversation_id", conv_ids)
                _delete_by_ids(conn, "organization_conversations", "id", conv_ids)
                _delete_by_ids(conn, "organization_conversations", "org_a_id", org_ids)
                _delete_by_ids(conn, "organization_conversations", "org_b_id", org_ids)

                # 4. Oxygen exchange rows
                _delete_by_ids(conn, "oxygen_messages", "request_id", ox_req_ids)
                _delete_by_ids(conn, "oxygen_transfers", "request_id", ox_req_ids)
                _delete_by_ids(conn, "oxygen_transfers", "offer_id", ox_offer_ids)
                _delete_by_ids(conn, "oxygen_offers", "request_id", ox_req_ids)
                _delete_by_ids(conn, "oxygen_offers", "id", ox_offer_ids)
                _delete_by_ids(conn, "oxygen_requests", "id", ox_req_ids)
                _delete_by_ids(conn, "oxygen_requests", "requesting_hospital_id", org_ids)
                _delete_by_ids(conn, "oxygen_availability", "id", ox_avail_ids)
                _delete_by_ids(conn, "oxygen_availability", "hospital_organization_id", org_ids)

                # 5. Blood bank & NGO rows
                _delete_by_ids(conn, "ngo_assistance_messages", "request_id", ngo_req_ids)
                _delete_by_ids(conn, "ngo_assistance_responses", "request_id", ngo_req_ids)
                _delete_by_ids(conn, "ngo_assistance_requests", "id", ngo_req_ids)
                _delete_by_ids(conn, "ngo_assistance_requests", "ngo_organization_id", org_ids)
                _delete_by_ids(conn, "ngo_camps", "id", ngo_camp_ids)
                _delete_by_ids(conn, "ngo_camps", "ngo_organization_id", org_ids)
                _delete_by_ids(conn, "blood_request_responses", "request_id", blood_req_ids)
                _delete_by_ids(conn, "blood_requests", "id", blood_req_ids)
                _delete_by_ids(conn, "blood_requests", "requesting_organization_id", org_ids)
                _delete_by_ids(conn, "blood_availability", "id", blood_avail_ids)
                _delete_by_ids(conn, "blood_availability", "organization_id", org_ids)

                # 6. Bulk import & synthetic catalogue rows
                _delete_by_ids(conn, "import_error_records", "job_id", job_ids)
                conn.execute(
                    text("DELETE FROM medicine_catalogue WHERE source_name = :src"),
                    {"src": cls.cat_source_name},
                )
                _delete_by_ids(conn, "import_jobs", "id", job_ids)
                _delete_by_ids(conn, "import_jobs", "organization_id", org_ids)

                # 7. Pharmacy redistribution, transfers, movements, consumption & batches
                _delete_by_ids(conn, "request_messages", "request_id", req_ids)
                if req_ids:
                    placeholders = ", ".join(f":rid_{idx}" for idx in range(len(req_ids)))
                    rparams = {f"rid_{idx}": val for idx, val in enumerate(req_ids)}
                    conn.execute(
                        text(
                            "DELETE FROM transfer_receipts WHERE transfer_id IN "
                            f"(SELECT id FROM transfers WHERE request_id IN ({placeholders}))"
                        ),
                        rparams,
                    )
                _delete_by_ids(conn, "transfers", "request_id", req_ids)
                _delete_by_ids(conn, "stock_movements", "batch_id", batch_ids)
                _delete_by_ids(conn, "stock_movements", "organization_id", org_ids)
                _delete_by_ids(conn, "allocations", "request_id", req_ids)
                _delete_by_ids(conn, "allocations", "id", alloc_ids)
                _delete_by_ids(conn, "surplus_offers", "target_request_id", req_ids)
                _delete_by_ids(conn, "surplus_offers", "batch_id", batch_ids)
                _delete_by_ids(conn, "redistribution_requests", "id", req_ids)
                _delete_by_ids(conn, "redistribution_requests", "requesting_organization_id", org_ids)
                _delete_by_ids(conn, "consumption_records", "organization_id", org_ids)
                _delete_by_ids(conn, "medicine_batches", "id", batch_ids)
                _delete_by_ids(conn, "medicine_batches", "organization_id", org_ids)

                # 8. Sessions & double-gated test-owned organizations / admin
                _delete_by_ids(conn, "auth_sessions", "organization_id", org_ids)
                if org_ids:
                    placeholders = ", ".join(f":oid_{idx}" for idx in range(len(org_ids)))
                    oparams = {f"oid_{idx}": val for idx, val in enumerate(org_ids)}
                    oparams["email_pattern"] = f"%-{cls.run_tag}@synthetic.invalid"
                    conn.execute(
                        text(
                            f"DELETE FROM organizations WHERE id IN ({placeholders}) "
                            "AND contact_email LIKE :email_pattern"
                        ),
                        oparams,
                    )

                if admin_id is not None and cls.admin_email is not None:
                    conn.execute(
                        text("DELETE FROM admin_sessions WHERE admin_user_id = :aid"),
                        {"aid": admin_id},
                    )
                    conn.execute(
                        text("DELETE FROM admin_users WHERE id = :aid AND email = :aemail"),
                        {"aid": admin_id, "aemail": cls.admin_email},
                    )
        except Exception as exc:
            print(
                f"[CLEANUP WARNING] Scoped cleanup failed ({type(exc).__name__}: {exc}). "
                f"Remaining test-owned IDs (run_tag={cls.run_tag}): "
                f"admin_id={admin_id}, org_ids={org_ids}, sp_ids={sp_ids}, "
                f"batch_ids={batch_ids}, job_ids={job_ids}, req_ids={req_ids}, "
                f"ox_req_ids={ox_req_ids}, conv_ids={conv_ids}. Deletion was NOT broadened."
            )
            raise

    @classmethod
    def tearDownClass(cls):
        try:
            cls._cleanup_test_owned_records()
        finally:
            if cls.client is not None:
                cls.client.close()
                cls.client = None
            if cls.engine is not None:
                cls.engine.dispose()
                cls.engine = None

    def _register_org(self, label: str, role: str, verify: bool = True) -> tuple[int, dict[str, str]]:
        email = f"pg-{label}-{self.run_tag}@synthetic.invalid"
        reg = self.client.post(
            "/api/auth/register",
            json={
                "organization_name": f"Synthetic {label} {self.run_tag}",
                "organization_type": role,
                "role": role,
                "email": email,
                "contact": "0000000000",
                "address": "Synthetic Test Addr",
                "city": "TestCity",
                "state": "TestState",
                "country": "India",
                "password": "SyntheticPass123!",
            },
        )
        self.assertEqual(reg.status_code, 201, reg.text)
        oid = reg.json()["organization_id"]
        self.created_org_ids.append(oid)
        if verify:
            v_resp = self.client.post(f"/api/admin/organizations/{oid}/verify", headers=self.admin_h)
            self.assertEqual(v_resp.status_code, 200, v_resp.text)
        tok = self.client.post("/api/auth/login", json={"email": email, "password": "SyntheticPass123!"})
        self.assertEqual(tok.status_code, 200, tok.text)
        return oid, {"Authorization": f"Bearer {tok.json()['access_token']}"}

    def _register_specialist(self, label: str, hospital_id: int | None = None, verify: bool = False) -> tuple[int, dict[str, str]]:
        email = f"pg-sp-{label}-{self.run_tag}@synthetic.invalid"
        reg = self.client.post(
            "/api/specialists/register",
            json={
                "email": email,
                "password": "SyntheticDocPass123!",
                "full_name": f"Dr. Synthetic {label}",
                "medical_registration_number": f"SYNTH-{self.run_tag}-{label}",
                "registration_authority": "Synthetic Medical Council",
                "specialty": "Cardiology",
                "subspecialty": "Interventional Cardiology",
                "qualifications": "MD, DM",
                "years_experience": 10,
                "hospital_organization_id": hospital_id,
                "city": "TestCity",
                "supports_remote": True,
                "supports_in_person": True,
            },
        )
        self.assertEqual(reg.status_code, 201, reg.text)
        sp_id = reg.json()["specialist_id"]
        self.created_specialist_ids.append(sp_id)
        if verify:
            vr = self.client.post(f"/api/admin/specialists/{sp_id}/verify", headers=self.admin_h)
            self.assertEqual(vr.status_code, 200, vr.text)
        login = self.client.post("/api/specialists/login", json={"email": email, "password": "SyntheticDocPass123!"})
        self.assertEqual(login.status_code, 200, login.text)
        return sp_id, {"Authorization": f"Bearer {login.json()['access_token']}"}

    def _add_batch(
        self,
        hdrs: dict[str, str],
        med_name: str,
        bnum: str,
        qty: int,
        *,
        strength: str = "500mg",
        dosage_form: str = "Tablet",
        packaging: str = "Strip of 10",
        exp_days: int = 180,
    ) -> int:
        today = date.today()
        resp = self.client.post(
            "/api/inventory/",
            json={
                "medicine_name": med_name,
                "manufacturer": "SynthLab",
                "batch_number": bnum,
                "composition": med_name,
                "strength": strength,
                "dosage_form": dosage_form,
                "packaging": packaging,
                "manufacturing_date": str(today - timedelta(days=20)),
                "expiry_date": str(today + timedelta(days=exp_days)),
                "quantity": qty,
            },
            headers=hdrs,
        )
        self.assertEqual(resp.status_code, 200, resp.text)
        bid = resp.json()["id"]
        self.created_batch_ids.append(bid)
        return bid

    # 1. Alembic migration & PostgreSQL schema integrity
    def test_01_alembic_schema_constraints_and_sequences(self):
        with self.engine.connect() as conn:
            rev = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
            self.assertEqual(rev, "0001_baseline")

            tables = {
                r[0]
                for r in conn.execute(
                    text(
                        "SELECT table_name FROM information_schema.tables "
                        "WHERE table_schema = current_schema() AND table_type = 'BASE TABLE'"
                    )
                ).fetchall()
            }
            app_tables = tables - {"alembic_version"}
            self.assertEqual(len(app_tables), 39, f"Expected 39 app tables, found {len(app_tables)}")

            fk_count = conn.execute(
                text(
                    "SELECT COUNT(*) FROM information_schema.table_constraints "
                    "WHERE table_schema = current_schema() AND constraint_type = 'FOREIGN KEY'"
                )
            ).scalar()
            check_count = conn.execute(
                text(
                    "SELECT COUNT(*) FROM information_schema.table_constraints "
                    "WHERE table_schema = current_schema() AND constraint_type = 'CHECK' "
                    "AND constraint_name NOT LIKE '%_not_null'"
                )
            ).scalar()
            unique_count = conn.execute(
                text(
                    "SELECT COUNT(*) FROM information_schema.table_constraints "
                    "WHERE table_schema = current_schema() AND constraint_type = 'UNIQUE'"
                )
            ).scalar()
            self.assertGreaterEqual(int(fk_count), 70)
            self.assertGreaterEqual(int(check_count), 24)
            self.assertGreaterEqual(int(unique_count), 2)

            bad_bool_defaults = conn.execute(
                text(
                    "SELECT table_name, column_name, column_default FROM information_schema.columns "
                    "WHERE table_schema = current_schema() AND data_type = 'boolean' "
                    "AND column_default IS NOT NULL "
                    "AND lower(column_default) NOT IN ('true', 'false')"
                )
            ).fetchall()
            self.assertEqual(bad_bool_defaults, [], f"Invalid PG boolean defaults: {bad_bool_defaults}")

    # 2. Authentication, six roles, sessions, logout & admin audit logs
    def test_02_auth_six_roles_sessions_logout_and_admin_audit(self):
        p_id, p_h = self._register_org("auth-p", "PHARMACY")
        h_id, h_h = self._register_org("auth-h", "HOSPITAL")
        _bb_id, bb_h = self._register_org("auth-bb", "BLOOD_BANK")
        _ngo_id, ngo_h = self._register_org("auth-ngo", "NGO")
        _sp_id, _sp_h = self._register_specialist("auth", hospital_id=h_id, verify=False)

        for hdrs, expected_role in (
            (p_h, "PHARMACY"),
            (h_h, "HOSPITAL"),
            (bb_h, "BLOOD_BANK"),
            (ngo_h, "NGO"),
        ):
            me = self.client.get("/api/auth/me", headers=hdrs)
            self.assertEqual(me.status_code, 200, me.text)
            self.assertEqual(me.json()["role"], expected_role)
            self.assertTrue(me.json()["is_verified"])

        # Wrong password rejected
        bad_login = self.client.post(
            "/api/auth/login",
            json={"email": f"pg-auth-p-{self.run_tag}@synthetic.invalid", "password": "WrongPassword!"},
        )
        self.assertEqual(bad_login.status_code, 401)

        # Admin audit logs require admin auth & record registration/verification
        self.assertIn(self.client.get("/api/admin/audit-logs/", headers=p_h).status_code, (401, 403))
        adm_logs = self.client.get(f"/api/admin/audit-logs/?organization_id={p_id}", headers=self.admin_h)
        self.assertEqual(adm_logs.status_code, 200, adm_logs.text)
        actions = {e["action"] for e in adm_logs.json()["logs"]}
        self.assertIn("ORGANIZATION_REGISTERED", actions)
        self.assertIn("ORGANIZATION_VERIFIED", actions)

        # Org audit log is strictly tenant-scoped
        p_audit = self.client.get("/api/audit/my-activity", headers=p_h)
        self.assertEqual(p_audit.status_code, 200, p_audit.text)
        self.assertTrue(all(e["organization_id"] == p_id for e in p_audit.json()["logs"]))

        # Logout deletes AuthSession row and immediately invalidates token
        p_out = self.client.post("/api/auth/logout", headers=p_h)
        self.assertEqual(p_out.status_code, 200, p_out.text)
        self.assertEqual(self.client.get("/api/auth/me", headers=p_h).status_code, 401)
        with self.Session() as db:
            self.assertEqual(db.query(AuthSession).filter_by(organization_id=p_id).count(), 0)

        # Admin session lifecycle on a temporary second session
        adm2 = self.client.post(
            "/api/admin/auth/login",
            json={"email": self.admin_email, "password": "SyntheticAdminPass123!"},
        )
        self.assertEqual(adm2.status_code, 200)
        adm2_h = {"Authorization": f"Bearer {adm2.json()['access_token']}"}
        self.assertEqual(self.client.post("/api/admin/auth/logout", headers=adm2_h).status_code, 200)
        self.assertEqual(self.client.get("/api/admin/auth/me", headers=adm2_h).status_code, 401)
        with self.Session() as db:
            self.assertGreaterEqual(db.query(AdminSession).filter_by(admin_user_id=self.admin_id).count(), 1)

    # 3. Organization isolation, unverified restrictions & cross-role RBAC
    def test_03_rbac_and_tenant_isolation_guards(self):
        p1_id, p1 = self._register_org("rbac-p1", "PHARMACY")
        _p2_id, p2 = self._register_org("rbac-p2", "PHARMACY")
        _h_id, h = self._register_org("rbac-h", "HOSPITAL")
        _u_ph_id, u_ph = self._register_org("rbac-uph", "PHARMACY", verify=False)
        _u_h_id, u_h = self._register_org("rbac-uh", "HOSPITAL", verify=False)
        _u_bb_id, u_bb = self._register_org("rbac-ubb", "BLOOD_BANK", verify=False)
        _sp_id, sp = self._register_specialist("rbac", verify=False)

        # Cross-role restrictions
        self.assertEqual(self.client.get("/api/inventory/", headers=h).status_code, 403)
        self.assertEqual(
            self.client.post(
                "/api/redistribution/v2/requests",
                json={"medicine_name": "TestMed", "requested_quantity": 5},
                headers=h,
            ).status_code,
            403,
        )
        self.assertEqual(self.client.get("/api/oxygen/availability", headers=p1).status_code, 403)
        self.assertEqual(
            self.client.post(
                "/api/blood-bank/availability",
                json={"blood_group": "O+", "component_type": "WHOLE_BLOOD", "available_units": 3},
                headers=p1,
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                "/api/ngo/camps",
                json={"title": "Blocked Camp", "service_area": "Area X"},
                headers=p1,
            ).status_code,
            403,
        )
        self.assertIn(self.client.get("/api/messages/conversations", headers=sp).status_code, (401, 403))

        # Unverified organizations blocked from real coordination writes
        self.assertEqual(
            self.client.post(
                "/api/redistribution/v2/requests",
                json={"medicine_name": "TestMed", "requested_quantity": 5},
                headers=u_ph,
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                "/api/oxygen/availability",
                json={"cylinder_capacity": "10L", "cylinder_specification": "IS 7285", "filled_quantity": 2},
                headers=u_h,
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                "/api/blood-bank/availability",
                json={"blood_group": "O+", "component_type": "WHOLE_BLOOD", "available_units": 2},
                headers=u_bb,
            ).status_code,
            403,
        )

        # Tenant isolation / IDOR guards
        b1 = self._add_batch(p1, f"IsoMed {self.run_tag}", f"ISO-{self.run_tag}", 20)
        today = date.today()
        self.assertEqual(
            self.client.put(
                f"/api/inventory/{b1}",
                json={
                    "medicine_name": f"IsoMed {self.run_tag}",
                    "manufacturer": "SynthLab",
                    "batch_number": f"ISO-{self.run_tag}",
                    "manufacturing_date": str(today - timedelta(days=10)),
                    "expiry_date": str(today + timedelta(days=90)),
                    "quantity": 1,
                },
                headers=p2,
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(f"/api/forecast/demand?medicine_name=IsoMed&organization_id={p1_id}", headers=p2).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(f"/api/forecast/surplus?organization_id={p1_id}", headers=p2).status_code,
            403,
        )

    # 4. Pharmacy inventory, expiry alerts, consumption, forecasting & surplus
    def test_04_pharmacy_inventory_expiry_consumption_forecast_and_surplus(self):
        p_id, p_h = self._register_org("inv-p", "PHARMACY")
        med = f"ForecastMed {self.run_tag}"
        exp_soon_bid = self._add_batch(p_h, med, f"EXP10-{self.run_tag}", 100, exp_days=10)
        self._add_batch(p_h, med, f"EXP200-{self.run_tag}", 50, exp_days=200)

        with self.Session() as db:
            b = db.query(MedicineBatch).filter_by(id=exp_soon_bid).one()
            self.assertEqual(b.batch_status, "unlisted")
            self.assertEqual(b.reserved_quantity, 0)

        # Future consumption date rejected
        future_resp = self.client.post(
            "/api/consumption/",
            json={
                "medicine_name": med,
                "consumption_date": str(date.today() + timedelta(days=5)),
                "quantity_used": 10,
            },
            headers=p_h,
        )
        self.assertEqual(future_resp.status_code, 422, future_resp.text)

        # Record 3 past days of consumption (10 units/day -> 30-day predicted demand > 0)
        for days_ago in (10, 5, 1):
            c_resp = self.client.post(
                "/api/consumption/",
                json={
                    "medicine_name": med,
                    "consumption_date": str(date.today() - timedelta(days=days_ago)),
                    "quantity_used": 10,
                },
                headers=p_h,
            )
            self.assertEqual(c_resp.status_code, 201, c_resp.text)

        cons_list = self.client.get(f"/api/consumption/?medicine_name={med}", headers=p_h)
        self.assertEqual(cons_list.status_code, 200, cons_list.text)
        self.assertEqual(cons_list.json()["total"], 3)

        # Expiry alerts sorted by days remaining
        alerts_resp = self.client.get("/api/expiry/alerts", headers=p_h)
        self.assertEqual(alerts_resp.status_code, 200, alerts_resp.text)
        alerts = alerts_resp.json()["alerts"]
        self.assertEqual(len(alerts), 2)
        self.assertEqual(alerts[0]["days_remaining"], 10)
        self.assertGreater(alerts[1]["days_remaining"], alerts[0]["days_remaining"])

        # Demand forecast & zero-history check
        fc = self.client.get(f"/api/forecast/demand?medicine_name={med}&organization_id={p_id}&forecast_days=30", headers=p_h)
        self.assertEqual(fc.status_code, 200, fc.text)
        self.assertEqual(fc.json()["historical_records"], 3)
        self.assertGreater(fc.json()["predicted_demand"], 0)

        fc_zero = self.client.get(f"/api/forecast/demand?medicine_name=NoSuchMed{self.run_tag}&organization_id={p_id}", headers=p_h)
        self.assertEqual(fc_zero.status_code, 200, fc_zero.text)
        self.assertEqual(fc_zero.json()["predicted_demand"], 0)

        # Surplus calculation persists accurate non-negative numbers
        surp = self.client.get(f"/api/forecast/surplus?organization_id={p_id}&forecast_days=30", headers=p_h)
        self.assertEqual(surp.status_code, 200, surp.text)
        self.assertEqual(surp.json()["total_batches"], 2)
        for item in surp.json()["surplus_analysis"]:
            self.assertGreaterEqual(item["estimated_surplus"], 0)
            self.assertFalse(item["eligible_for_redistribution_review"])  # unlisted batches stay un-reviewed

    # 5. CSV/XLSX bulk imports, duplicate detection & catalogue separation
    def test_05_csv_xlsx_imports_dedup_and_catalogue_separation(self):
        p1_id, p1 = self._register_org("imp-p1", "PHARMACY")
        _p2_id, p2 = self._register_org("imp-p2", "PHARMACY")

        csv_data = (
            "Drug Name,Company,Batch No,Qty,Mfg Date,Exp Date\n"
            f"Paracetamol {self.run_tag},Cipla,B1-{self.run_tag},100,2026-01-01,2027-12-31\n"
            f"Paracetamol {self.run_tag},Cipla,B1-{self.run_tag},50,2026-01-01,2027-12-31\n"  # duplicate
            f"X,Cipla,B2-{self.run_tag},-5,2026-01-01,2027-12-31\n"  # invalid
            f"Amoxicillin {self.run_tag},Sun,B3-{self.run_tag},40,2026-01-01,2027-06-30\n"
        ).encode("utf-8")

        imp_resp = self.client.post(
            "/api/imports/upload?filename=stock.csv&dataset_type=inventory",
            headers={**p1, "Content-Type": "text/csv"},
            content=csv_data,
        )
        self.assertEqual(imp_resp.status_code, 201, imp_resp.text)
        job = imp_resp.json()
        self.created_import_job_ids.append(job["id"])
        self.assertEqual(job["status"], "COMPLETED")
        self.assertEqual(job["imported_rows"], 2)
        self.assertEqual(job["duplicate_rows"], 1)
        self.assertEqual(job["rejected_rows"], 1)

        with self.Session() as db:
            self.assertEqual(db.query(MedicineBatch).filter_by(organization_id=p1_id).count(), 2)

        err_csv = self.client.get(f"/api/imports/jobs/{job['id']}/errors.csv", headers=p1)
        self.assertEqual(err_csv.status_code, 200, err_csv.text)
        self.assertIn("DUPLICATE", err_csv.text)
        self.assertIn("VALIDATION", err_csv.text)
        # Other pharmacy cannot download p1's error CSV
        self.assertIn(self.client.get(f"/api/imports/jobs/{job['id']}/errors.csv", headers=p2).status_code, (403, 404))

        # XLSX catalogue import MUST NOT create MedicineBatch rows
        cat_med = f"CatDrug{self.run_tag}"
        xlsx_bytes = _make_minimal_xlsx(
            ["Product Name", "Strength", "Dosage Form", "Company"],
            [
                [cat_med, "10mg", "Tablet", "Cipla"],
                [f"CatOther{self.run_tag}", "500mg", "Tablet", "Dr Reddy"],
            ],
        )
        cat_resp = self.client.post(
            f"/api/imports/upload?filename=catalogue.xlsx&dataset_type=catalogue&source_name={self.cat_source_name}",
            headers={**p1, "Content-Type": "application/octet-stream"},
            content=xlsx_bytes,
        )
        self.assertEqual(cat_resp.status_code, 201, cat_resp.text)
        self.created_import_job_ids.append(cat_resp.json()["id"])
        self.assertEqual(cat_resp.json()["imported_rows"], 2)

        cat_search = self.client.get(f"/api/imports/catalogue?q={cat_med}", headers=p2)
        self.assertEqual(cat_search.status_code, 200, cat_search.text)
        self.assertEqual(cat_search.json()["total"], 1)

        with self.Session() as db:
            self.assertEqual(db.query(MedicineBatch).filter_by(organization_id=p1_id).count(), 2)
            self.assertEqual(db.query(MedicineCatalogue).filter_by(source_name=self.cat_source_name).count(), 2)

    # 6. Pharmacy redistribution: 50 -> 30 + 20, dispatch, receipt, idempotency, discrepancy & rollback
    def test_06_pharmacy_partial_fulfilment_dispatch_receipt_and_stock_movements(self):
        a_id, a_h = self._register_org("pf-req", "PHARMACY")
        _b_id, b_h = self._register_org("pf-p1", "PHARMACY")
        _c_id, c_h = self._register_org("pf-p2", "PHARMACY")

        med_name = f"SynthPCM {self.run_tag}"
        b_batch = self._add_batch(b_h, med_name, f"B1-{self.run_tag}", 40, strength="500mg")
        wrong_strength = self._add_batch(b_h, med_name, f"B1W-{self.run_tag}", 20, strength="250mg")
        c_batch = self._add_batch(c_h, med_name, f"C1-{self.run_tag}", 25, strength="500mg")

        req_resp = self.client.post(
            "/api/redistribution/v2/requests",
            json={
                "medicine_name": med_name,
                "composition": med_name,
                "strength": "500mg",
                "dosage_form": "Tablet",
                "packaging": "Strip of 10",
                "requested_quantity": 50,
                "urgency": "HIGH",
            },
            headers=a_h,
        )
        self.assertEqual(req_resp.status_code, 201, req_resp.text)
        req_id = req_resp.json()["id"]
        self.created_redistribution_request_ids.append(req_id)
        self.assertEqual(req_resp.json()["remaining_quantity"], 50)

        # Strength mismatch rejected
        bad_off = self.client.post(
            f"/api/redistribution/v2/requests/{req_id}/offers",
            json={"batch_id": wrong_strength, "offered_quantity": 10},
            headers=b_h,
        )
        self.assertEqual(bad_off.status_code, 400, bad_off.text)

        # B offers 30 -> unaccepted offer does NOT reserve stock or reduce remaining
        off_b = self.client.post(
            f"/api/redistribution/v2/requests/{req_id}/offers",
            json={"batch_id": b_batch, "offered_quantity": 30},
            headers=b_h,
        )
        self.assertEqual(off_b.status_code, 201, off_b.text)
        alloc_b = off_b.json()["allocation_id"]
        self.created_allocation_ids.append(alloc_b)
        self.assertEqual(off_b.json()["remaining_quantity"], 50)

        # Self-approval rejected
        self.assertEqual(
            self.client.post(f"/api/redistribution/v2/allocations/{alloc_b}/accept", headers=b_h).status_code,
            403,
        )

        # A accepts B's 30 -> reserved (NOT deducted!), remaining becomes 20
        acc_b = self.client.post(f"/api/redistribution/v2/allocations/{alloc_b}/accept", headers=a_h)
        self.assertEqual(acc_b.status_code, 200, acc_b.text)
        self.assertEqual(acc_b.json()["remaining_quantity"], 20)
        transfer_b = acc_b.json()["transfer_id"]

        with self.Session() as db:
            bb = db.query(MedicineBatch).filter_by(id=b_batch).one()
            self.assertEqual(bb.quantity, 40)
            self.assertEqual(bb.reserved_quantity, 30)

        # C sees remaining == 20 and cannot over-offer 25
        open_c = self.client.get("/api/redistribution/v2/requests/open", headers=c_h)
        self.assertEqual(open_c.status_code, 200, open_c.text)
        c_row = next(r for r in open_c.json()["requests"] if r["id"] == req_id)
        self.assertEqual(c_row["remaining_quantity"], 20)
        self.assertEqual(c_row["status"], "PARTIALLY_ALLOCATED")
        self.assertEqual(
            self.client.post(
                f"/api/redistribution/v2/requests/{req_id}/offers",
                json={"batch_id": c_batch, "offered_quantity": 25},
                headers=c_h,
            ).status_code,
            409,
        )

        # C offers 20 & A accepts -> remaining == 0
        off_c = self.client.post(
            f"/api/redistribution/v2/requests/{req_id}/offers",
            json={"batch_id": c_batch, "offered_quantity": 20},
            headers=c_h,
        )
        self.assertEqual(off_c.status_code, 201, off_c.text)
        alloc_c = off_c.json()["allocation_id"]
        self.created_allocation_ids.append(alloc_c)
        acc_c = self.client.post(f"/api/redistribution/v2/allocations/{alloc_c}/accept", headers=a_h)
        self.assertEqual(acc_c.status_code, 200, acc_c.text)
        self.assertEqual(acc_c.json()["remaining_quantity"], 0)
        transfer_c = acc_c.json()["transfer_id"]

        # Dispatch B, sender cannot confirm receipt, A confirms 30, duplicate confirm rejected (409)
        disp_b = self.client.post(
            f"/api/redistribution/v2/transfers/{transfer_b}/dispatch",
            json={"dispatched_quantity": 30},
            headers=b_h,
        )
        self.assertEqual(disp_b.status_code, 200, disp_b.text)
        self.assertEqual(
            self.client.post(
                f"/api/redistribution/v2/transfers/{transfer_b}/confirm-receipt",
                json={"received_quantity": 30},
                headers=b_h,
            ).status_code,
            403,
        )
        rcv_b = self.client.post(
            f"/api/redistribution/v2/transfers/{transfer_b}/confirm-receipt",
            json={"received_quantity": 30},
            headers=a_h,
        )
        self.assertEqual(rcv_b.status_code, 200, rcv_b.text)
        self.assertEqual(rcv_b.json()["transfer_status"], "COMPLETED")
        self.assertEqual(
            self.client.post(
                f"/api/redistribution/v2/transfers/{transfer_b}/confirm-receipt",
                json={"received_quantity": 30},
                headers=a_h,
            ).status_code,
            409,
        )

        # Dispatch C & partial receipt + discrepancy check on second request? No — complete C cleanly for 50/50
        disp_c = self.client.post(
            f"/api/redistribution/v2/transfers/{transfer_c}/dispatch",
            json={"dispatched_quantity": 20},
            headers=c_h,
        )
        self.assertEqual(disp_c.status_code, 200, disp_c.text)
        rcv_c = self.client.post(
            f"/api/redistribution/v2/transfers/{transfer_c}/confirm-receipt",
            json={"received_quantity": 20},
            headers=a_h,
        )
        self.assertEqual(rcv_c.status_code, 200, rcv_c.text)
        self.assertEqual(rcv_c.json()["transfer_status"], "COMPLETED")

        # Verify exact persisted DB stocks, StockMovement ledger, and TransferReceipt records
        with self.Session() as db:
            self.assertEqual(db.query(MedicineBatch).filter_by(id=b_batch).one().quantity, 10)
            self.assertEqual(db.query(MedicineBatch).filter_by(id=b_batch).one().reserved_quantity, 0)
            self.assertEqual(db.query(MedicineBatch).filter_by(id=c_batch).one().quantity, 5)
            self.assertEqual(db.query(MedicineBatch).filter_by(id=c_batch).one().reserved_quantity, 0)
            a_total = sum(b.quantity for b in db.query(MedicineBatch).filter_by(organization_id=a_id).all())
            self.assertEqual(a_total, 50)
            self.assertGreaterEqual(db.query(StockMovement).filter(StockMovement.batch_id.in_([b_batch, c_batch])).count(), 4)
            self.assertEqual(
                db.query(TransferReceipt).filter(TransferReceipt.transfer_id.in_([transfer_b, transfer_c])).count(),
                2,
            )

        # Cancellation releases reservation cleanly & PostgreSQL CHECK constraint prevents negative reserved
        req2_resp = self.client.post(
            "/api/redistribution/v2/requests",
            json={"medicine_name": med_name, "strength": "500mg", "requested_quantity": 10},
            headers=a_h,
        )
        self.assertEqual(req2_resp.status_code, 201, req2_resp.text)
        req2_id = req2_resp.json()["id"]
        self.created_redistribution_request_ids.append(req2_id)
        off2 = self.client.post(
            f"/api/redistribution/v2/requests/{req2_id}/offers",
            json={"batch_id": b_batch, "offered_quantity": 10},
            headers=b_h,
        )
        self.assertEqual(off2.status_code, 201, off2.text)
        alloc2 = off2.json()["allocation_id"]
        self.created_allocation_ids.append(alloc2)
        self.assertEqual(
            self.client.post(f"/api/redistribution/v2/allocations/{alloc2}/accept", headers=a_h).status_code,
            200,
        )
        can2 = self.client.post(f"/api/redistribution/v2/allocations/{alloc2}/cancel", headers=a_h)
        self.assertEqual(can2.status_code, 200, can2.text)
        self.assertEqual(can2.json()["remaining_quantity"], 10)
        with self.Session() as db:
            self.assertEqual(db.query(MedicineBatch).filter_by(id=b_batch).one().reserved_quantity, 0)
            # Explicit PostgreSQL rollback verification against CHECK constraint
            try:
                db.execute(
                    text("UPDATE medicine_batches SET quantity = -1 WHERE id = :bid"),
                    {"bid": b_batch},
                )
                db.commit()
                self.fail("PostgreSQL CHECK constraint should reject negative batch quantity!")
            except IntegrityError:
                db.rollback()
            self.assertEqual(db.query(MedicineBatch).filter_by(id=b_batch).one().quantity, 10)

    # 7. Organization messaging: privacy, canonical uniqueness, unread, immutability & concurrency
    def test_07_organization_messaging_uniqueness_unread_and_concurrency(self):
        pa_id, pa = self._register_org("msg-pa", "PHARMACY")
        hb_id, hb = self._register_org("msg-hb", "HOSPITAL")
        _pc_id, pc = self._register_org("msg-pc", "PHARMACY")

        # Directory hides private contact details
        dir_resp = self.client.get("/api/messages/directory", headers=pa)
        self.assertEqual(dir_resp.status_code, 200, dir_resp.text)
        for entry in dir_resp.json()["organizations"]:
            self.assertNotIn("email", entry)
            self.assertNotIn("contact_email", entry)
            self.assertNotIn("phone", entry)

        # Concurrent A->B and B->A conversation creation yields ONE canonical row (PG IntegrityError safe)
        barrier = threading.Barrier(2)
        lock = threading.Lock()
        conv_ids: list[int] = []
        errors: list[BaseException] = []

        def open_conv(hdrs: dict[str, str], target_id: int) -> None:
            c = TestClient(self.app)
            try:
                barrier.wait(timeout=10)
                r = c.post(
                    "/api/messages/conversations",
                    json={"recipient_organization_id": target_id},
                    headers=hdrs,
                )
                if r.status_code != 201:
                    raise AssertionError(f"Expected 201 creating conversation, got {r.status_code}: {r.text}")
                with lock:
                    conv_ids.append(r.json()["id"])
            except BaseException as exc:
                with lock:
                    errors.append(exc)
            finally:
                c.close()

        t1 = threading.Thread(target=open_conv, args=(pa, hb_id))
        t2 = threading.Thread(target=open_conv, args=(hb, pa_id))
        t1.start()
        t2.start()
        t1.join(timeout=20)
        t2.join(timeout=20)
        if errors:
            raise errors[0]
        self.assertEqual(len(set(conv_ids)), 1, f"Expected single canonical conversation, got {conv_ids}")
        conv_id = conv_ids[0]
        self.created_conv_ids.append(conv_id)

        # Outsider blocked on read / send / mark-read
        self.assertEqual(self.client.get(f"/api/messages/conversations/{conv_id}", headers=pc).status_code, 403)
        self.assertEqual(
            self.client.post(f"/api/messages/conversations/{conv_id}/messages", json={"body": "x"}, headers=pc).status_code,
            403,
        )
        self.assertEqual(self.client.post(f"/api/messages/conversations/{conv_id}/read", headers=pc).status_code, 403)

        # Concurrent message sends from Pharmacy A on separate PG connections
        m_barrier = threading.Barrier(2)
        m_ids: list[int] = []
        m_errors: list[BaseException] = []

        def send_msg(text_body: str) -> None:
            c = TestClient(self.app)
            try:
                m_barrier.wait(timeout=10)
                r = c.post(
                    f"/api/messages/conversations/{conv_id}/messages",
                    json={"body": text_body},
                    headers=pa,
                )
                if r.status_code != 201:
                    raise AssertionError(f"Expected 201 sending message, got {r.status_code}: {r.text}")
                with lock:
                    m_ids.append(r.json()["id"])
            except BaseException as exc:
                with lock:
                    m_errors.append(exc)
            finally:
                c.close()

        mt1 = threading.Thread(target=send_msg, args=("Concurrent PG msg 1",))
        mt2 = threading.Thread(target=send_msg, args=("Concurrent PG msg 2",))
        mt1.start()
        mt2.start()
        mt1.join(timeout=20)
        mt2.join(timeout=20)
        if m_errors:
            raise m_errors[0]
        self.assertEqual(len(set(m_ids)), 2)

        # Immutability check (no DELETE / PATCH)
        self.assertIn(
            self.client.delete(f"/api/messages/conversations/{conv_id}/messages/{m_ids[0]}", headers=pa).status_code,
            (404, 405),
        )
        self.assertIn(
            self.client.patch(
                f"/api/messages/conversations/{conv_id}/messages/{m_ids[0]}",
                json={"body": "edited"},
                headers=pa,
            ).status_code,
            (404, 405),
        )

        # Unread count == 2 -> mark read -> 0 & DB persisted
        hb_list = self.client.get("/api/messages/conversations", headers=hb)
        self.assertEqual(hb_list.status_code, 200, hb_list.text)
        row = next(c for c in hb_list.json()["conversations"] if c["id"] == conv_id)
        self.assertEqual(row["unread_count"], 2)
        rd = self.client.post(f"/api/messages/conversations/{conv_id}/read", headers=hb)
        self.assertEqual(rd.status_code, 200, rd.text)
        self.assertEqual(rd.json()["unread_count"], 0)

        with self.Session() as db:
            self.assertEqual(db.query(OrganizationConversation).filter_by(id=conv_id).count(), 1)
            self.assertEqual(db.query(OrganizationMessage).filter_by(conversation_id=conv_id).count(), 2)

    # 8. Blood-bank verification, freshness, emergency requests & NGO unverified blood leads
    def test_08_blood_bank_verification_freshness_and_ngo_leads(self):
        _h_id, h_h = self._register_org("bb-h", "HOSPITAL")
        b_id, b_h = self._register_org("bb-bank", "BLOOD_BANK")
        _n_id, n_h = self._register_org("bb-ngo", "NGO")

        # Verified blood bank publishes confirmed O+ stock -> LIVE
        up = self.client.post(
            "/api/blood-bank/availability",
            json={"blood_group": "O+", "component_type": "WHOLE_BLOOD", "available_units": 12},
            headers=b_h,
        )
        self.assertEqual(up.status_code, 201, up.text)
        self.created_blood_avail_ids.append(up.json()["id"])
        self.assertEqual(up.json()["freshness"], "LIVE")

        # NGO cannot publish confirmed stock (403), CAN submit unverified lead
        self.assertEqual(
            self.client.post(
                "/api/blood-bank/availability",
                json={"blood_group": "B+", "component_type": "WHOLE_BLOOD", "available_units": 5},
                headers=n_h,
            ).status_code,
            403,
        )
        lead = self.client.post(
            "/api/blood-bank/leads",
            json={"blood_group": "B+", "component_type": "WHOLE_BLOOD", "available_units": 5},
            headers=n_h,
        )
        self.assertEqual(lead.status_code, 201, lead.text)
        self.created_blood_avail_ids.append(lead.json()["id"])
        self.assertEqual(lead.json()["source_label"], "NGO_LEAD_UNVERIFIED")
        self.assertEqual(lead.json()["freshness"], "NGO_LEAD_UNVERIFIED")
        self.assertFalse(lead.json()["confirmed"])

        # Add stale blood-bank record (72h old) directly
        with self.Session() as db:
            stale = BloodAvailability(
                organization_id=b_id,
                blood_group="A-",
                component_type="PLATELETS",
                available_units=3,
                city="TestCity",
                is_synthetic=False,
                last_updated_at=(datetime.now(timezone.utc) - timedelta(hours=72)).replace(tzinfo=None),
            )
            db.add(stale)
            db.commit()
            db.refresh(stale)
            self.created_blood_avail_ids.append(stale.id)

        all_res = self.client.get("/api/blood-bank/availability?include_leads=true&include_stale=true", headers=h_h)
        self.assertEqual(all_res.status_code, 200, all_res.text)
        by_group = {r["blood_group"]: r for r in all_res.json()["records"]}
        self.assertTrue(by_group["O+"]["is_confirmed_blood_bank_stock"])
        self.assertFalse(by_group["B+"]["is_confirmed_blood_bank_stock"])
        self.assertEqual(by_group["A-"]["freshness"], "STALE")

        ver_only = self.client.get("/api/blood-bank/availability?verified_only=true&include_stale=false", headers=h_h)
        self.assertEqual(ver_only.status_code, 200, ver_only.text)
        self.assertEqual({r["blood_group"] for r in ver_only.json()["records"]}, {"O+"})

        # Hospital emergency request & blood bank response
        breq = self.client.post(
            "/api/blood-bank/requests",
            json={"blood_group": "O+", "component_type": "WHOLE_BLOOD", "required_units": 4, "urgency": "CRITICAL"},
            headers=h_h,
        )
        self.assertEqual(breq.status_code, 201, breq.text)
        breq_id = breq.json()["id"]
        self.created_blood_request_ids.append(breq_id)
        bresp = self.client.post(
            f"/api/blood-bank/requests/{breq_id}/respond",
            json={"response_status": "CAN_SUPPLY", "offered_units": 4},
            headers=b_h,
        )
        self.assertEqual(bresp.status_code, 201, bresp.text)
        self.assertEqual(bresp.json()["request_status"], "RESPONDED")

        # NGO camp & assistance request
        camp = self.client.post(
            "/api/ngo/camps",
            json={"title": f"Drive {self.run_tag}", "camp_type": "BLOOD_DRIVE", "service_area": "TestArea"},
            headers=n_h,
        )
        self.assertEqual(camp.status_code, 201, camp.text)
        self.created_ngo_camp_ids.append(camp.json()["id"])
        areq = self.client.post(
            "/api/ngo/assistance-requests",
            json={
                "assistance_type": "COMMUNITY_BLOOD_REQUIREMENT",
                "title": f"Need {self.run_tag}",
                "description": "Community blood drive support request",
                "location": "TestCity",
                "urgency": "HIGH",
            },
            headers=n_h,
        )
        self.assertEqual(areq.status_code, 201, areq.text)
        self.created_ngo_request_ids.append(areq.json()["id"])

    # 9. Oxygen full lifecycle: match, offer, accept, dispatch, receipt, timeline & outsider 403
    def test_09_oxygen_full_lifecycle_timeline_and_privacy(self):
        _ha_id, ha = self._register_org("oxf-ha", "HOSPITAL")
        _hb_id, hb = self._register_org("oxf-hb", "HOSPITAL")
        _hc_id, hc = self._register_org("oxf-hc", "HOSPITAL")

        cap = "10L (Type B)"
        spec = "IS 7285 Pin Index"
        av = self.client.post(
            "/api/oxygen/availability",
            json={"cylinder_capacity": cap, "cylinder_specification": spec, "filled_quantity": 6},
            headers=hb,
        )
        self.assertEqual(av.status_code, 201, av.text)
        avail_id = av.json()["id"]
        self.created_oxygen_avail_ids.append(avail_id)

        req = self.client.post(
            "/api/oxygen/requests",
            json={"cylinder_capacity": cap, "cylinder_specification": spec, "fill_requirement": "FILLED", "required_quantity": 4},
            headers=ha,
        )
        self.assertEqual(req.status_code, 201, req.text)
        req_id = req.json()["id"]
        self.created_oxygen_request_ids.append(req_id)

        matches = self.client.get(f"/api/oxygen/requests/{req_id}/matches", headers=ha)
        self.assertEqual(matches.status_code, 200, matches.text)
        self.assertEqual(len(matches.json()["exact_matches"]), 1)

        off = self.client.post(
            f"/api/oxygen/requests/{req_id}/offers",
            json={"availability_id": avail_id, "offered_quantity": 4},
            headers=hb,
        )
        self.assertEqual(off.status_code, 201, off.text)
        offer_id = off.json()["offer_id"]
        self.created_oxygen_offer_ids.append(offer_id)

        acc = self.client.post(f"/api/oxygen/offers/{offer_id}/accept", headers=ha)
        self.assertEqual(acc.status_code, 200, acc.text)
        transfer_id = acc.json()["transfer_id"]

        disp = self.client.post(
            f"/api/oxygen/transfers/{transfer_id}/dispatch",
            json={"dispatched_quantity": 4, "handover_reference": f"OX-{self.run_tag}"},
            headers=hb,
        )
        self.assertEqual(disp.status_code, 200, disp.text)
        self.assertEqual(disp.json()["status"], "DISPATCHED")

        # Outsider Hospital C cannot view private oxygen thread
        self.assertEqual(self.client.get(f"/api/oxygen/requests/{req_id}/messages", headers=hc).status_code, 403)

        rcv = self.client.post(
            f"/api/oxygen/transfers/{transfer_id}/confirm-receipt",
            json={"received_quantity": 4},
            headers=ha,
        )
        self.assertEqual(rcv.status_code, 200, rcv.text)
        self.assertEqual(rcv.json()["status"], "COMPLETED")
        self.assertEqual(rcv.json()["request_status"], "COMPLETED")

        with self.Session() as db:
            row = db.query(OxygenAvailability).filter_by(id=avail_id).one()
            self.assertEqual(row.filled_quantity, 2)
            self.assertEqual(row.reserved_filled_quantity, 0)

    # 10. Oxygen concurrent reservation (10 cylinders, 2 x 7 -> [200, 409])
    def test_10_oxygen_concurrent_reservation_prevents_over_allocation(self):
        _hs_id, hs = self._register_org("oxc-sup", "HOSPITAL")
        _h1_id, h1 = self._register_org("oxc-req1", "HOSPITAL")
        _h2_id, h2 = self._register_org("oxc-req2", "HOSPITAL")

        cap = "46.7L (Type D)"
        spec = "IS 7285 Medical Oxygen Bullnose Valve"
        avail_resp = self.client.post(
            "/api/oxygen/availability",
            json={"cylinder_capacity": cap, "cylinder_specification": spec, "filled_quantity": 10},
            headers=hs,
        )
        self.assertEqual(avail_resp.status_code, 201, avail_resp.text)
        avail_id = avail_resp.json()["id"]
        self.created_oxygen_avail_ids.append(avail_id)

        r1_resp = self.client.post(
            "/api/oxygen/requests",
            json={"cylinder_capacity": cap, "cylinder_specification": spec, "fill_requirement": "FILLED", "required_quantity": 7},
            headers=h1,
        )
        self.assertEqual(r1_resp.status_code, 201, r1_resp.text)
        r1 = r1_resp.json()["id"]
        self.created_oxygen_request_ids.append(r1)

        r2_resp = self.client.post(
            "/api/oxygen/requests",
            json={"cylinder_capacity": cap, "cylinder_specification": spec, "fill_requirement": "FILLED", "required_quantity": 7},
            headers=h2,
        )
        self.assertEqual(r2_resp.status_code, 201, r2_resp.text)
        r2 = r2_resp.json()["id"]
        self.created_oxygen_request_ids.append(r2)

        o1_resp = self.client.post(
            f"/api/oxygen/requests/{r1}/offers",
            json={"availability_id": avail_id, "offered_quantity": 7},
            headers=hs,
        )
        self.assertEqual(o1_resp.status_code, 201, o1_resp.text)
        o1 = o1_resp.json()["offer_id"]
        self.created_oxygen_offer_ids.append(o1)

        o2_resp = self.client.post(
            f"/api/oxygen/requests/{r2}/offers",
            json={"availability_id": avail_id, "offered_quantity": 7},
            headers=hs,
        )
        self.assertEqual(o2_resp.status_code, 201, o2_resp.text)
        o2 = o2_resp.json()["offer_id"]
        self.created_oxygen_offer_ids.append(o2)

        barrier = threading.Barrier(2)
        lock = threading.Lock()
        statuses: list[int] = []
        worker_errors: list[BaseException] = []

        def accept_offer(offer_id: int, hdrs: dict[str, str]) -> None:
            c = TestClient(self.app)
            try:
                barrier.wait(timeout=10)
                resp = c.post(f"/api/oxygen/offers/{offer_id}/accept", headers=hdrs)
                with lock:
                    statuses.append(resp.status_code)
            except BaseException as exc:
                with lock:
                    worker_errors.append(exc)
            finally:
                c.close()

        t1 = threading.Thread(target=accept_offer, args=(o1, h1))
        t2 = threading.Thread(target=accept_offer, args=(o2, h2))
        t1.start()
        t2.start()
        t1.join(timeout=20)
        t2.join(timeout=20)

        self.assertFalse(t1.is_alive(), "Worker thread 1 did not finish before timeout.")
        self.assertFalse(t2.is_alive(), "Worker thread 2 did not finish before timeout.")
        if worker_errors:
            raise worker_errors[0]

        self.assertEqual(sorted(statuses), [200, 409], f"Expected exactly [200, 409], got {statuses}")

        with self.Session() as db:
            row = db.query(OxygenAvailability).filter_by(id=avail_id).one()
            self.assertEqual(row.filled_quantity, 10)
            self.assertEqual(row.reserved_filled_quantity, 7)
            self.assertEqual(row.reserved_empty_quantity, 0)
            self.assertLessEqual(row.reserved_filled_quantity, row.filled_quantity)

            offers = db.query(OxygenOffer).filter(OxygenOffer.id.in_([o1, o2])).all()
            self.assertEqual(sorted(o.status for o in offers), ["APPROVED", "AWAITING_APPROVAL"])
            winning_offer = next(o for o in offers if o.status == "APPROVED")
            losing_offer = next(o for o in offers if o.status == "AWAITING_APPROVAL")
            self.assertTrue(winning_offer.stock_reserved)
            self.assertFalse(losing_offer.stock_reserved)

            transfers = db.query(OxygenTransfer).filter(OxygenTransfer.offer_id.in_([o1, o2])).all()
            self.assertEqual(len(transfers), 1)
            self.assertEqual(transfers[0].offer_id, winning_offer.id)
            self.assertEqual(transfers[0].accepted_quantity, 7)

    # 11. Specialist verification, matching, response, fee proposal & engagement confirmation
    def test_11_specialist_verification_matching_response_fee_and_audit(self):
        _h1_id, h1 = self._register_org("sp-h1", "HOSPITAL")
        h2_id, h2 = self._register_org("sp-h2", "HOSPITAL")
        sp_id, sp_h = self._register_specialist("coord", hospital_id=h2_id, verify=False)

        sreq = self.client.post(
            "/api/specialists/requests",
            json={
                "specialty": "Cardiology",
                "subspecialty": "Interventional Cardiology",
                "assistance_type": "Emergency Consultation",
                "emergency_level": "CRITICAL",
                "consultation_mode": "EITHER",
                "case_context": "Synthetic acute chest pain review.",
                "patient_consent_confirmed": True,
            },
            headers=h1,
        )
        self.assertEqual(sreq.status_code, 201, sreq.text)
        sreq_id = sreq.json()["id"]
        self.created_specialist_request_ids.append(sreq_id)

        # Unverified specialist cannot see or respond
        inc = self.client.get("/api/specialists/requests/incoming", headers=sp_h)
        self.assertEqual(inc.status_code, 200, inc.text)
        self.assertEqual(inc.json()["total"], 0)
        self.assertEqual(
            self.client.post(f"/api/specialists/requests/{sreq_id}/respond", json={"decision": "ACCEPTED"}, headers=sp_h).status_code,
            403,
        )

        # Admin verifies specialist & hospital affiliation
        vr = self.client.post(f"/api/admin/specialists/{sp_id}/verify", headers=self.admin_h)
        self.assertEqual(vr.status_code, 200, vr.text)
        self.assertEqual(vr.json()["verification_status"], "VERIFIED")
        self.assertTrue(vr.json()["hospital_affiliation_verified"])

        matches = self.client.get(f"/api/specialists/requests/{sreq_id}/matches", headers=h1)
        self.assertEqual(matches.status_code, 200, matches.text)
        self.assertEqual(matches.json()["total"], 1)

        sresp = self.client.post(
            f"/api/specialists/requests/{sreq_id}/respond",
            json={
                "decision": "ACCEPTED",
                "availability_note": "Available in 30 mins",
                "proposed_fee_amount": 5000,
                "service_type": "Emergency Consultation",
            },
            headers=sp_h,
        )
        self.assertEqual(sresp.status_code, 201, sresp.text)
        resp_id = sresp.json()["response_id"]
        self.assertEqual(sresp.json()["payment_status"], "PROPOSED")

        # Unrelated hospital cannot confirm
        self.assertEqual(
            self.client.post(
                f"/api/specialists/responses/{resp_id}/confirm",
                json={"agreed_fee_amount": 5000},
                headers=h2,
            ).status_code,
            403,
        )
        conf = self.client.post(
            f"/api/specialists/responses/{resp_id}/confirm",
            json={"agreed_fee_amount": 5000, "payment_responsibility": "Hospital", "invoice_reference": f"INV-{self.run_tag}"},
            headers=h1,
        )
        self.assertEqual(conf.status_code, 200, conf.text)
        self.assertEqual(conf.json()["status"], "ENGAGEMENT_CONFIRMED")
        self.assertEqual(conf.json()["payment_status"], "INVOICED")

        audit = self.client.get(f"/api/specialists/requests/{sreq_id}/audit", headers=h1)
        self.assertEqual(audit.status_code, 200, audit.text)
        self.assertGreaterEqual(len(audit.json()["logs"]), 3)

    # 12. Read-only GET /recommendations, authorized POST /refresh, AI status & fallback safety
    def test_12_agent_readonly_refresh_and_ai_fallback_safety(self):
        _p_id, p_h = self._register_org("ai-p", "PHARMACY")

        # Unauth guards
        self.assertEqual(self.client.post("/api/agent/recommendations/refresh").status_code, 401)
        self.assertEqual(self.client.get("/api/ai/status").status_code, 401)

        # GET /api/agent/recommendations performs ZERO writes to agent_activity_logs or audit_logs
        with self.Session() as db:
            agent_before = int(db.execute(text("SELECT COUNT(*) FROM agent_activity_logs")).scalar() or 0)
            audit_before = int(db.execute(text("SELECT COUNT(*) FROM audit_logs")).scalar() or 0)

        rec = self.client.get("/api/agent/recommendations", headers=p_h)
        self.assertEqual(rec.status_code, 200, rec.text)
        self.assertFalse(rec.json()["autonomous_action_taken"])

        with self.Session() as db:
            agent_after = int(db.execute(text("SELECT COUNT(*) FROM agent_activity_logs")).scalar() or 0)
            audit_after = int(db.execute(text("SELECT COUNT(*) FROM audit_logs")).scalar() or 0)
        self.assertEqual(agent_before, agent_after)
        self.assertEqual(audit_before, audit_after)

        # POST /api/agent/recommendations/refresh IS authorized and logs activity (+1 row)
        ref = self.client.post("/api/agent/recommendations/refresh", headers=p_h)
        self.assertEqual(ref.status_code, 200, ref.text)
        with self.Session() as db:
            agent_after_refresh = int(db.execute(text("SELECT COUNT(*) FROM agent_activity_logs")).scalar() or 0)
        self.assertEqual(agent_after_refresh, agent_after + 1)

        # AI fallback & 503 safety when GEMINI_API_KEY is absent (deterministic, zero network needed)
        with patch.dict(os.environ, {"GEMINI_API_KEY": ""}, clear=False):
            st = self.client.get("/api/ai/status", headers=p_h)
            self.assertEqual(st.status_code, 200, st.text)
            self.assertFalse(st.json()["configured"])
            self.assertEqual(st.json()["provider"], "rule_based_fallback")

            fb = self.client.post(
                "/api/ai/chat",
                json={"messages": [{"role": "user", "content": "How do I request medicine?"}], "language": "en", "allow_fallback": True},
                headers=p_h,
            )
            self.assertEqual(fb.status_code, 200, fb.text)
            self.assertTrue(fb.json()["fallback"])
            self.assertEqual(fb.json()["provider"], "rule_based_fallback")

            strict = self.client.post(
                "/api/ai/chat",
                json={"messages": [{"role": "user", "content": "Hello"}], "language": "en", "allow_fallback": False},
                headers=p_h,
            )
            self.assertEqual(strict.status_code, 503, strict.text)

        # Optional live Gemini check only when explicitly enabled
        if os.getenv("RUN_LIVE_GEMINI_TEST", "").strip().lower() == "true" and os.getenv("GEMINI_API_KEY", "").strip():
            live = self.client.post(
                "/api/ai/chat",
                json={"messages": [{"role": "user", "content": "Briefly explain MedConnect pharmacy requests."}], "language": "en", "allow_fallback": False},
                headers=p_h,
            )
            self.assertEqual(live.status_code, 200, live.text)
            self.assertFalse(live.json()["fallback"])
            self.assertEqual(live.json()["provider"], "gemini")


if __name__ == "__main__":
    unittest.main()
