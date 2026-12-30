import pytest

from tests.helpers import category_ids, create_recipe, ingredients


@pytest.fixture
def cookbook(auth_client):
    """Mała książka kucharska do testów wyszukiwania."""
    ids = category_ids(auth_client)
    return {
        "nalesniki": create_recipe(
            auth_client,
            title="Naleśniki",
            category_ids=[ids["Śniadanie"]],
            ingredients=ingredients("Mąka pszenna", "Mleko", "Jajka", "Masło"),
        ),
        "omlet": create_recipe(
            auth_client,
            title="Omlet z pomidorami",
            category_ids=[ids["Śniadanie"]],
            ingredients=ingredients("Jajko", "Pomidory", "Sól"),
        ),
        "pomidorowa": create_recipe(
            auth_client,
            title="Zupa pomidorowa",
            category_ids=[ids["Obiad"]],
            ingredients=ingredients("Koncentrat pomidorowy", "Bulion", "Śmietana"),
        ),
        "kurczak": create_recipe(
            auth_client,
            title="Kurczak w sosie śmietanowym",
            category_ids=[ids["Obiad"], ids["Kolacja"]],
            ingredients=ingredients("Filet z kurczaka", "Śmietana", "Czosnek"),
        ),
        "mlekowe": create_recipe(
            auth_client,
            title="Mleko z miodem",
            category_ids=[ids["Na słodko"]],
            ingredients=ingredients("Mleko", "Miód"),
        ),
    }


def _search(client, **params):
    response = client.get("/api/recipes", params=params)
    assert response.status_code == 200, response.text
    return [r["title"] for r in response.json()]


def test_search_by_title_ignores_case_and_diacritics(auth_client, cookbook):
    assert _search(auth_client, q="NALESNIKI") == ["Naleśniki"]
    assert _search(auth_client, q="naleśn") == ["Naleśniki"]


def test_search_by_ingredient_finds_all_recipes_with_it(auth_client, cookbook):
    assert set(_search(auth_client, q="mleko")) == {"Naleśniki", "Mleko z miodem"}


@pytest.mark.parametrize("query", ["jajko", "jajka", "jajek", "JAJ"])
def test_search_by_inflected_ingredient(auth_client, cookbook, query):
    assert set(_search(auth_client, q=query)) == {"Naleśniki", "Omlet z pomidorami"}


def test_search_by_ingredient_word_inside_longer_name(auth_client, cookbook):
    assert _search(auth_client, q="kurczak") == ["Kurczak w sosie śmietanowym"]
    assert "Naleśniki" in _search(auth_client, q="mąka")


def test_search_by_category_name(auth_client, cookbook):
    assert _search(auth_client, q="kolacja") == ["Kurczak w sosie śmietanowym"]
    assert set(_search(auth_client, q="śniadanie")) == {"Naleśniki", "Omlet z pomidorami"}


def test_results_sorted_by_relevance(auth_client, cookbook):
    # Tytuł "Mleko z miodem" zaczyna się od zapytania -> przed przepisem z mlekiem tylko w składnikach.
    assert _search(auth_client, q="mleko") == ["Mleko z miodem", "Naleśniki"]
    # Przepis z "pomidor" w tytule i w składnikach > tylko w tytule.
    assert _search(auth_client, q="pomidor")[0] == "Omlet z pomidorami"


def test_all_query_words_must_match(auth_client, cookbook):
    assert _search(auth_client, q="omlet pomidory") == ["Omlet z pomidorami"]
    assert _search(auth_client, q="omlet kurczak") == []


@pytest.mark.parametrize("query", ["jajka pomidory", "pomidory, jajko", "Jajka; POMIDORY!"])
def test_search_by_several_ingredients_requires_all(auth_client, cookbook, query):
    assert _search(auth_client, q=query) == ["Omlet z pomidorami"]


def test_search_by_several_ingredients_across_recipes(auth_client, cookbook):
    assert _search(auth_client, q="śmietana, czosnek") == ["Kurczak w sosie śmietanowym"]
    assert _search(auth_client, q="mleko, miód, mąka") == []


def test_search_scope_title_and_ingredient(auth_client, cookbook):
    assert _search(auth_client, q="mleko", scope="title") == ["Mleko z miodem"]
    assert set(_search(auth_client, q="śmietana", scope="ingredient")) == {
        "Zupa pomidorowa", "Kurczak w sosie śmietanowym",
    }


def test_search_combined_with_filters(auth_client, cookbook):
    breakfast = category_ids(auth_client)["Śniadanie"]
    assert _search(auth_client, q="jajka", category_id=breakfast) == ["Naleśniki", "Omlet z pomidorami"]
    auth_client.put(f"/api/recipes/{cookbook['omlet']['id']}/favorite", json={"is_favorite": True})
    assert _search(auth_client, q="jajka", favorite=True) == ["Omlet z pomidorami"]


def test_search_no_results_and_punctuation_only(auth_client, cookbook):
    assert _search(auth_client, q="sushi") == []
    assert len(_search(auth_client, q="!!!")) == 5  # brak słów -> zwykła lista


def test_search_input_is_not_sql(auth_client, cookbook):
    assert _search(auth_client, q="' OR 1=1 --") == []
    assert _search(auth_client, q="%") == _search(auth_client)  # brak liter = brak filtra


def test_search_query_validation(auth_client):
    response = auth_client.get("/api/recipes", params={"q": "x" * 101})
    assert response.status_code == 422
    assert response.json()["errors"][0]["field"] == "q"
    assert auth_client.get("/api/recipes", params={"scope": "notes"}).status_code == 422
