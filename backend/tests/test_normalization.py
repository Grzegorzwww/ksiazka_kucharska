import importlib.util
from pathlib import Path

import pytest

from app.services.ingredients import keys_match
from app.services.polish_stemmer import ingredient_key
from app.services.text_normalize import fold_text


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Mąka", "maka"),
        ("  ŁOSOŚ   wędzony ", "losos wedzony"),
        ("Żółć, źdźbło!", "zolc zdzblo"),
        ("Śmietana 18%", "smietana 18"),
    ],
)
def test_fold_text(text, expected):
    assert fold_text(text) == expected


@pytest.mark.parametrize(
    "forms",
    [
        ["jajko", "jajka", "jajek", "jajkiem", "Jajkami", "jaja", "jajo"],
        ["mleko", "mleka", "mlekiem", "Mleku"],
        ["czosnek", "czosnku", "czosnkiem"],
        ["mąka pszenna", "mąki pszennej", "Maka pszenna", "mąkę pszenną"],
        ["cebula", "cebuli", "cebulę", "cebulą", "cebulami"],
        ["pomidor", "pomidory", "pomidorów", "pomidorami"],
        ["masło", "masła", "masłem"],
        ["cukier", "cukru", "cukrem"],
        ["marchewka", "marchewki", "marchewek"],
        ["ser", "sera", "serem"],
        ["sól", "soli", "solą"],
        # --- trudniejsze przypadki ---
        ["dynia", "dyni", "dynię", "dynią", "dynie", "dyniami"],
        ["wiśnia", "wiśni", "wiśnie", "wiśniami"],
        ["jabłko", "jabłka", "jabłek", "jabłkami"],
        ["ziemniak", "ziemniaki", "ziemniaków", "ziemniakami"],
        ["boczek", "boczku", "boczkiem"],
        ["pietruszka", "pietruszki", "pietruszkę", "pietruszką"],
        ["śmietana", "śmietany", "śmietaną", "śmietanie"],
        ["ocet", "octu", "octem"],
        ["mąka", "mące", "mąką"],
        ["drożdże", "drożdży"],
        ["pieczarki", "pieczarek", "pieczarkami"],
        ["orzechy włoskie", "orzechów włoskich", "orzechami włoskimi"],
        ["ziele angielskie", "ziela angielskiego"],
        ["liść laurowy", "liście laurowe", "liści laurowych"],
        ["ser żółty", "sera żółtego"],
        ["kasza gryczana", "kaszy gryczanej", "kaszą gryczaną"],
        ["filet z kurczaka", "filety z kurczaka", "filetem z kurczaka"],
        ["oliwa z oliwek", "oliwy z oliwek"],
    ],
)
def test_inflected_forms_share_key(forms):
    keys = {ingredient_key(form) for form in forms}
    assert len(keys) == 1, keys


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("mąka", "mak"),
        ("oliwa", "oliwki"),
        ("masło", "maślanka"),
        ("pomidor", "koncentrat pomidorowy"),
        # --- produkty o podobnych nazwach nie mogą się połączyć ---
        ("pomidory", "sos pomidorowy"),
        ("ser", "seler"),
        ("ser", "serek"),
        ("mleko", "mleczko"),
        ("kasza", "kaszanka"),
        ("cukier", "cukinia"),
        ("groch", "groszek"),
        ("mięso", "mięta"),
        ("ryż", "ryba"),
        ("sok", "sos"),
        ("kakao", "kawa"),
        ("makaron", "mak"),
        ("masło", "masło orzechowe"),
        ("mąka pszenna", "mąka żytnia"),
        ("oliwa z oliwek", "oliwki"),
    ],
)
def test_different_ingredients_have_different_keys(a, b):
    assert ingredient_key(a) != ingredient_key(b)


@pytest.mark.parametrize(
    ("name", "key"),
    [
        ("mleka", "mlek"),  # ruchome "e" tylko w formie bez końcówki
        ("czosnek", "czosnk"),
        ("jajek", "jajk"),
        ("mąki pszennej", "maka pszenn"),
    ],
)
def test_expected_keys(name, key):
    assert ingredient_key(name) == key


@pytest.mark.parametrize(
    ("have", "ingredient", "expected"),
    [
        ("kurczak", "filet z kurczaka", True),
        ("mąka", "mąka pszenna", True),
        ("mąka pszenna", "mąka", True),
        ("czerwona cebula", "cebula", True),
        ("jajek", "Jajka", True),
        ("mleko kokosowe", "mleko", False),
        ("mleko", "mleko kokosowe", False),
        ("masło", "masło orzechowe", False),
        ("mąka ziemniaczana", "mąka", False),
        ("mleko w proszku", "mleko", False),
        ("smocze jajo z marsa", "jajko", False),
        ("mąka pszenna", "mąka żytnia", False),
        ("ser", "seler", False),
    ],
)
def test_keys_match(have, ingredient, expected):
    assert keys_match(ingredient_key(have), ingredient_key(ingredient)) is expected


def test_initial_migration_seed_matches_normalization():
    path = Path(__file__).resolve().parents[1] / "migrations" / "versions" / "0001_initial.py"
    spec = importlib.util.spec_from_file_location("migration_0001", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    for name, normalized, key in module.DEFAULT_STAPLES:
        assert fold_text(name) == normalized
        assert ingredient_key(name) == key
    for name, normalized in module.DEFAULT_CATEGORIES:
        assert fold_text(name) == normalized


def test_category_migration_names_match_normalization():
    path = Path(__file__).resolve().parents[1] / "migrations" / "versions" / "0003_recipe_categories.py"
    spec = importlib.util.spec_from_file_location("migration_0003", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    for name, normalized in module.TARGET_CATEGORIES:
        assert fold_text(name) == normalized
