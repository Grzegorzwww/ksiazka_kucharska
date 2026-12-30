"""Słownik składników, dopasowywanie nazw i składniki podstawowe ("zawsze mam")."""

from collections.abc import Iterable

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.errors import ConflictError, NotFoundError
from app.models import Ingredient, PantryStaple, RecipeIngredient
from app.services.polish_stemmer import ingredient_key, stem_word
from app.services.text_normalize import clean_display_name, fold_text

IngredientCache = dict[str, Ingredient]


def get_or_create_ingredient(db: Session, name: str, cache: IngredientCache) -> Ingredient:
    """Zwraca składnik ze słownika dla dowolnej odmiany nazwy; tworzy go, jeśli nie istnieje.

    Dopasowanie po pełnym kluczu (wszystkie słowa) - "masło" i "masło orzechowe"
    pozostają osobnymi składnikami. `cache` chroni przed duplikatami w obrębie
    jednej operacji (np. "jajka" i "jajko" w tym samym przepisie).
    """
    key = ingredient_key(name)
    if key in cache:
        return cache[key]
    ingredient = db.scalar(select(Ingredient).where(Ingredient.match_key == key))
    if ingredient is None:
        display = clean_display_name(name)
        ingredient = Ingredient(name=display, normalized_name=fold_text(display), match_key=key)
        db.add(ingredient)
    cache[key] = ingredient
    return ingredient


def _words(key: str) -> list[str]:
    return key.split()


# Słowa, które tworzą INNY produkt niż sam rzeczownik: "mleko kokosowe" to nie "mleko",
# "masło orzechowe" to nie "masło", "mąka ziemniaczana" to nie zwykła "mąka".
# Wpisy w formie podstawowej - klucze liczone są tym samym stemmerem co nazwy.
# Rozbudowa: dopisz kolejne przymiotniki/określenia.
DISTINCT_PRODUCT_WORDS: frozenset[str] = frozenset(
    stem_word(fold_text(word))
    for word in (
        "kokosowe", "migdałowe", "sojowe", "owsiane", "ryżowe", "orzechowe",
        "roślinne", "skondensowane", "proszku", "ziemniaczana", "kukurydziana",
        "gryczana", "sezamowy", "lniany", "arachidowe", "czekoladowe",
    )
)


def _is_block(part: list[str], whole: list[str]) -> bool:
    """Czy `part` stoi na początku lub na końcu `whole` (np. "mąka" w "mąka pszenna")."""
    size = len(part)
    return whole[:size] == part or whole[-size:] == part


def keys_match(query_key: str, ingredient_match_key: str) -> bool:
    """Czy posiadany składnik (z zapytania) odpowiada składnikowi ze słownika.

    - ogólna nazwa pasuje do szczegółowej: "kurczak" ~ "filet z kurczaka", "mąka" ~ "mąka pszenna";
    - szczegółowa pasuje do ogólnej tylko, gdy ogólna stoi na jej początku lub końcu:
      "mąka pszenna" ~ "mąka", "czerwona cebula" ~ "cebula", ale nie "smocze jajo z marsa" ~ "jajko";
    - nigdy, gdy różnica to słowo tworzące inny produkt (DISTINCT_PRODUCT_WORDS):
      "mleko kokosowe" !~ "mleko", "masło" !~ "masło orzechowe".
    """
    query_words = _words(query_key)
    ingredient_words = _words(ingredient_match_key)
    if not query_words or not ingredient_words:
        return False
    query_set, ingredient_set = set(query_words), set(ingredient_words)
    if query_set == ingredient_set:
        return True
    if (query_set ^ ingredient_set) & DISTINCT_PRODUCT_WORDS:
        return False
    if query_set < ingredient_set:
        return True
    if ingredient_set < query_set:
        return _is_block(ingredient_words, query_words)
    return False


def resolve_ingredient_ids(dictionary: Iterable[Ingredient], name: str) -> set[int]:
    key = ingredient_key(name)
    return {ingredient.id for ingredient in dictionary if keys_match(key, ingredient.match_key)}


def suggest_ingredients(db: Session, query: str | None, limit: int) -> list[tuple[Ingredient, int]]:
    """Podpowiedzi przy wpisywaniu: najpierw trafienia od początku nazwy, potem najczęściej używane."""
    usage = func.count(RecipeIngredient.id)
    rows = db.execute(
        select(Ingredient, usage)
        .outerjoin(RecipeIngredient, RecipeIngredient.ingredient_id == Ingredient.id)
        .group_by(Ingredient.id)
    ).all()

    folded = fold_text(query or "")
    if folded:
        key = ingredient_key(folded)
        rows = [
            row for row in rows
            if row[0].normalized_name.startswith(folded)
            or any(word.startswith(folded) for word in row[0].normalized_name.split())
            or keys_match(key, row[0].match_key)
        ]
    rows.sort(
        key=lambda row: (
            not (folded and row[0].normalized_name.startswith(folded)),
            -row[1],
            row[0].normalized_name,
        )
    )
    return [(row[0], row[1]) for row in rows[:limit]]


def remove_orphan_ingredients(db: Session) -> None:
    """Usuwa ze słownika składniki nieużywane w żadnym przepisie i niebędące podstawowymi."""
    used = select(RecipeIngredient.id).where(RecipeIngredient.ingredient_id == Ingredient.id)
    staple = select(PantryStaple.id).where(PantryStaple.ingredient_id == Ingredient.id)
    db.execute(
        delete(Ingredient)
        .where(~used.exists(), ~staple.exists())
        .execution_options(synchronize_session=False)
    )


# ---------- składniki podstawowe ----------

def list_staples(db: Session) -> list[Ingredient]:
    return list(
        db.scalars(
            select(Ingredient).join(PantryStaple).order_by(Ingredient.normalized_name)
        ).all()
    )


def add_staple(db: Session, name: str) -> Ingredient:
    ingredient = get_or_create_ingredient(db, name, {})
    if ingredient.id is not None and ingredient.pantry_staple is not None:
        raise ConflictError("Ten składnik jest już na liście podstawowych.", field="name")
    db.add(PantryStaple(ingredient=ingredient))
    db.commit()
    return ingredient


def remove_staple(db: Session, ingredient_id: int) -> None:
    staple = db.scalar(select(PantryStaple).where(PantryStaple.ingredient_id == ingredient_id))
    if staple is None:
        raise NotFoundError("Nie ma takiego składnika na liście podstawowych.")
    db.delete(staple)
    db.flush()
    remove_orphan_ingredients(db)
    db.commit()
