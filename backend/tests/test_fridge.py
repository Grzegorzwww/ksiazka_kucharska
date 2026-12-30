import pytest

from tests.helpers import create_recipe


def _lines(*items):
    return [{"name": name, "quantity": qty, "unit": unit} for name, qty, unit in items]


@pytest.fixture
def cookbook(auth_client):
    create_recipe(
        auth_client,
        title="Naleśniki",
        ingredients=_lines(
            ("Mąka pszenna", 300, "g"), ("Mleko", 500, "ml"), ("Jajka", 2, "szt."),
            ("Masło", 50, "g"), ("Sól", None, "szczypta"),
        ),
    )
    create_recipe(
        auth_client,
        title="Jajecznica",
        ingredients=_lines(("Jajka", 3, "szt."), ("Masło", 10, "g"), ("Sól", None, None)),
    )
    create_recipe(
        auth_client,
        title="Kurczak curry",
        ingredients=_lines(
            ("Filet z kurczaka", 500, "g"), ("Mleko kokosowe", 400, "ml"),
            ("Curry", 2, "łyżki"), ("Olej", 2, "łyżki"),
        ),
    )
    create_recipe(
        auth_client,
        title="Placki ziemniaczane",
        ingredients=_lines(
            ("Ziemniaki", 1, "kg"), ("Jajko", 1, "szt."), ("Mąka", 2, "łyżki"),
            ("Cebula", 1, "szt."), ("Olej", None, None), ("Sól", None, None),
        ),
    )


def _fridge(client, *names, **options):
    response = client.post("/api/fridge", json={"ingredients": list(names), **options})
    assert response.status_code == 200, response.text
    return response.json()


def _by_title(body):
    return {result["recipe"]["title"]: result for result in body["results"]}


def test_best_mode_shows_percent_available_and_missing(auth_client, cookbook):
    body = _fridge(auth_client, "Mleko", "Jajka", "Mąka", "Masło")
    results = _by_title(body)

    nalesniki = results["Naleśniki"]
    assert nalesniki["total_count"] == 5
    assert nalesniki["available_count"] == 5  # sól = składnik podstawowy
    assert nalesniki["missing_count"] == 0
    assert nalesniki["match_percent"] == 100
    assert nalesniki["missing"] == []

    placki = results["Placki ziemniaczane"]
    assert placki["available_count"] == 4  # jajko, mąka, olej, sól
    assert placki["missing_count"] == 2
    assert placki["match_percent"] == 67
    assert {m["name"] for m in placki["missing"]} == {"Ziemniaki", "Cebula"}
    assert placki["missing"][0] == {"name": "Ziemniaki", "quantity": 1.0, "unit": "kg"}


def test_best_mode_sorted_by_match(auth_client, cookbook):
    body = _fridge(auth_client, "Mleko", "Jajka", "Mąka", "Masło")
    titles = [r["recipe"]["title"] for r in body["results"]]
    # Remis 100% -> wyżej przepis wykorzystujący więcej posiadanych składników (4 vs 2).
    # "Kurczak curry" nie występuje: "mleko" nie zastępuje "mleka kokosowego".
    assert titles == ["Naleśniki", "Jajecznica", "Placki ziemniaczane"]
    percents = [r["match_percent"] for r in body["results"]]
    assert percents == sorted(percents, reverse=True)


def test_staples_toggle(auth_client, cookbook):
    with_staples = _by_title(_fridge(auth_client, "jajka", "masło"))["Jajecznica"]
    assert with_staples["missing_count"] == 0

    without = _fridge(auth_client, "jajka", "masło", use_staples=False)
    assert without["staples"] == []
    jajecznica = _by_title(without)["Jajecznica"]
    assert [m["name"] for m in jajecznica["missing"]] == ["Sól"]
    assert jajecznica["match_percent"] == 67


def test_staples_alone_do_not_produce_results(auth_client, cookbook):
    body = _fridge(auth_client, "sushi")
    assert body["results"] == []
    assert body["query"] == [{"name": "Sushi", "recognized": False}]
    assert set(body["staples"]) == {"Sól", "Pieprz", "Woda", "Olej"}


