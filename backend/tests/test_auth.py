import logging
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from app.auth import throttle
from app.cli import CliError, create_user, set_password
from app.config import get_settings
from app.models import AuthSession, LoginAttempt, User, utcnow
from tests.helpers import PASSWORD, USERNAME, login


def _set_cookie_header(response) -> str:
    return response.headers.get("set-cookie", "")


# ---------- logowanie ----------

def test_login_success_sets_secure_session_cookie(client, user):
    response = login(client)
    assert response.status_code == 200
    body = response.json()
    assert body["username"] == USERNAME
    assert len(body["csrf_token"]) >= 32

    cookie = _set_cookie_header(response).lower()
    assert "pk_session=" in cookie
    assert "httponly" in cookie
    assert "samesite=strict" in cookie
    assert "max-age=2592000" in cookie  # 30 dni


def test_login_is_case_insensitive_for_username(client, user):
    assert login(client, username="  Paulina ").status_code == 200


def test_password_stored_as_argon2_hash(db, user):
    stored = db.scalar(select(User.password_hash))
    assert stored.startswith("$argon2id$")
    assert PASSWORD not in stored


def test_session_token_not_stored_in_plain_text(client, db, user):
    response = login(client)
    token = response.cookies.get("pk_session")
    stored = db.scalar(select(AuthSession.token_hash))
    assert token and stored != token and len(stored) == 64


@pytest.mark.parametrize(
    ("username", "password"),
    [(USERNAME, "zle-haslo-123"), ("ktos-inny", PASSWORD)],
)
def test_login_failure_has_same_generic_message(client, user, username, password):
    response = login(client, username=username, password=password)
    assert response.status_code == 401
    assert response.json() == {"detail": "Nieprawidłowy login lub hasło."}
    assert "set-cookie" not in response.headers


def test_login_validation_error_does_not_echo_password(client):
    secret = "x" * 300  # za długie hasło -> błąd walidacji
    response = client.post("/api/auth/login", json={"username": "a", "password": secret})
    assert response.status_code == 422
    assert secret not in response.text
    assert response.json()["errors"][0]["field"] == "password"


def test_production_cookie_is_secure_with_host_prefix(client, user, monkeypatch):
    monkeypatch.setattr(get_settings(), "cookie_secure", True)
    cookie = _set_cookie_header(login(client)).lower()
    assert cookie.startswith("__host-pk_session=")
    assert "secure" in cookie and "path=/" in cookie and "domain" not in cookie


def test_production_forces_secure_cookie_even_if_flag_disabled(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "cookie_secure", False)
    assert settings.use_secure_cookies is True


# ---------- sesja, wylogowanie ----------

def test_me_requires_login(client):
    response = client.get("/api/auth/me")
    assert response.status_code == 401
    assert response.json() == {"detail": "Musisz się zalogować."}


def test_me_returns_csrf_token(auth_client):
    response = auth_client.get("/api/auth/me")
    assert response.status_code == 200
    assert response.json()["csrf_token"] == auth_client.headers["X-CSRF-Token"]


def test_logout_invalidates_session_on_server(auth_client, db):
    old_cookie = auth_client.cookies.get("pk_session")
    response = auth_client.post("/api/auth/logout")
    assert response.status_code == 204
    assert db.scalar(select(AuthSession)) is None

    # Nawet ponowne użycie starego tokenu (np. skradzionego) nie działa.
    auth_client.cookies.set("pk_session", old_cookie)
    assert auth_client.get("/api/auth/me").status_code == 401


def test_expired_session_is_rejected(auth_client, db):
    db.execute(update(AuthSession).values(expires_at=utcnow() - timedelta(seconds=1)))
    db.commit()
    assert auth_client.get("/api/recipes").status_code == 401


def test_forged_session_cookie_is_rejected(client, user):
    client.cookies.set("pk_session", "a" * 43)
    assert client.get("/api/recipes").status_code == 401


# ---------- limit prób logowania ----------

def test_login_throttled_after_too_many_failures(client, user):
    for _ in range(throttle.MAX_FAILURES_PER_IP):
        assert login(client, password="zle-haslo-123").status_code == 401
    response = login(client)  # nawet poprawne hasło jest blokowane
    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) > 0


def test_throttle_survives_application_restart(make_app, user):
    with TestClient(make_app()) as first:
        for _ in range(throttle.MAX_FAILURES_PER_IP):
            login(first, password="zle-haslo-123")
    # Nowa instancja aplikacji = restart; licznik jest w bazie.
    with TestClient(make_app()) as second:
        assert login(second).status_code == 429


def test_throttle_ignores_old_attempts(client, db, user):
    old = utcnow() - throttle.WINDOW - timedelta(minutes=1)
    db.add_all(LoginAttempt(ip="testclient", username=USERNAME, attempted_at=old) for _ in range(10))
    db.commit()
    assert login(client).status_code == 200


def test_successful_login_resets_ip_counter(client, db, user):
    for _ in range(throttle.MAX_FAILURES_PER_IP - 1):
        login(client, password="zle-haslo-123")
    assert login(client).status_code == 200
    assert db.scalar(select(LoginAttempt)) is None


def test_throttle_per_username_against_distributed_attack(make_app, db, user):
    now = utcnow()
    db.add_all(
        LoginAttempt(ip=f"10.0.0.{i}", username=USERNAME, attempted_at=now)
        for i in range(throttle.MAX_FAILURES_PER_USERNAME)
    )
    db.commit()
    with TestClient(make_app()) as client:
        assert login(client).status_code == 429


def test_cf_connecting_ip_trusted_only_from_localhost(make_app, db, user, monkeypatch):
    monkeypatch.setattr(get_settings(), "trust_proxy_headers", True)
    headers = {"CF-Connecting-IP": "203.0.113.7"}

    with TestClient(make_app(), client=("127.0.0.1", 50000)) as local:
        login(local, password="zle-haslo-123", headers=headers)
    with TestClient(make_app(), client=("198.51.100.1", 50000)) as remote:
        login(remote, password="zle-haslo-123", headers=headers)

    ips = set(db.scalars(select(LoginAttempt.ip)))
    assert ips == {"203.0.113.7", "198.51.100.1"}


# ---------- logi ----------

def test_passwords_and_tokens_never_logged(client, user, caplog):
    caplog.set_level(logging.DEBUG)  # również logi SQLAlchemy
    login(client, password="Zle-Haslo-Do-Logu-999")
    response = login(client)
    token = response.cookies.get("pk_session")
    csrf = response.json()["csrf_token"]

    log_text = caplog.text
    assert "Nieudana próba logowania" in log_text
    for secret in (PASSWORD, "Zle-Haslo-Do-Logu-999", token, csrf):
        assert secret not in log_text


# ---------- CLI ----------

def test_cli_allows_only_one_user(db, user):
    with pytest.raises(CliError):
        create_user(db, "drugi", "inne-haslo-12345")


def test_cli_rejects_short_password(db):
    with pytest.raises(CliError):
        create_user(db, "paulina", "krotkie")


def test_cli_set_password_logs_out_everywhere(auth_client, db):
    set_password(db, USERNAME, "Nowe-Haslo-456789")
    assert auth_client.get("/api/auth/me").status_code == 401
    assert login(auth_client, password="Nowe-Haslo-456789").status_code == 200
