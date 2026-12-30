"""Limit nieudanych prób logowania, przechowywany w bazie (działa po restarcie aplikacji).

Polityka (okno przesuwne 15 minut):
- maks. 5 nieudanych prób z jednego adresu IP,
- maks. 20 nieudanych prób dla jednego loginu (ochrona przed atakiem rozproszonym).
Udane logowanie czyści licznik dla danego adresu IP.
"""

import ipaddress
import math
from datetime import timedelta

from fastapi import Request
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import LoginAttempt, utcnow

WINDOW = timedelta(minutes=15)
MAX_FAILURES_PER_IP = 5
MAX_FAILURES_PER_USERNAME = 20

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1"})


def client_ip(request: Request) -> str:
    host = request.client.host if request.client else "unknown"
    if get_settings().trust_proxy_headers and host in _LOOPBACK_HOSTS:
        forwarded = request.headers.get("cf-connecting-ip", "").strip()
        try:
            return str(ipaddress.ip_address(forwarded))
        except ValueError:
            pass
    return host[:45]


def retry_after_seconds(db: Session, ip: str, username: str) -> int | None:
    """Liczba sekund do odblokowania albo None, gdy logowanie jest dozwolone."""
    now = utcnow()
    since = now - WINDOW
    db.execute(delete(LoginAttempt).where(LoginAttempt.attempted_at < since))

    checks = (
        (LoginAttempt.ip, ip, MAX_FAILURES_PER_IP),
        (LoginAttempt.username, username, MAX_FAILURES_PER_USERNAME),
    )
    for column, value, limit in checks:
        recent = db.scalars(
            select(LoginAttempt.attempted_at)
            .where(column == value, LoginAttempt.attempted_at >= since)
            .order_by(LoginAttempt.attempted_at.desc())
            .limit(limit)
        ).all()
        if len(recent) >= limit:
            # Blokada trwa, dopóki najstarsza z `limit` ostatnich prób nie wyjdzie z okna.
            wait = (recent[-1] + WINDOW - now).total_seconds()
            return max(1, math.ceil(wait))
    return None


def register_failure(db: Session, ip: str, username: str) -> None:
    db.add(LoginAttempt(ip=ip, username=username[:50]))


def reset_failures(db: Session, ip: str) -> None:
    db.execute(delete(LoginAttempt).where(LoginAttempt.ip == ip))
