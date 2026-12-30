from tests.helpers import category_ids, create_recipe

DEFAULT_CATEGORIES = [
    "Śniadanie", "Obiad", "Kolacja", "Deser", "Na słodko", "Imprezowe", "Do wypróbowania",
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
    response = auth_client.post("/api/categories", json={"name": "NA SLODKO"})
    assert response.status_code == 409
    assert response.json()["errors"] == [
        {"field": "name", "message": "Kategoria o tej nazwie już istnieje."}
    ]


def test_rename_category_and_reorder(auth_client):
    obiad = category_ids(auth_client)["Obiad"]
    response = auth_client.put(f"/api/categories/{obiad}", json={"name": "Obiady", "sort_order": 1})
    assert response.status_code == 200
    assert auth_client.get("/api/categories").json()[0]["name"] == "Obiady"


def test_rename_to_existing_name_conflicts(auth_client):
    obiad = category_ids(auth_client)["Obiad"]
    assert auth_client.put(f"/api/categories/{obiad}", json={"name": "Deser"}).status_code == 409


def test_rename_to_same_name_is_allowed(auth_client):
    obiad = category_ids(auth_client)["Obiad"]
    assert auth_client.put(f"/api/categories/{obiad}", json={"name": "obiad"}).status_code == 200


def test_delete_category_keeps_recipes(auth_client):
    ids = category_ids(auth_client)
    recipe = create_recipe(auth_client, category_ids=[ids["Śniadanie"], ids["Kolacja"]])
    assert auth_client.get("/api/categories").json()[0]["recipe_count"] == 1

    assert auth_client.delete(f"/api/categories/{ids['Śniadanie']}").status_code == 204
    kept = auth_client.get(f"/api/recipes/{recipe['id']}")
    assert kept.status_code == 200
    assert kept.json()["categories"] == [{"id": ids["Kolacja"], "name": "Kolacja"}]


def test_deleting_recipe_frees_category(auth_client):
    recipe = create_recipe(auth_client)
    auth_client.delete(f"/api/recipes/{recipe['id']}")
    assert auth_client.get("/api/categories").json()[0]["recipe_count"] == 0


def test_missing_category_returns_404(auth_client):
    assert auth_client.delete("/api/categories/999").status_code == 404
    assert auth_client.put("/api/categories/999", json={"name": "X"}).status_code == 404


def test_filter_recipes_by_category(auth_client):
    ids = category_ids(auth_client)
    dinner = create_recipe(auth_client, title="Rosół", category_ids=[ids["Obiad"]])
    create_recipe(auth_client, title="Sernik", category_ids=[ids["Deser"]])
    found = auth_client.get("/api/recipes", params={"category_id": ids["Obiad"]}).json()
    assert [r["id"] for r in found] == [dinner["id"]]
