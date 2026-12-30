"""Ochrona CSRF.

Dwie niezależne warstwy dla każdego żądania modyfikującego dane:
1. Token CSRF (synchronizer token) powiązany z sesją - wysyłany w nagłówku X-CSRF-Token.
   Strona atakującego nie może go odczytać (Same-Origin Policy, brak CORS).
2. Weryfikacja nagłówka Origin - jeśli jest obecny, musi być równy PUBLIC_ORIGIN.
Dodatkowo ciasteczko sesji ma SameSite=Strict.
"""

import secrets

from fastapi import HTTPException, Request, status

from app.config import get_settings
from app.models import AuthSession

CSRF_HEADER = "X-CSRF-Token"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def verify_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if origin is None:
        return
    if origin.rstrip("/") != get_settings().public_origin.rstrip("/"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Żądanie z niedozwolonego źródła.")


def verify_csrf_token(request: Request, session: AuthSession) -> None:
    sent = request.headers.get(CSRF_HEADER, "")
    if not sent or not secrets.compare_digest(sent.encode(), session.csrf_token.encode()):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Brak lub nieprawidłowy token CSRF. Odśwież stronę."
        )
