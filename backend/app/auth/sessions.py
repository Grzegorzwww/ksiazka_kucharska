"""Sesje logowania.

Token sesji (losowe 256 bitów) trafia wyłącznie do ciasteczka HttpOnly.
W bazie przechowujemy tylko jego skrót SHA-256 - wyciek bazy nie daje dostępu do sesji.
"""

import hashlib
import secrets
from datetime import timedelta

from fastapi import Response
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import AuthSession, User, utcnow

MAX_TOKEN_LENGTH = 128


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(db: Session, user: User) -> tuple[str, AuthSession]:
    """Tworzy sesję i zwraca (token do ciasteczka, obiekt sesji)."""
    token = secrets.token_urlsafe(32)
    lifetime = timedelta(days=get_settings().session_lifetime_days)
    session = AuthSession(
        user=user,
        token_hash=_hash_token(token),
        csrf_token=secrets.token_urlsafe(32),
        expires_at=utcnow() + lifetime,
    )
    db.add(session)
    return token, session


def find_valid_session(db: Session, token: str | None) -> AuthSession | None:
    if not token or len(token) > MAX_TOKEN_LENGTH:
        return None
    return db.scalar(
        select(AuthSession).where(
            AuthSession.token_hash == _hash_token(token),
            AuthSession.expires_at > utcnow(),
        )
    )


def purge_expired_sessions(db: Session) -> None:
    db.execute(delete(AuthSession).where(AuthSession.expires_at <= utcnow()))


def set_session_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        max_age=settings.session_lifetime_days * 24 * 3600,
        path="/",
        secure=settings.use_secure_cookies,
        httponly=True,
        samesite="strict",
    )


def clear_session_cookie(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(
        key=settings.session_cookie_name,
        path="/",
        secure=settings.use_secure_cookies,
        httponly=True,
        samesite="strict",
    )
