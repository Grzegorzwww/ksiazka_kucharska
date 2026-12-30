from sqlalchemy import func, select

from app.models import Ingredient, Recipe, RecipeIngredient
from tests.helpers import category_ids, create_recipe, ingredients, recipe_payload


# ---------- dodawanie i odczyt ----------

def test_create_recipe_returns_full_details(auth_client):
    recipe = create_recipe(auth_client)
    assert recipe["title"] == "Naleśniki"
    assert recipe["categories"] == [{"id": 1, "name": "Śniadanie"}]
    assert recipe["preparation_time"] == 30 and recipe["servings"] == 4
    assert recipe["steps"] == ["Wymieszaj składniki.", "Odstaw na 15 minut.", "Smaż na patelni."]
    assert [(i["name"], i["quantity"], i["unit"]) for i in recipe["ingredients"]] == [
        ("Mąka pszenna", 300, "g"),
        ("Mleko", 500, "ml"),
        ("Jajka", 2, "szt."),
        ("Masło", 50, "g"),
        ("Sól", None, "szczypta"),
    ]
    assert recipe["image_url"] is None
    assert recipe["is_favorite"] is False
    assert recipe["created_at"].endswith("Z") or "+00:00" in recipe["created_at"]


def test_get_recipe(auth_client):
    created = create_recipe(auth_client)
    response = auth_client.get(f"/api/recipes/{created['id']}")
    assert response.status_code == 200
    assert response.json() == created


def test_get_missing_recipe_returns_404(auth_client):
    response = auth_client.get("/api/recipes/9999")
    assert response.status_code == 404
    assert response.json() == {"detail": "Nie znaleziono przepisu."}


def test_minimal_recipe_only_title(auth_client):
    response = auth_client.post("/api/recipes", json={"title": "Herbata"})
    assert response.status_code == 201
    body = response.json()
    assert body["ingredients"] == [] and body["steps"] == [] and body["categories"] == []


def test_text_fields_are_trimmed_and_empty_become_null(auth_client):
    recipe = create_recipe(
        auth_client, title="  Zupa   pomidorowa ", description="   ", notes="", category_ids=[]
    )
    assert recipe["title"] == "Zupa pomidorowa"
    assert recipe["description"] is None and recipe["notes"] is None


# ---------- walidacja ----------

def test_validation_errors_are_readable(auth_client):
    payload = recipe_payload(
        title="",
        servings=0,
        preparation_time=-5,
        ingredients=[{"name": "   ", "quantity": -1}],
        unknown_field=True,
    )
    response = auth_client.post("/api/recipes", json=payload)
    assert response.status_code == 422
    body = response.json()
    assert body["detail"] == "Popraw zaznaczone pola."
    errors = {e["field"]: e["message"] for e in body["errors"]}
    assert errors["title"] == "To pole nie może być puste."
    assert errors["servings"] == "Wartość nie może być mniejsza niż 1."
    assert errors["preparation_time"] == "Wartość nie może być mniejsza niż 0."
    assert errors["ingredients.0.name"] == "To pole nie może być puste."
    assert errors["ingredients.0.quantity"] == "Wartość nie może być mniejsza niż 0."
    assert errors["unknown_field"] == "Nieznane pole."
    assert all(set(e) == {"field", "message"} for e in body["errors"])  # bez "input"


def test_ingredient_name_without_letters_rejected(auth_client):
    response = auth_client.post("/api/recipes", json=recipe_payload(ingredients=ingredients("!!!")))
    assert response.status_code == 422
    assert response.json()["errors"][0]["message"] == "Nazwa musi zawierać litery lub cyfry."


def test_too_long_title_rejected(auth_client):
    response = auth_client.post("/api/recipes", json=recipe_payload(title="a" * 151))
    assert response.status_code == 422
    assert "maks. 150" in response.json()["errors"][0]["message"]


