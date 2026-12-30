import logging

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import passwords, sessions, throttle
from app.auth.csrf import verify_origin
from app.auth.dependencies import require_auth
from app.database import get_db
from app.models import AuthSession, User
from app.schemas.auth import LoginIn, SessionOut

logger = logging.getLogger("paulina_kitchen.auth")

router = APIRouter(prefix="/api/auth", tags=["auth"])

INVALID_CREDENTIALS = "Nieprawidłowy login lub hasło."


@router.post("/login", response_model=SessionOut)
def login(
    payload: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)
) -> SessionOut:
    verify_origin(request)  # ochrona przed "login CSRF"
    ip = throttle.client_ip(request)
    username = payload.username.lower()

    retry_after = throttle.retry_after_seconds(db, ip, username)
    if retry_after is not None:
        logger.warning("Logowanie zablokowane (limit prób), ip=%s", ip)
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Zbyt wiele nieudanych prób logowania. Spróbuj ponownie za kilka minut.",
            headers={"Retry-After": str(retry_after)},
        )

    user = db.scalar(select(User).where(User.username == username))
    if user is None:
        passwords.dummy_verify(payload.password)
        valid = False
    else:
        valid = passwords.verify_password(user.password_hash, payload.password)

    if not valid:
        throttle.register_failure(db, ip, username)
        db.commit()
        # Nie logujemy loginu ani hasła (użytkownik mógł wpisać hasło w pole loginu).
        logger.warning("Nieudana próba logowania, ip=%s", ip)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, INVALID_CREDENTIALS)

    throttle.reset_failures(db, ip)
    if passwords.needs_rehash(user.password_hash):
        user.password_hash = passwords.hash_password(payload.password)
    sessions.purge_expired_sessions(db)
    token, session = sessions.create_session(db, user)
    db.commit()

    sessions.set_session_cookie(response, token)
    logger.info("Zalogowano, ip=%s", ip)
    return SessionOut(username=user.username, csrf_token=session.csrf_token)


@router.get("/me", response_model=SessionOut)
def me(session: AuthSession = Depends(require_auth)) -> SessionOut:
    """Stan sesji + token CSRF dla frontendu (odczytywany po załadowaniu strony)."""
    return SessionOut(username=session.user.username, csrf_token=session.csrf_token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    response: Response,
    session: AuthSession = Depends(require_auth),
    db: Session = Depends(get_db),
) -> None:
    db.delete(session)  # unieważnienie po stronie serwera, nie tylko usunięcie ciasteczka
    db.commit()
    sessions.clear_session_cookie(response)
