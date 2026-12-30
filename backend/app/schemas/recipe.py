from datetime import datetime

from pydantic import BaseModel, Field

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
    category_id: int | None = Field(default=None, gt=0)
    preparation_time: int | None = Field(default=None, ge=0, le=10_080)  # maks. tydzień
    servings: int | None = Field(default=None, ge=1, le=100)
    ingredients: list[IngredientLineIn] = Field(default_factory=list, max_length=100)
    steps: list[StepText] = Field(default_factory=list, max_length=100)
    notes: LongText = None
    is_favorite: bool = False


class FavoriteIn(InputModel):
    is_favorite: bool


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
    category: CategoryRef | None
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
            "category": (
                CategoryRef(id=recipe.category.id, name=recipe.category.name)
                if recipe.category
                else None
            ),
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
