from pydantic import BaseModel

from app.schemas.common import IngredientName, InputModel


class IngredientSuggestion(BaseModel):
    id: int
    name: str
    recipe_count: int


class StapleIn(InputModel):
    name: IngredientName


class StapleOut(BaseModel):
    ingredient_id: int
    name: str
