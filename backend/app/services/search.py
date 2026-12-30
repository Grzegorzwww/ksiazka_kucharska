"""Wyszukiwanie przepisów po nazwie, składnikach i kategorii - z sortowaniem wg trafności.

Każde słowo zapytania musi zostać znalezione (w tytule, składnikach lub kategorii).
Słowo pasuje, gdy:
  - ma ten sam rdzeń (polish_stemmer) co słowo w tekście: "jajko" ~ "jajka", albo
  - jest początkiem słowa w tekście: "mlek" ~ "mleko" (wyszukiwanie w trakcie pisania).

Punktacja (wyższa = trafniejsze):
  słowo w tytule +10, w składnikach +6, w kategorii +4;
  cały tytuł równy zapytaniu +100, zaczyna się od zapytania +50, zawiera je +25;
  składnik dokładnie równy zapytaniu (dowolna odmiana) +20.

Dane filtrujemy w Pythonie: prywatna książka kucharska to setki, nie miliony przepisów.
Przy dużej skali można przejść na SQLite FTS5 bez zmiany API.
"""

from dataclasses import dataclass
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Category, Recipe
from app.services.polish_stemmer import ingredient_key, stem_word
from app.services.recipes import recipe_load_options
from app.services.text_normalize import fold_text

SearchScope = Literal["all", "title", "ingredient"]

WEIGHT_TITLE_WORD = 10
WEIGHT_INGREDIENT_WORD = 6
WEIGHT_CATEGORY_WORD = 4
BONUS_TITLE_EXACT = 100
BONUS_TITLE_PREFIX = 50
BONUS_TITLE_CONTAINS = 25
BONUS_INGREDIENT_EXACT = 20


@dataclass(frozen=True)
class _Token:
    fold: str
    stem: str


@dataclass(frozen=True)
class _WordIndex:
    words: tuple[str, ...]
    stems: frozenset[str]

    @classmethod
    def build(cls, texts: list[str]) -> "_WordIndex":
        words = tuple(word for text in texts for word in text.split())
        return cls(words, frozenset(stem_word(word) for word in words))

    def hit(self, token: _Token) -> bool:
        return token.stem in self.stems or any(word.startswith(token.fold) for word in self.words)


def _score(recipe: Recipe, query: str, query_key: str, tokens: list[_Token], scope: SearchScope) -> int | None:
    title = _WordIndex.build([recipe.title_normalized])
    ingredients = _WordIndex.build(
        [line.ingredient.normalized_name for line in recipe.ingredients]
        + [fold_text(line.display_name) for line in recipe.ingredients if line.display_name]
    )
    category = _WordIndex.build([fold_text(item.name) for item in recipe.categories])

    score = 0
    for token in tokens:
        in_title = scope != "ingredient" and title.hit(token)
        in_ingredients = scope != "title" and ingredients.hit(token)
        in_category = scope == "all" and category.hit(token)
        if not (in_title or in_ingredients or in_category):
            return None
        score += (
            WEIGHT_TITLE_WORD * in_title
            + WEIGHT_INGREDIENT_WORD * in_ingredients
            + WEIGHT_CATEGORY_WORD * in_category
        )

    if scope != "ingredient":
        if recipe.title_normalized == query:
            score += BONUS_TITLE_EXACT
        elif recipe.title_normalized.startswith(query):
            score += BONUS_TITLE_PREFIX
        elif query in recipe.title_normalized:
            score += BONUS_TITLE_CONTAINS
    if scope != "title" and any(line.ingredient.match_key == query_key for line in recipe.ingredients):
        score += BONUS_INGREDIENT_EXACT
    return score


def search_recipes(
    db: Session,
    *,
    q: str | None = None,
    scope: SearchScope = "all",
    category_id: int | None = None,
    favorite: bool | None = None,
    limit: int = 100,
) -> list[Recipe]:
    statement = select(Recipe).options(*recipe_load_options())
    if category_id is not None:
        statement = statement.where(Recipe.categories.any(Category.id == category_id))
    if favorite is not None:
        statement = statement.where(Recipe.is_favorite == favorite)

    query = fold_text(q or "")
    if not query:
        statement = statement.order_by(Recipe.created_at.desc(), Recipe.id.desc()).limit(limit)
        return list(db.scalars(statement).unique().all())

    tokens = [_Token(word, stem_word(word)) for word in query.split()]
    query_key = ingredient_key(query)
    scored = []
    for recipe in db.scalars(statement).unique().all():
        score = _score(recipe, query, query_key, tokens, scope)
        if score is not None:
            scored.append((score, recipe))
    scored.sort(key=lambda item: (-item[0], item[1].title_normalized))
    return [recipe for _, recipe in scored[:limit]]
