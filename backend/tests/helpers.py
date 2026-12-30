"""Funkcje pomocnicze testów (bez efektów ubocznych przy imporcie)."""

from io import BytesIO

from fastapi.testclient import TestClient
from PIL import Image

USERNAME = "paulina"
PASSWORD = "Bardzo-Tajne-Haslo-123"


def login(client: TestClient, username: str = USERNAME, password: str = PASSWORD, **kwargs):
    return client.post(
        "/api/auth/login", json={"username": username, "password": password}, **kwargs
    )


def make_image_bytes(fmt: str = "JPEG", size=(800, 600), mode: str = "RGB", **save_kwargs) -> bytes:
    color = (200, 120, 60, 128) if mode == "RGBA" else (200, 120, 60)
    image = Image.new(mode, size, color)
    buffer = BytesIO()
    image.save(buffer, format=fmt, **save_kwargs)
    return buffer.getvalue()


def recipe_payload(**overrides) -> dict:
    payload = {
        "title": "Naleśniki",
        "description": "Cienkie naleśniki na mleku.",
        "category_ids": [1],
        "preparation_time": 30,
        "servings": 4,
        "ingredients": [
            {"name": "Mąka pszenna", "quantity": 300, "unit": "g"},
            {"name": "Mleko", "quantity": 500, "unit": "ml"},
            {"name": "Jajka", "quantity": 2, "unit": "szt."},
            {"name": "Masło", "quantity": 50, "unit": "g"},
            {"name": "Sól", "quantity": None, "unit": "szczypta"},
        ],
        "steps": ["Wymieszaj składniki.", "Odstaw na 15 minut.", "Smaż na patelni."],
        "notes": "Najlepsze z dżemem.",
    }
    payload.update(overrides)
    return payload


def ingredients(*names: str) -> list[dict]:
    return [{"name": name} for name in names]


def create_recipe(client: TestClient, **overrides) -> dict:
    response = client.post("/api/recipes", json=recipe_payload(**overrides))
    assert response.status_code == 201, response.text
    return response.json()


def category_ids(client: TestClient) -> dict[str, int]:
    """Nazwa kategorii -> id (bez zgadywania numerów nadanych przez migracje)."""
    return {c["name"]: c["id"] for c in client.get("/api/categories").json()}
