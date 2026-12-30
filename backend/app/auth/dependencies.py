"""Zależności FastAPI wymuszające logowanie i ochronę CSRF."""

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.auth.csrf import SAFE_METHODS, verify_csrf_token, verify_origin
from app.auth.sessions import find_valid_session
from app.config import get_settings
from app.database import get_db
from app.models import AuthSession


def get_current_session(request: Request, db: Session = Depends(get_db)) -> AuthSession:
    token = request.cookies.get(get_settings().session_cookie_name)
    session = find_valid_session(db, token)
    if session is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Musisz się zalogować.")
    return session


def require_auth(
    request: Request, session: AuthSession = Depends(get_current_session)
) -> AuthSession:
    """Wymaga zalogowania; dla metod modyfikujących dodatkowo weryfikuje CSRF.

    Dołączana na poziomie routera (dependencies=[...]), więc żaden nowy
    endpoint w chronionym routerze nie zostanie przypadkiem bez ochrony.
    """
    if request.method not in SAFE_METHODS:
        verify_origin(request)
        verify_csrf_token(request, session)
    return session
