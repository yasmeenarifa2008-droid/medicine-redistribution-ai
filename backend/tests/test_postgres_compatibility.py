"""PostgreSQL / Neon compatibility & Alembic baseline migration tests (no live Neon required)."""
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from sqlalchemy import Boolean

import app.main  # noqa: F401
from app.database import Base, get_target_database_url, normalize_database_url
from app.migrations import (
    migrate_legacy_organizations,
    migrate_medicine_offer_quantity,
    migrate_medicine_reserved_quantity,
    migrate_open_redistribution_requests,
    migrate_organization_auth_columns,
    migrate_organization_coordinates,
    migrate_phase1_admin_users,
    migrate_phase1_medicine_batches,
    migrate_phase1_organization_profile,
    migrate_phase2_redistribution_extensions,
)

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


class PostgresCompatibilityTests(unittest.TestCase):
    def test_normalize_database_url_for_neon_and_local(self):
        # postgres:// upgraded to psycopg v3 + sslmode=require for remote hosts
        u1 = normalize_database_url("postgres://u:p@ep-example.us-east-2.aws.neon.tech/medconnect")
        self.assertTrue(u1.startswith("postgresql+psycopg://"))
        self.assertIn("sslmode=require", u1)

        # postgresql:// preserves explicit sslmode
        u2 = normalize_database_url("postgresql://u:p@ep-pooler.neon.tech/medconnect?sslmode=verify-full")
        self.assertTrue(u2.startswith("postgresql+psycopg://"))
        self.assertIn("sslmode=verify-full", u2)
        self.assertNotIn("sslmode=require", u2)

        # Localhost Postgres does not force sslmode
        u3 = normalize_database_url("postgresql://u:p@localhost:5432/medconnect")
        self.assertTrue(u3.startswith("postgresql+psycopg://"))
        self.assertNotIn("sslmode=", u3)

        # SQLite URL unchanged
        self.assertEqual(normalize_database_url("sqlite:///./medicine.db"), "sqlite:///./medicine.db")

    def test_missing_target_database_url_raises_clear_error(self):
        with patch.dict(os.environ, {"TARGET_DATABASE_URL": ""}, clear=False):
            with self.assertRaises(ValueError) as ctx:
                get_target_database_url()
            self.assertIn("TARGET_DATABASE_URL", str(ctx.exception))

    def test_zero_boolean_columns_have_integer_server_defaults(self):
        bad = []
        for table in Base.metadata.sorted_tables:
            for col in table.columns:
                if isinstance(col.type, Boolean) and col.server_default is not None:
                    arg = str(col.server_default.arg).strip()
                    if arg in {"0", "1", "'0'", "'1'"}:
                        bad.append(f"{table.name}.{col.name}={arg}")
        self.assertEqual(bad, [], f"PostgreSQL-incompatible Boolean defaults remain: {bad}")
        self.assertEqual(len(Base.metadata.sorted_tables), 39)

    def test_legacy_sqlite_migrations_noop_on_postgresql(self):
        pg_engine = MagicMock()
        pg_engine.dialect.name = "postgresql"
        for fn in (
            migrate_legacy_organizations,
            migrate_organization_auth_columns,
            migrate_organization_coordinates,
            migrate_medicine_offer_quantity,
            migrate_medicine_reserved_quantity,
            migrate_open_redistribution_requests,
            migrate_phase1_organization_profile,
            migrate_phase1_admin_users,
            migrate_phase1_medicine_batches,
            migrate_phase2_redistribution_extensions,
        ):
            fn(pg_engine)
        pg_engine.raw_connection.assert_not_called()
        pg_engine.begin.assert_not_called()

    def test_alembic_compiles_valid_postgresql_baseline_sql(self):
        env = dict(os.environ)
        env["ALEMBIC_DATABASE_URL"] = "postgresql+psycopg://placeholder:placeholder@localhost:5432/medconnect"
        proc = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head", "--sql"],
            cwd=BACKEND_DIR,
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        sql = proc.stdout
        self.assertEqual(sql.count("CREATE TABLE "), 40)
        self.assertNotIn("DATETIME", sql)
        self.assertNotRegex(sql, r"BOOLEAN[^\n]*DEFAULT\s+[01]\b")
        self.assertEqual(sql.count("DEFAULT true"), 5)
        self.assertEqual(sql.count("DEFAULT false"), 12)
        self.assertEqual(sql.count("CONSTRAINT check_"), 24)

    def test_alembic_upgrade_head_on_fresh_sqlite(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_db = os.path.join(tmpdir, "alembic_fresh.db")
            env = dict(os.environ)
            env["ALEMBIC_DATABASE_URL"] = f"sqlite:///{tmp_db}"
            subprocess.run(
                [sys.executable, "-m", "alembic", "upgrade", "head"],
                cwd=BACKEND_DIR,
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            import sqlite3
            conn = sqlite3.connect(tmp_db)
            try:
                tables = {
                    r[0]
                    for r in conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                    ).fetchall()
                }
                self.assertIn("alembic_version", tables)
                self.assertEqual(len(tables - {"alembic_version"}), 39)
                self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
