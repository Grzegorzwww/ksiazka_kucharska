"""Funkcja "Co mam w lodówce?".

Lista posiadanych składników jest tymczasowa (tylko w zapytaniu) - nic nie jest zapisywane.

Tryby:
  contains - przepisy zawierające WSZYSTKIE rozpoznane, wybrane składniki,
  best     - przepisy zawierające choć jeden wybrany składnik, sortowane wg dopasowania.

Składniki podstawowe (sól, pieprz, ...) przy use_staples=True liczą się jako dostępne.
Sortowanie: % dopasowania malejąco -> mniej brakujących -> więcej użytych składników użytkownika.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Ingredient, Recipe, RecipeIngredient
from app.schemas.fridge import FridgeIn, FridgeMatch, FridgeOut, FridgeQueryItem, MissingIngredient
from app.schemas.recipe import RecipeCard
from app.services.ingredients import list_staples, resolve_ingredient_ids
from app.services.recipes import recipe_load_options
from app.services.text_normalize import clean_display_name

MAX_RESULTS = 100


def _unique_lines(recipe: Recipe) -> list[RecipeIngredient]:
    """Pozycje składników bez powtórzeń (np. masło do ciasta i do kremu liczy się raz)."""
    seen: set[int] = set()
    lines = []
    for line in recipe.ingredients:
        if line.ingredient_id not in seen:
            seen.add(line.ingredient_id)
            lines.append(line)
    return lines


def _line_name(line: RecipeIngredient) -> str:
    return line.display_name or line.ingredient.name


def find_recipes(db: Session, data: FridgeIn) -> FridgeOut:
    dictionary = db.scalars(select(Ingredient)).all()

    query_items: list[FridgeQueryItem] = []
    groups: list[set[int]] = []  # dla każdego wpisu: pasujące składniki ze słownika
    for name in data.ingredients:
        ids = resolve_ingredient_ids(dictionary, name)
        query_items.append(FridgeQueryItem(name=clean_display_name(name), recognized=bool(ids)))
        if ids:
            groups.append(ids)
    have_ids = set().union(*groups)

    staples = list_staples(db) if data.use_staples else []
    staple_ids = {ingredient.id for ingredient in staples}
    available_ids = have_ids | staple_ids

    ranked: list[tuple[tuple, FridgeMatch]] = []
    if groups:
        recipes = db.scalars(select(Recipe).options(*recipe_load_options())).unique().all()
        for recipe in recipes:
            lines = _unique_lines(recipe)
            recipe_ids = {line.ingredient_id for line in lines}
            if not lines:
                continue
            if data.mode == "contains":
                if not all(group & recipe_ids for group in groups):
                    continue
            elif not recipe_ids & have_ids:
                continue

            available = [line for line in lines if line.ingredient_id in available_ids]
            missing = [line for line in lines if line.ingredient_id not in available_ids]
            percent = round(100 * len(available) / len(lines))
            match = FridgeMatch(
                recipe=RecipeCard.from_model(recipe),
                total_count=len(lines),
                available_count=len(available),
                missing_count=len(missing),
                match_percent=percent,
                available=[_line_name(line) for line in available],
                missing=[
                    MissingIngredient(name=_line_name(line), quantity=line.quantity, unit=line.unit)
                    for line in missing
                ],
            )
            sort_key = (-percent, len(missing), -len(recipe_ids & have_ids), recipe.title_normalized)
            ranked.append((sort_key, match))

    ranked.sort(key=lambda item: item[0])
    return FridgeOut(
        mode=data.mode,
        query=query_items,
        staples=[ingredient.name for ingredient in staples],
        results=[match for _, match in ranked[:MAX_RESULTS]],
    )