def test_nonexistent_category_rejected(auth_client):
    response = auth_client.post("/api/recipes", json=recipe_payload(category_ids=[1, 999]))
    assert response.status_code == 422
    assert response.json()["errors"] == [
        {"field": "category_ids", "message": "Wybrana kategoria nie istnieje."}
    ]


def test_recipe_with_several_categories(auth_client):
    ids = category_ids(auth_client)
    recipe = create_recipe(
        auth_client,
        category_ids=[ids["Imprezowe"], ids["Deser"], ids["Deser"], ids["Na słodko"]],
    )
    # bez powtórzeń, w kolejności kategorii z ustawień
    assert [c["name"] for c in recipe["categories"]] == ["Deser", "Na słodko", "Imprezowe"]
    counts = {c["name"]: c["recipe_count"] for c in auth_client.get("/api/categories").json()}
    assert counts["Deser"] == counts["Imprezowe"] == counts["Na słodko"] == 1
    assert counts["Obiad"] == 0

    for name in ("Deser", "Imprezowe"):
        found = auth_client.get("/api/recipes", params={"category_id": ids[name]}).json()
        assert [r["id"] for r in found] == [recipe["id"]]


def test_invalid_json_body(auth_client):
    response = auth_client.post(
        "/api/recipes", content=b"{zly json", headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 422
    assert response.json()["errors"][0]["message"] == "Nieprawidłowy format danych (JSON)."


def test_nan_quantity_rejected(auth_client):
    response = auth_client.post(
        "/api/recipes",
        content=b'{"title": "X", "ingredients": [{"name": "Mleko", "quantity": NaN}]}',
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 422


# ---------- edycja ----------

def test_update_replaces_ingredients_and_steps(auth_client, db):
    recipe = create_recipe(auth_client)
    payload = recipe_payload(
        title="Naleśniki z serem",
        category_ids=[5],
        ingredients=[
            {"name": "Mleko", "quantity": 400, "unit": "ml"},
            {"name": "Ser twarogowy", "quantity": 250, "unit": "g"},
        ],
        steps=["Usmaż naleśniki.", "Nałóż ser i zwiń."],
    )
    response = auth_client.put(f"/api/recipes/{recipe['id']}", json=payload)
    assert response.status_code == 200
    body = response.json()
    assert body["title"] == "Naleśniki z serem"
    assert [c["name"] for c in body["categories"]] == ["Deser"]
    assert [i["name"] for i in body["ingredients"]] == ["Mleko", "Ser twarogowy"]
    assert body["steps"] == ["Usmaż naleśniki.", "Nałóż ser i zwiń."]
    assert db.scalar(select(func.count(RecipeIngredient.id))) == 2


def test_update_removes_unused_ingredients_from_dictionary(auth_client, db):
    recipe = create_recipe(auth_client, ingredients=ingredients("Szafran", "Mleko"))
    auth_client.put(
        f"/api/recipes/{recipe['id']}", json=recipe_payload(ingredients=ingredients("Mleko"))
    )
    names = set(db.scalars(select(Ingredient.normalized_name)))
    assert "szafran" not in names
    assert {"mleko", "sol", "pieprz", "woda", "olej"} <= names  # podstawowe zostają


def test_update_missing_recipe_returns_404(auth_client):
    assert auth_client.put("/api/recipes/999", json=recipe_payload()).status_code == 404


# ---------- usuwanie ----------

def test_delete_recipe(auth_client, db):
    recipe = create_recipe(auth_client)
    assert auth_client.delete(f"/api/recipes/{recipe['id']}").status_code == 204
    assert auth_client.get(f"/api/recipes/{recipe['id']}").status_code == 404
    assert db.scalar(select(func.count(RecipeIngredient.id))) == 0
    assert auth_client.delete(f"/api/recipes/{recipe['id']}").status_code == 404


# ---------- ulubione i statystyki ----------

def test_toggle_favorite(auth_client):
    recipe = create_recipe(auth_client)
    response = auth_client.put(f"/api/recipes/{recipe['id']}/favorite", json={"is_favorite": True})
    assert response.status_code == 200 and response.json()["is_favorite"] is True

    favorites = auth_client.get("/api/recipes", params={"favorite": True}).json()
    assert [r["id"] for r in favorites] == [recipe["id"]]

    auth_client.put(f"/api/recipes/{recipe['id']}/favorite", json={"is_favorite": False})
    assert auth_client.get("/api/recipes", params={"favorite": True}).json() == []


def test_stats(auth_client):
    create_recipe(auth_client, is_favorite=True)
    create_recipe(auth_client, title="Omlet")
    assert auth_client.get("/api/stats").json() == {
        "recipe_count": 2,
        "favorite_count": 1,
        "category_count": 7,
    }


def test_list_newest_first_with_limit(auth_client):
    for title in ("Pierwszy", "Drugi", "Trzeci"):
        create_recipe(auth_client, title=title)
    recent = auth_client.get("/api/recipes", params={"limit": 2}).json()
    assert [r["title"] for r in recent] == ["Trzeci", "Drugi"]


# ---------- słownik składników ----------

def test_inflected_ingredient_names_share_one_dictionary_entry(auth_client, db):
    create_recipe(auth_client, title="A", ingredients=ingredients("Jajka", "Mleko"))
    create_recipe(auth_client, title="B", ingredients=ingredients("jajko", "MLEKA"))
    create_recipe(auth_client, title="C", ingredients=ingredients("jajek", "jaja"))

    egg_ids = set(
        db.scalars(
            select(RecipeIngredient.ingredient_id)
            .join(Ingredient)
            .where(Ingredient.match_key == "jajk")
        )
    )
    assert len(egg_ids) == 1
    assert db.scalar(select(func.count(Ingredient.id)).where(Ingredient.match_key == "mlek")) == 1


def test_display_name_preserved_per_recipe(auth_client):
    create_recipe(auth_client, title="A", ingredients=ingredients("Jajka"))
    second = create_recipe(auth_client, title="B", ingredients=ingredients("jajko"))
    assert second["ingredients"][0]["name"] == "Jajko"


def test_different_products_stay_separate(auth_client, db):
    create_recipe(
        auth_client,
        ingredients=ingredients(
            "Mąka", "Mak", "Masło", "Masło orzechowe", "Oliwa z oliwek", "Oliwki", "Ser", "Seler"
        ),
    )
    names = set(db.scalars(select(Ingredient.name)))
    assert {
        "Mąka", "Mak", "Masło", "Masło orzechowe", "Oliwa z oliwek", "Oliwki", "Ser", "Seler"
    } <= names


def test_same_ingredient_twice_in_recipe(auth_client, db):
    recipe = create_recipe(
        auth_client,
        ingredients=[
            {"name": "Masło", "quantity": 100, "unit": "g"},
            {"name": "masła", "quantity": 50, "unit": "g"},
        ],
    )
    assert len(recipe["ingredients"]) == 2
    assert recipe["ingredients"][0]["ingredient_id"] == recipe["ingredients"][1]["ingredient_id"]
    assert db.scalar(select(func.count(Recipe.id))) == 1


def test_ingredient_suggestions(auth_client):
    create_recipe(auth_client, title="A", ingredients=ingredients("Mleko", "Mąka"))
    create_recipe(auth_client, title="B", ingredients=ingredients("Mleko kokosowe", "Masło"))

    names = [s["name"] for s in auth_client.get("/api/ingredients", params={"q": "mle"}).json()]
    assert names[:2] == ["Mleko", "Mleko kokosowe"]

    by_diacritics = auth_client.get("/api/ingredients", params={"q": "MĄK"}).json()
    assert [s["name"] for s in by_diacritics] == ["Mąka"]

    top = auth_client.get("/api/ingredients").json()
    assert top[0]["recipe_count"] >= 1
