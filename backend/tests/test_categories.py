from tests.helpers import create_recipe

DEFAULT_CATEGORIES = [
    "Śniadania", "Zupy", "Dania główne", "Sałatki", "Desery", "Wypieki", "Przekąski", "Napoje",
]


def test_default_categories(auth_client):
    categories = auth_client.get("/api/categories").json()
    assert [c["name"] for c in categories] == DEFAULT_CATEGORIES
    assert all(c["recipe_count"] == 0 for c in categories)


def test_create_category_goes_last(auth_client):
    response = auth_client.post("/api/categories", json={"name": "  grill  "})
    assert response.status_code == 201
    assert response.json()["name"] == "Grill"
    assert auth_client.get("/api/categories").json()[-1]["name"] == "Grill"


def test_duplicate_category_ignoring_case_and_diacritics(auth_client):
    response = auth_client.post("/api/categories", json={"name": "SALATKI"})
    assert response.status_code == 409
    assert response.json()["errors"] == [
        {"field": "name", "message": "Kategoria o tej nazwie już istnieje."}
    ]


def test_rename_category_and_reorder(auth_client):
    response = auth_client.put("/api/categories/2", json={"name": "Zupy i kremy", "sort_order": 1})
    assert response.status_code == 200
    assert auth_client.get("/api/categories").json()[0]["name"] == "Zupy i kremy"


def test_rename_to_existing_name_conflicts(auth_client):
    assert auth_client.put("/api/categories/2", json={"name": "Desery"}).status_code == 409


def test_rename_to_same_name_is_allowed(auth_client):
    assert auth_client.put("/api/categories/2", json={"name": "zupy"}).status_code == 200


def test_delete_category_keeps_recipes(auth_client):
    recipe = create_recipe(auth_client, category_id=1)
    assert auth_client.get("/api/categories").json()[0]["recipe_count"] == 1

    assert auth_client.delete("/api/categories/1").status_code == 204
    kept = auth_client.get(f"/api/recipes/{recipe['id']}")
    assert kept.status_code == 200
    assert kept.json()["category"] is None


def test_missing_category_returns_404(auth_client):
    assert auth_client.delete("/api/categories/999").status_code == 404
    assert auth_client.put("/api/categories/999", json={"name": "X"}).status_code == 404


def test_filter_recipes_by_category(auth_client):
    soup = create_recipe(auth_client, title="Rosół", category_id=2)
    create_recipe(auth_client, title="Sernik", category_id=6)
    found = auth_client.get("/api/recipes", params={"category_id": 2}).json()
    assert [r["id"] for r in found] == [soup["id"]]
