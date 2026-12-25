import os

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from dotenv import load_dotenv
from sqlalchemy import create_engine, event
from sqlalchemy.orm import declarative_base, sessionmaker

load_dotenv()


def normalize_database_url(raw_url: str, *, require_psycopg_driver: bool = True) -> str:
    """Normalize PostgreSQL URLs for SQLAlchemy 2 + psycopg v3 without printing secrets."""
    url = (raw_url or "").strip()
    if not url:
        raise ValueError("Database URL is empty. Set DATABASE_URL (or TARGET_DATABASE_URL) in backend/.env.")

    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)

    if require_psycopg_driver and url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)

    # Ensure SSL is required by default for remote PostgreSQL hosts (e.g. Neon) unless explicitly specified
    if url.startswith("postgresql"):
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        is_local = host in {"", "localhost", "127.0.0.1", "::1"}
        query = dict(parse_qsl(parts.query, keep_blank_values=True))
        if not is_local and "sslmode" not in query:
            query["sslmode"] = "require"
            url = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))

    return url


def get_target_database_url() -> str:
    """Read direct Neon PostgreSQL URL strictly for migration operations (never logged)."""
    raw = os.getenv("TARGET_DATABASE_URL", "").strip()
    if not raw:
        raise ValueError(
            "TARGET_DATABASE_URL is not configured. Add your Neon DIRECT PostgreSQL connection URL "
            "locally to backend/.env before running migrations."
        )
    return normalize_database_url(raw)


DATABASE_URL = normalize_database_url(os.getenv("DATABASE_URL", "sqlite:///./medicine.db"))
IS_SQLITE = DATABASE_URL.startswith("sqlite")

if IS_SQLITE:
    engine = create_engine(
        DATABASE_URL,
        connect_args={"check_same_thread": False, "timeout": 30},
    )

    @event.listens_for(engine, "connect")
    def _configure_sqlite_connection(dbapi_connection, connection_record):
        del connection_record
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys = ON")
            cursor.execute("PRAGMA busy_timeout = 5000")
            if ":memory:" not in DATABASE_URL and DATABASE_URL != "sqlite://":
                cursor.execute("PRAGMA journal_mode = WAL")
        finally:
            cursor.close()
else:
    engine = create_engine(
        DATABASE_URL,
        pool_pre_ping=True,
        pool_recycle=int(os.getenv("DB_POOL_RECYCLE_SECONDS", "300")),
        pool_size=int(os.getenv("DB_POOL_SIZE", "5")),
        max_overflow=int(os.getenv("DB_MAX_OVERFLOW", "10")),
        connect_args={"connect_timeout": int(os.getenv("DB_CONNECT_TIMEOUT", "15"))},
    )

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)

Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
