"""Operacje na przepisach."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.errors import InvalidDataError, NotFoundError
from app.models import Category, Recipe, RecipeIngredient, RecipeStep, utcnow
from app.schemas.recipe import RecipeIn, StatsOut
from app.services import images
from app.services.ingredients import get_or_create_ingredient, remove_orphan_ingredients
from app.services.text_normalize import clean_display_name, fold_text


def recipe_load_options() -> tuple:
    return (
        selectinload(Recipe.categories),
        selectinload(Recipe.ingredients).joinedload(RecipeIngredient.ingredient),
        selectinload(Recipe.steps),
    )


def get_recipe(db: Session, recipe_id: int) -> Recipe:
    recipe = db.scalar(
        select(Recipe).where(Recipe.id == recipe_id).options(*recipe_load_options())
    )
    if recipe is None:
        raise NotFoundError("Nie znaleziono przepisu.")
    return recipe


def _apply(db: Session, recipe: Recipe, data: RecipeIn) -> None:
    wanted = list(dict.fromkeys(data.category_ids))  # bez powtórzeń, w podanej kolejności
    categories = (
        list(db.scalars(select(Category).where(Category.id.in_(wanted)))) if wanted else []
    )
    if len(categories) != len(wanted):
        raise InvalidDataError("Wybrana kategoria nie istnieje.", field="category_ids")

    recipe.title = " ".join(data.title.split())
    recipe.title_normalized = fold_text(recipe.title)
    recipe.description = data.description
    recipe.categories = categories
    recipe.preparation_time = data.preparation_time
    recipe.servings = data.servings
    recipe.notes = data.notes
    recipe.is_favorite = data.is_favorite
    recipe.updated_at = utcnow()

    cache: dict = {}
    recipe.ingredients.clear()
    for position, line in enumerate(data.ingredients):
        recipe.ingredients.append(
            RecipeIngredient(
                ingredient=get_or_create_ingredient(db, line.name, cache),
                display_name=clean_display_name(line.name),
                quantity=line.quantity,
                unit=line.unit,
                position=position,
            )
        )

    recipe.steps.clear()
    recipe.steps.extend(
        RecipeStep(position=position, text=text) for position, text in enumerate(data.steps, start=1)
    )


def create_recipe(db: Session, data: RecipeIn) -> Recipe:
    recipe = Recipe()
    _apply(db, recipe, data)
    db.add(recipe)
    db.commit()
    return get_recipe(db, recipe.id)


def update_recipe(db: Session, recipe: Recipe, data: RecipeIn) -> Recipe:
    _apply(db, recipe, data)
    db.flush()
    remove_orphan_ingredients(db)
    db.commit()
    return recipe


def delete_recipe(db: Session, recipe: Recipe) -> None:
    image = recipe.image_path
    db.delete(recipe)
    db.flush()
    remove_orphan_ingredients(db)
    db.commit()
    images.delete_recipe_image(image)


def set_favorite(db: Session, recipe: Recipe, is_favorite: bool) -> Recipe:
    recipe.is_favorite = is_favorite
    db.commit()
    return recipe


def set_image(db: Session, recipe: Recipe, data: bytes) -> Recipe:
    filename = images.save_recipe_image(data)
    old_image = recipe.image_path
    recipe.image_path = filename
    recipe.updated_at = utcnow()
    try:
        db.commit()
    except Exception:
        db.rollback()
        images.delete_recipe_image(filename)
        raise
    images.delete_recipe_image(old_image)
    return recipe


def remove_image(db: Session, recipe: Recipe) -> None:
    old_image = recipe.image_path
    recipe.image_path = None
    db.commit()
    images.delete_recipe_image(old_image)


def get_stats(db: Session) -> StatsOut:
    return StatsOut(
        recipe_count=db.scalar(select(func.count(Recipe.id))) or 0,
        favorite_count=db.scalar(select(func.count(Recipe.id)).where(Recipe.is_favorite)) or 0,
        category_count=db.scalar(select(func.count(Category.id))) or 0,
    )
