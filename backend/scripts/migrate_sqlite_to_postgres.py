r"""Safe, idempotent SQLite -> PostgreSQL (Neon) data migration tool.

DOES NOT run automatically and NEVER prints connection strings or secrets.
Default mode is --dry-run (validates source SQLite DB, FK order, types, and row counts only).

Usage (Phase 7.2+ after setting TARGET_DATABASE_URL in environment):
  # 1. Dry-run (no PostgreSQL writes):
  .\venv\Scripts\python.exe backend\scripts\migrate_sqlite_to_postgres.py --dry-run

  # 2. Actual migration (requires --execute):
  $env:TARGET_DATABASE_URL = "<neon-direct-postgres-url>"
  .\venv\Scripts\python.exe backend\scripts\migrate_sqlite_to_postgres.py --execute
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from datetime import date, datetime

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
BACKEND_DIR = os.path.join(REPO_ROOT, "backend")
DEFAULT_SOURCE = os.path.join(BACKEND_DIR, "medicine.db")

sys.path.insert(0, BACKEND_DIR)


def _coerce_value(val, col_type_cls_name: str):
    if val is None:
        return None
    if col_type_cls_name == "Boolean":
        return bool(val)
    if col_type_cls_name == "Date" and isinstance(val, str):
        return date.fromisoformat(val[:10])
    if col_type_cls_name == "DateTime" and isinstance(val, str):
        cleaned = val.replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(cleaned)
            return dt.replace(tzinfo=None) if dt.tzinfo is not None else dt
        except ValueError:
            return datetime.fromisoformat(val[:19])
    return val


def _normalize_pg_url(url: str) -> str:
    url = url.strip()
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)
    if url.startswith("postgresql://"):
        # Prefer psycopg v3 if installed; SQLAlchemy handles postgresql:// with psycopg2 too.
        pass
    return url


def run_migration(source_path: str, target_url: str | None, execute: bool) -> dict:
    if not os.path.isfile(source_path):
        raise FileNotFoundError(f"Source SQLite database not found: {source_path}")

    # Load all SQLAlchemy models in dependency order (without modifying source DB!)
    os.environ.setdefault("DATABASE_URL", f"sqlite:///{os.path.abspath(source_path)}")
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, select, text
    from app.database import Base, normalize_database_url
    # Import all model modules explicitly so Base.metadata has all 39 tables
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

    sorted_tables = list(Base.metadata.sorted_tables)
    src_conn = sqlite3.connect(f"file:{os.path.abspath(source_path)}?mode=ro", uri=True)
    try:
        integrity = [r[0] for r in src_conn.execute("PRAGMA integrity_check").fetchall()]
        fk_check = src_conn.execute("PRAGMA foreign_key_check").fetchall()
        if integrity != ["ok"] or fk_check:
            raise RuntimeError(f"Source SQLite failed integrity/FK check: integrity={integrity}, fk={fk_check}")

        src_tables = {
            r[0]
            for r in src_conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        }

        report: dict = {
            "mode": "EXECUTE" if execute else "DRY_RUN",
            "source_path": os.path.abspath(source_path),
            "source_integrity": integrity,
            "source_fk_violations": fk_check,
            "metadata_table_count": len(sorted_tables),
            "tables": {},
        }

        # Read source rows per table in FK order & validate coercion
        payload_by_table: dict[str, list[dict]] = {}
        for table in sorted_tables:
            if table.name not in src_tables:
                report["tables"][table.name] = {"source_rows": 0, "status": "MISSING_IN_SOURCE"}
                payload_by_table[table.name] = []
                continue
            src_cols = [r[1] for r in src_conn.execute(f'PRAGMA table_info("{table.name}")').fetchall()]
            col_names = [c.name for c in table.columns if c.name in src_cols]
            col_types = {c.name: c.type.__class__.__name__ for c in table.columns}
            col_list_sql = ", ".join(f'"{c}"' for c in col_names)
            raw_rows = src_conn.execute(f'SELECT {col_list_sql} FROM "{table.name}"').fetchall()
            coerced = [
                {col: _coerce_value(val, col_types[col]) for col, val in zip(col_names, row)}
                for row in raw_rows
            ]
            payload_by_table[table.name] = coerced
            report["tables"][table.name] = {
                "source_rows": len(coerced),
                "columns_mapped": len(col_names),
                "columns_missing_in_source": [c.name for c in table.columns if c.name not in src_cols],
            }
    finally:
        src_conn.close()

    if not execute:
        report["status"] = "DRY_RUN_OK"
        report["total_source_rows"] = sum(v["source_rows"] for v in report["tables"].values())
        return report

    if not target_url:
        raise RuntimeError("TARGET_DATABASE_URL must be set when running with --execute.")

    pg_url = normalize_database_url(target_url)
    if pg_url.startswith("sqlite"):
        raise RuntimeError("Refusing to execute SQLite->PostgreSQL migration against a SQLite target URL.")

    pg_engine = create_engine(pg_url, pool_pre_ping=True, connect_args={"connect_timeout": 15})
    try:
        # Apply version-controlled Alembic baseline schema (never runs legacy SQLite helpers on PG!)
        alembic_cfg = Config(os.path.join(BACKEND_DIR, "alembic.ini"))
        alembic_cfg.set_main_option("script_location", os.path.join(BACKEND_DIR, "alembic"))
        os.environ["ALEMBIC_DATABASE_URL"] = pg_url
        command.upgrade(alembic_cfg, "head")

        with pg_engine.begin() as conn:
            for table in sorted_tables:
                rows = payload_by_table[table.name]
                t_report = report["tables"][table.name]
                pk_cols = [c.name for c in table.primary_key.columns]
                inserted = 0
                skipped_existing = 0

                if pk_cols and len(pk_cols) == 1:
                    pk_name = pk_cols[0]
                    existing_ids = {
                        r[0] for r in conn.execute(select(table.c[pk_name])).fetchall()
                    }
                    to_insert = []
                    for row in rows:
                        if row.get(pk_name) in existing_ids:
                            skipped_existing += 1
                        else:
                            to_insert.append(row)
                else:
                    to_insert = rows

                if to_insert:
                    # Insert in batches of 500 to keep memory & Neon transaction latency predictable
                    for idx in range(0, len(to_insert), 500):
                        conn.execute(table.insert(), to_insert[idx : idx + 500])
                        inserted += len(to_insert[idx : idx + 500])

                # Reset PostgreSQL sequence for single integer PK tables
                if pk_cols and len(pk_cols) == 1:
                    pk_col = table.c[pk_cols[0]]
                    if pk_col.type.__class__.__name__ == "Integer":
                        seq_name = conn.execute(
                            text("SELECT pg_get_serial_sequence(:tbl, :col)"),
                            {"tbl": table.name, "col": pk_col.name},
                        ).scalar()
                        if seq_name:
                            max_id = conn.execute(
                                text(f'SELECT COALESCE(MAX("{pk_col.name}"), 0) FROM "{table.name}"')
                            ).scalar()
                            conn.execute(
                                text("SELECT setval(:seq, :val, :is_called)"),
                                {"seq": seq_name, "val": max(int(max_id or 0), 1), "is_called": bool(max_id)},
                            )

                target_count = conn.execute(text(f'SELECT COUNT(*) FROM "{table.name}"')).scalar()
                t_report.update({
                    "inserted": inserted,
                    "skipped_existing": skipped_existing,
                    "target_rows": int(target_count),
                    "counts_match": int(target_count) >= t_report["source_rows"],
                })

        report["status"] = "EXECUTE_OK"
        report["all_counts_verified"] = all(
            v.get("counts_match", True) for v in report["tables"].values()
        )
        return report
    finally:
        pg_engine.dispose()


def main():
    parser = argparse.ArgumentParser(description="Safe SQLite -> PostgreSQL migration tool")
    parser.add_argument("--source", default=DEFAULT_SOURCE, help="Path to source SQLite DB")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Validate without connecting to PostgreSQL")
    mode.add_argument("--execute", action="store_true", help="Run migration against TARGET_DATABASE_URL")
    args = parser.parse_args()

    execute = bool(args.execute)
    target_url = os.getenv("TARGET_DATABASE_URL", "").strip() if execute else None
    summary = run_migration(args.source, target_url, execute=execute)
    print(json.dumps(summary, indent=2, default=str))


if __name__ == "__main__":
    main()
