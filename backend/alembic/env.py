"""Alembic environment configuration for MedConnect.

Reads database URL strictly from environment variables (never hardcoded or logged):
  - TARGET_DATABASE_URL (preferred for Neon DIRECT migrations)
  - DATABASE_URL (fallback, e.g. local SQLite testing)
"""
from __future__ import annotations

import os
from logging.config import fileConfig

from alembic import context
from dotenv import load_dotenv
from sqlalchemy import engine_from_config, pool

load_dotenv()

from app.database import Base, normalize_database_url  # noqa: E402

# Import every SQLAlchemy model so Base.metadata includes all 39 tables
import app.models.admin  # noqa: E402, F401
import app.models.agent  # noqa: E402, F401
import app.models.audit_log  # noqa: E402, F401
import app.models.auth_session  # noqa: E402, F401
import app.models.communication  # noqa: E402, F401
import app.models.consumption  # noqa: E402, F401
import app.models.coordination  # noqa: E402, F401
import app.models.imports  # noqa: E402, F401
import app.models.medicine  # noqa: E402, F401
import app.models.organization  # noqa: E402, F401
import app.models.organization_certificate  # noqa: E402, F401
import app.models.oxygen  # noqa: E402, F401
import app.models.redistribution  # noqa: E402, F401
import app.models.redistribution_v2  # noqa: E402, F401
import app.models.specialist  # noqa: E402, F401

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _resolve_migration_url() -> str:
    raw_url = (
        os.getenv("ALEMBIC_DATABASE_URL", "").strip()
        or os.getenv("TARGET_DATABASE_URL", "").strip()
        or os.getenv("DATABASE_URL", "").strip()
        or "sqlite:///./medicine.db"
    )
    return normalize_database_url(raw_url)


def run_migrations_offline() -> None:
    url = _resolve_migration_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        compare_server_default=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    url = _resolve_migration_url()
    section = config.get_section(config.config_ini_section, {})
    section["sqlalchemy.url"] = url

    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {"connect_timeout": 15}
    connectable = engine_from_config(
        section,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        connect_args=connect_args,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            compare_server_default=True,
            render_as_batch=url.startswith("sqlite"),
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
