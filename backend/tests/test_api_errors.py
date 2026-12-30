"""Format błędów, nagłówki bezpieczeństwa, limit rozmiaru treści i izolacja bazy testowej."""

from fastapi.testclient import TestClient

from app.config import PROJECT_ROOT, get_settings


def test_tests_use_separate_temporary_database(db):
    url = str(db.get_bind().url)
    assert str(PROJECT_ROOT / "data") not in url
    assert str(get_settings().data_path) in url  # tmp_path danego testu


def test_unknown_api_route_returns_json_404(client):
    response = client.get("/api/nie-ma-takiego")
    assert response.status_code == 404
    assert response.json() == {"detail": "Nie znaleziono."}


def test_wrong_method_returns_json_405(auth_client):
    response = auth_client.patch("/api/recipes")
    assert response.status_code == 405
    assert response.json() == {"detail": "Niedozwolona metoda."}


def test_unhandled_exception_hides_internal_details(make_app):
    app = make_app()

    @app.get("/api/test-boom")
    def boom():
        raise RuntimeError("/home/secret/path/database.py: tajny szczegół")

    # Trasa dodana po create_app() trafia za montowanie frontendu ("/" łapie wszystko) - przenosimy ją na początek.
    app.router.routes.insert(0, app.router.routes.pop())

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/api/test-boom")
    assert response.status_code == 500
    assert response.json() == {"detail": "Wystąpił nieoczekiwany błąd serwera. Spróbuj ponownie."}
    assert "secret" not in response.text and "Traceback" not in response.text


def test_security_headers(client):
    response = client.get("/api/auth/me")
    headers = response.headers
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert "default-src 'self'" in headers["content-security-policy"]
    assert "frame-ancestors 'none'" in headers["content-security-policy"]
    assert headers["cache-control"] == "no-store"


def test_body_too_large_rejected_by_content_length(auth_client, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)
    response = auth_client.post(
        "/api/recipes", content=b"x" * (2 * 1024 * 1024), headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 413


def test_body_too_large_rejected_when_streamed(auth_client, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)

    def chunks():
        for _ in range(40):
            yield b"x" * (64 * 1024)

    response = auth_client.post(
        "/api/recipes", content=chunks(), headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 413
    assert response.json() == {"detail": "Przesłane dane są za duże."}