def test_contains_mode_requires_all_selected(auth_client, cookbook):
    one = _fridge(auth_client, "jajka", mode="contains")
    assert {r["recipe"]["title"] for r in one["results"]} == {
        "Naleśniki", "Jajecznica", "Placki ziemniaczane",
    }
    both = _fridge(auth_client, "jajka", "mleko", mode="contains")
    assert [r["recipe"]["title"] for r in both["results"]] == ["Naleśniki"]


def test_contains_mode_ignores_unknown_ingredients(auth_client, cookbook):
    body = _fridge(auth_client, "jajka", "smocze jajo z marsa", mode="contains")
    assert body["query"][1]["recognized"] is False
    assert len(body["results"]) == 3


def test_inflected_input_matches(auth_client, cookbook):
    body = _fridge(auth_client, "jajek", "masłem", mode="contains")
    assert {r["recipe"]["title"] for r in body["results"]} == {"Naleśniki", "Jajecznica"}


def test_general_name_matches_specific_ingredient(auth_client, cookbook):
    body = _fridge(auth_client, "kurczak", mode="contains")
    assert [r["recipe"]["title"] for r in body["results"]] == ["Kurczak curry"]


def test_specific_input_matches_general_ingredient(auth_client, cookbook):
    # Mam "mąkę pszenną" -> pasuje też przepis wymagający po prostu "mąki".
    body = _fridge(auth_client, "mąka pszenna", mode="contains")
    assert {r["recipe"]["title"] for r in body["results"]} == {"Naleśniki", "Placki ziemniaczane"}


def test_similar_products_are_not_confused(auth_client, cookbook):
    # "mleko kokosowe" to inny produkt niż "mleko" w naleśnikach.
    body = _fridge(auth_client, "mleko kokosowe", mode="contains")
    assert [r["recipe"]["title"] for r in body["results"]] == ["Kurczak curry"]


def test_duplicate_ingredient_lines_counted_once(auth_client):
    create_recipe(
        auth_client,
        title="Ciasto z kremem",
        ingredients=_lines(("Masło", 100, "g"), ("Mąka", 200, "g"), ("masła", 50, "g")),
    )
    result = _fridge(auth_client, "masło")["results"][0]
    assert result["total_count"] == 2
    assert result["match_percent"] == 50


def test_fridge_validation(auth_client):
    response = auth_client.post("/api/fridge", json={"ingredients": []})
    assert response.status_code == 422
    assert response.json()["errors"][0] == {"field": "ingredients", "message": "Za mało pozycji (min. 1)."}
    assert auth_client.post("/api/fridge", json={"ingredients": ["x"], "mode": "all"}).status_code == 422
    too_many = {"ingredients": [f"skladnik {i}" for i in range(31)]}
    assert auth_client.post("/api/fridge", json=too_many).status_code == 422


def test_fridge_does_not_store_anything(auth_client, cookbook):
    before = auth_client.get("/api/ingredients", params={"limit": 50}).json()
    _fridge(auth_client, "kawior", "trufle")
    assert auth_client.get("/api/ingredients", params={"limit": 50}).json() == before


# ---------- składniki podstawowe ----------

def test_manage_staples(auth_client, cookbook):
    staples = auth_client.get("/api/pantry-staples").json()
    assert {s["name"] for s in staples} == {"Sól", "Pieprz", "Woda", "Olej"}

    added = auth_client.post("/api/pantry-staples", json={"name": "cukier"})
    assert added.status_code == 201
    assert auth_client.post("/api/pantry-staples", json={"name": "Cukru"}).status_code == 409

    salt = next(s for s in staples if s["name"] == "Sól")
    assert auth_client.delete(f"/api/pantry-staples/{salt['ingredient_id']}").status_code == 204
    jajecznica = _by_title(_fridge(auth_client, "jajka", "masło"))["Jajecznica"]
    assert [m["name"] for m in jajecznica["missing"]] == ["Sól"]

    assert auth_client.delete("/api/pantry-staples/9999").status_code == 404
