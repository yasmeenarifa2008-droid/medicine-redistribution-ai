import os
import re

from sqlalchemy import func

from app.database import SessionLocal
from app.models.admin import AdminUser
from app.security import hash_password


def bootstrap_admin_user() -> None:
    email = os.getenv("ADMIN_EMAIL", "").strip().lower()
    password = os.getenv("ADMIN_PASSWORD", "")
    display_name = os.getenv("ADMIN_DISPLAY_NAME", "MedConnect Administrator").strip()

    if not email and not password:
        return
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise RuntimeError("ADMIN_EMAIL must be a valid email address")
    if len(password) < 12:
        raise RuntimeError("ADMIN_PASSWORD must contain at least 12 characters")
    if not display_name:
        raise RuntimeError("ADMIN_DISPLAY_NAME cannot be empty")

    with SessionLocal() as db:
        existing = db.query(AdminUser.id).filter(
            func.lower(AdminUser.email) == email
        ).first()
        if existing:
            return

        db.add(
            AdminUser(
                email=email,
                display_name=display_name,
                password_hash=hash_password(password),
                is_active=True,
            )
        )
        db.commit()
