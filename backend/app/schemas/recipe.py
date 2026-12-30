from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from app.models import Recipe, RecipeIngredient
from app.schemas.common import (
    IngredientName,
    InputModel,
    LongText,
    ShortText,
    StepText,
    Title,
    Unit,
    as_utc,
)

MEDIA_URL_PREFIX = "/media/recipes/"


# ---------- wejście ----------

class IngredientLineIn(InputModel):
    name: IngredientName
    quantity: float | None = Field(default=None, ge=0, le=100_000, allow_inf_nan=False)
    unit: Unit = None


class RecipeIn(InputModel):
    title: Title
    description: ShortText = None
    category_ids: list[Annotated[int, Field(gt=0)]] = Field(default_factory=list, max_length=20)
    preparation_time: int | None = Field(default=None, ge=0, le=10_080)  # maks. tydzień
    servings: int | None = Field(default=None, ge=1, le=100)
    ingredients: list[IngredientLineIn] = Field(default_factory=list, max_length=100)
    steps: list[StepText] = Field(default_factory=list, max_length=100)
    notes: LongText = None
    is_favorite: bool = False


class FavoriteIn(InputModel):
    is_favorite: bool


class UrlIn(InputModel):
    url: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


# ---------- wyjście ----------

class CategoryRef(BaseModel):
    id: int
    name: str


class RecipeCard(BaseModel):
    """Skrócona postać przepisu do list i kart."""

    id: int
    title: str
    description: str | None
    image_url: str | None
    categories: list[CategoryRef]
    preparation_time: int | None
    servings: int | None
    is_favorite: bool
    created_at: datetime

    @staticmethod
    def _base_fields(recipe: Recipe) -> dict:
        return {
            "id": recipe.id,
            "title": recipe.title,
            "description": recipe.description,
            "image_url": f"{MEDIA_URL_PREFIX}{recipe.image_path}" if recipe.image_path else None,
            "categories": [
                CategoryRef(id=category.id, name=category.name) for category in recipe.categories
            ],
            "preparation_time": recipe.preparation_time,
            "servings": recipe.servings,
            "is_favorite": recipe.is_favorite,
            "created_at": as_utc(recipe.created_at),
        }

    @classmethod
    def from_model(cls, recipe: Recipe) -> "RecipeCard":
        return cls(**cls._base_fields(recipe))


class RecipeIngredientOut(BaseModel):
    ingredient_id: int
    name: str
    quantity: float | None
    unit: str | None

    @classmethod
    def from_model(cls, line: RecipeIngredient) -> "RecipeIngredientOut":
        return cls(
            ingredient_id=line.ingredient_id,
            name=line.display_name or line.ingredient.name,
            quantity=line.quantity,
            unit=line.unit,
        )


class RecipeOut(RecipeCard):
    notes: str | None
    updated_at: datetime
    ingredients: list[RecipeIngredientOut]
    steps: list[str]

    @classmethod
    def from_model(cls, recipe: Recipe) -> "RecipeOut":
        return cls(
            **cls._base_fields(recipe),
            notes=recipe.notes,
            updated_at=as_utc(recipe.updated_at),
            ingredients=[RecipeIngredientOut.from_model(line) for line in recipe.ingredients],
            steps=[step.text for step in recipe.steps],
        )


class StatsOut(BaseModel):
    recipe_count: int
    favorite_count: int
    category_count: int


class ImportedRecipe(BaseModel):
    """Szkic przepisu odczytany ze strony - do sprawdzenia w formularzu, nie jest zapisywany."""

    title: str
    description: str | None
    ingredients: list[str]  # linie w postaci ze strony, np. "200 g mąki"
    steps: list[str]
    servings: int | None
    preparation_time: int | None
    image_url: str | None
    source_url: str
