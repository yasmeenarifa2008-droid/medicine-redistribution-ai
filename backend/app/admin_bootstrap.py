import logging
import os
import re

from sqlalchemy import func
from sqlalchemy.exc import SQLAlchemyError

from app.database import SessionLocal
from app.models.admin import AdminUser
from app.security import hash_password

logger = logging.getLogger(__name__)


def _is_bootstrap_enabled() -> bool:
    raw = os.getenv("RUN_ADMIN_BOOTSTRAP")
    if raw is not None:
        return raw.strip().lower() == "true"
    # Disabled by default in production; local dev only if credentials are explicitly set.
    return os.getenv("ENV", "development").strip().lower() != "production"


def bootstrap_admin_user() -> bool:
    """Create the initial PLATFORM_ADMIN account safely when explicitly enabled.

    Never overwrites or resets an existing admin account. Never uses default passwords.
    Returns True if a new account was created, False otherwise.
    """
    if not _is_bootstrap_enabled():
        return False

    email = os.getenv("ADMIN_EMAIL", "").strip().lower()
    password = os.getenv("ADMIN_PASSWORD", "")
    display_name = os.getenv("ADMIN_DISPLAY_NAME", "MedConnect Administrator").strip()

    if not email and not password:
        return False
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise RuntimeError("ADMIN_EMAIL must be a valid email address when admin bootstrap is enabled")
    if len(password) < 12:
        raise RuntimeError("ADMIN_PASSWORD must contain at least 12 characters when admin bootstrap is enabled")
    if not display_name:
        raise RuntimeError("ADMIN_DISPLAY_NAME cannot be empty when admin bootstrap is enabled")

    try:
        with SessionLocal() as db:
            existing = db.query(AdminUser.id).filter(
                func.lower(AdminUser.email) == email
            ).first()
            if existing:
                return False

            db.add(
                AdminUser(
                    email=email,
                    display_name=display_name,
                    role="PLATFORM_ADMIN",
                    password_hash=hash_password(password),
                    is_active=True,
                )
            )
            db.commit()
            logger.info("Admin bootstrap created the initial PLATFORM_ADMIN account.")
            return True
    except SQLAlchemyError as exc:
        # Log exception type only — never log database URLs, emails, or passwords.
        logger.error("Admin bootstrap skipped due to database error (%s).", type(exc).__name__)
        return False
