import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import Depends, Header, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.admin import AdminSession, AdminUser
from app.models.auth_session import AuthSession
from app.models.organization import Organization

PASSWORD_HASH_ITERATIONS = 600_000
SESSION_TTL_SECONDS = 12 * 60 * 60

bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    derived_key = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        PASSWORD_HASH_ITERATIONS,
        dklen=32
    )
    return (
        f"pbkdf2_sha256${PASSWORD_HASH_ITERATIONS}"
        f"${salt.hex()}${derived_key.hex()}"
    )


def verify_password(password: str, stored_hash: str | None) -> bool:
    if not stored_hash:
        return False

    try:
        algorithm, iterations_text, salt_hex, expected_hex = stored_hash.split("$")
        iterations = int(iterations_text)
        if (
            algorithm != "pbkdf2_sha256"
            or iterations != PASSWORD_HASH_ITERATIONS
        ):
            return False
        actual = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            bytes.fromhex(salt_hex),
            iterations,
            dklen=32
        ).hex()
    except (ValueError, TypeError):
        return False

    return hmac.compare_digest(actual, expected_hex)


def create_session_token(db: Session, organization: Organization) -> str:
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    expires_at = (
        datetime.now(timezone.utc) + timedelta(seconds=SESSION_TTL_SECONDS)
    ).replace(tzinfo=None)
    db.add(
        AuthSession(
            organization_id=organization.id,
            token_hash=token_hash,
            expires_at=expires_at
        )
    )
    db.commit()
    return token


def create_admin_session_token(db: Session, admin_user: AdminUser) -> str:
    token = secrets.token_urlsafe(32)
    expires_at = (
        datetime.now(timezone.utc) + timedelta(seconds=SESSION_TTL_SECONDS)
    ).replace(tzinfo=None)
    db.add(
        AdminSession(
            admin_user_id=admin_user.id,
            token_hash=token_digest(token),
            expires_at=expires_at,
        )
    )
    db.commit()
    return token


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def get_current_admin(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> AdminUser:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=401,
            detail="Admin bearer authentication is required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    session = db.query(AdminSession).filter(
        AdminSession.token_hash == token_digest(credentials.credentials)
    ).first()
    if session is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired admin session",
            headers={"WWW-Authenticate": "Bearer"},
        )

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if session.expires_at <= now:
        db.delete(session)
        db.commit()
        raise HTTPException(
            status_code=401,
            detail="Admin session has expired",
            headers={"WWW-Authenticate": "Bearer"},
        )

    admin_user = db.query(AdminUser).filter(
        AdminUser.id == session.admin_user_id,
        AdminUser.is_active.is_(True),
    ).first()
    if admin_user is None:
        db.delete(session)
        db.commit()
        raise HTTPException(
            status_code=401,
            detail="Admin account is unavailable",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return admin_user


def require_admin_access(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    admin_key: str | None = Header(default=None, alias="X-Admin-Key"),
    db: Session = Depends(get_db),
) -> None:
    if credentials is not None:
        get_current_admin(credentials, db)
        return
    require_admin_key(admin_key)


def get_current_organization(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db)
) -> Organization:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=401,
            detail="Bearer authentication is required",
            headers={"WWW-Authenticate": "Bearer"}
        )

    session = db.query(AuthSession).filter(
        AuthSession.token_hash == token_digest(credentials.credentials)
    ).first()
    if session is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired access token",
            headers={"WWW-Authenticate": "Bearer"}
        )

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if session.expires_at <= now:
        db.delete(session)
        db.commit()
        raise HTTPException(
            status_code=401,
            detail="Access token has expired",
            headers={"WWW-Authenticate": "Bearer"}
        )

    organization = db.query(Organization).filter(
        Organization.id == session.organization_id
    ).first()
    if organization is None or not organization.is_active:
        db.delete(session)
        db.commit()
        raise HTTPException(
            status_code=401,
            detail="Organization account is unavailable",
            headers={"WWW-Authenticate": "Bearer"}
        )

    return organization


def create_specialist_session_token(db: Session, specialist) -> str:
    from app.models.specialist import SpecialistSession

    token = secrets.token_urlsafe(32)
    expires_at = (
        datetime.now(timezone.utc) + timedelta(seconds=SESSION_TTL_SECONDS)
    ).replace(tzinfo=None)
    db.add(
        SpecialistSession(
            specialist_id=specialist.id,
            token_hash=token_digest(token),
            expires_at=expires_at,
        )
    )
    db.commit()
    return token


def get_current_specialist(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
):
    from app.models.specialist import SpecialistProfile, SpecialistSession

    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=401,
            detail="Specialist bearer authentication is required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    session = db.query(SpecialistSession).filter(
        SpecialistSession.token_hash == token_digest(credentials.credentials)
    ).first()
    if session is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired specialist session",
            headers={"WWW-Authenticate": "Bearer"},
        )
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if session.expires_at <= now:
        db.delete(session)
        db.commit()
        raise HTTPException(
            status_code=401,
            detail="Specialist session has expired",
            headers={"WWW-Authenticate": "Bearer"},
        )
    specialist = db.query(SpecialistProfile).filter(
        SpecialistProfile.id == session.specialist_id,
        SpecialistProfile.is_active.is_(True),
    ).first()
    if specialist is None:
        db.delete(session)
        db.commit()
        raise HTTPException(
            status_code=401,
            detail="Specialist account is unavailable",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return specialist


def require_admin_key(
    admin_key: str | None = Header(default=None, alias="X-Admin-Key")
) -> None:
    expected_key = os.getenv("ADMIN_API_KEY")
    if not expected_key:
        raise HTTPException(
            status_code=503,
            detail="Admin review is not configured on this server"
        )
    if not admin_key or not hmac.compare_digest(admin_key, expected_key):
        raise HTTPException(
            status_code=403,
            detail="A valid admin review key is required"
        )
