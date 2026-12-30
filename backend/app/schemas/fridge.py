from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.common import IngredientName, InputModel
from app.schemas.recipe import RecipeCard

FridgeMode = Literal["contains", "best"]


class FridgeIn(InputModel):
    ingredients: list[IngredientName] = Field(min_length=1, max_length=30)
    # contains - przepisy zawierające WSZYSTKIE wybrane składniki
    # best     - przepisy najlepiej dopasowane (zawierające choć jeden), sortowane wg % dopasowania
    mode: FridgeMode = "best"
    use_staples: bool = True  # "Podstawowe składniki zawsze mam"


class FridgeQueryItem(BaseModel):
    name: str
    recognized: bool  # False = żaden przepis nie zawiera takiego składnika


class MissingIngredient(BaseModel):
    name: str
    quantity: float | None
    unit: str | None


class FridgeMatch(BaseModel):
    recipe: RecipeCard
    total_count: int
    available_count: int
    missing_count: int
    match_percent: int
    available: list[str]
    missing: list[MissingIngredient]


class FridgeOut(BaseModel):
    mode: FridgeMode
    query: list[FridgeQueryItem]
    staples: list[str]
    results: list[FridgeMatch]
