"""Dostęp bez autoryzacji i ochrona CSRF dla WSZYSTKICH endpointów."""

import re

from fastapi.testclient import TestClient

from tests.helpers import create_recipe, login

UNSAFE_METHODS = {"post", "put", "patch", "delete"}
PUBLIC_ENDPOINTS = {("post", "/api/auth/login")}


def _endpoints(app):
    """Wszystkie endpointy z publicznego schematu OpenAPI (z parametrami zastąpionymi przez 1)."""
    for path, operations in app.openapi()["paths"].items():
        concrete = re.sub(r"\{[^}]+\}", "1", path)
        for method in operations:
            yield method, path, concrete


def test_openapi_lists_expected_endpoints(app):
    paths = {path for _, path, _ in _endpoints(app)}
    assert {"/api/recipes", "/api/fridge", "/api/categories", "/media/recipes/{filename}"} <= paths


def test_every_endpoint_requires_login(client, app):
    checked = 0
    for method, path, concrete in _endpoints(app):
        if (method, path) in PUBLIC_ENDPOINTS:
            continue
        response = client.request(method.upper(), concrete, json={})
        assert response.status_code == 401, f"{method.upper()} {path} -> {response.status_code}"
        checked += 1
    assert checked >= 15


def test_every_modifying_endpoint_requires_csrf_token(auth_client, app):
    auth_client.headers.pop("X-CSRF-Token")
    checked = 0
    for method, path, concrete in _endpoints(app):
        if method not in UNSAFE_METHODS or (method, path) in PUBLIC_ENDPOINTS:
            continue
        response = auth_client.request(method.upper(), concrete, json={})
        assert response.status_code == 403, f"{method.upper()} {path} -> {response.status_code}"
        checked += 1
    assert checked >= 10


def test_wrong_csrf_token_rejected(auth_client):
    auth_client.headers["X-CSRF-Token"] = "nieprawidlowy-token"
    response = auth_client.post("/api/categories", json={"name": "Grill"})
    assert response.status_code == 403
    assert "CSRF" in response.json()["detail"]


def test_csrf_token_from_other_session_rejected(make_app, user):
    with TestClient(make_app()) as first, TestClient(make_app()) as second:
        first_token = login(first).json()["csrf_token"]
        login(second)
        second.headers["X-CSRF-Token"] = first_token
        assert second.post("/api/categories", json={"name": "Grill"}).status_code == 403


def test_foreign_origin_rejected_even_with_valid_token(auth_client):
    response = auth_client.post(
        "/api/categories", json={"name": "Grill"}, headers={"Origin": "https://evil.example"}
    )
    assert response.status_code == 403


def test_same_origin_accepted(auth_client):
    response = auth_client.post(
        "/api/categories", json={"name": "Grill"}, headers={"Origin": "http://testserver"}
    )
    assert response.status_code == 201


def test_login_from_foreign_origin_rejected(client, user):
    response = login(client, headers={"Origin": "https://evil.example"})
    assert response.status_code == 403


def test_login_requires_json_body(client, user):
    """Formularz HTML z obcej strony nie wyśle JSON-a bez preflight CORS."""
    response = client.post(
        "/api/auth/login", data={"username": "paulina", "password": "Bardzo-Tajne-Haslo-123"}
    )
    assert response.status_code == 422


def test_safe_methods_do_not_need_csrf(auth_client):
    auth_client.headers.pop("X-CSRF-Token")
    assert auth_client.get("/api/recipes").status_code == 200


def test_data_of_logged_out_user_not_accessible(auth_client):
    recipe = create_recipe(auth_client)
    auth_client.post("/api/auth/logout")
    assert auth_client.get(f"/api/recipes/{recipe['id']}").status_code == 401
