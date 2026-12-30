from pydantic import BaseModel, Field

from app.schemas.common import CategoryName, InputModel


class CategoryIn(InputModel):
    name: CategoryName


class CategoryUpdate(InputModel):
    name: CategoryName
    sort_order: int | None = Field(default=None, ge=0, le=100_000)


class CategoryOut(BaseModel):
    id: int
    name: str
    sort_order: int
    recipe_count: int
