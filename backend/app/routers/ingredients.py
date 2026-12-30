from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.auth.dependencies import require_auth
from app.database import get_db
from app.schemas.fridge import FridgeIn, FridgeOut
from app.schemas.ingredient import IngredientSuggestion, StapleIn, StapleOut
from app.services import fridge, ingredients

router = APIRouter(prefix="/api", tags=["ingredients"], dependencies=[Depends(require_auth)])


@router.get("/ingredients", response_model=list[IngredientSuggestion])
def suggest_ingredients(
    q: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=10, ge=1, le=50),
    db: Session = Depends(get_db),
) -> list[IngredientSuggestion]:
    return [
        IngredientSuggestion(id=ingredient.id, name=ingredient.name, recipe_count=count)
        for ingredient, count in ingredients.suggest_ingredients(db, q, limit)
    ]


@router.get("/pantry-staples", response_model=list[StapleOut])
def list_staples(db: Session = Depends(get_db)) -> list[StapleOut]:
    return [StapleOut(ingredient_id=i.id, name=i.name) for i in ingredients.list_staples(db)]


@router.post("/pantry-staples", response_model=StapleOut, status_code=status.HTTP_201_CREATED)
def add_staple(payload: StapleIn, db: Session = Depends(get_db)) -> StapleOut:
    ingredient = ingredients.add_staple(db, payload.name)
    return StapleOut(ingredient_id=ingredient.id, name=ingredient.name)


@router.delete("/pantry-staples/{ingredient_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_staple(ingredient_id: int, db: Session = Depends(get_db)) -> None:
    ingredients.remove_staple(db, ingredient_id)


@router.post("/fridge", response_model=FridgeOut)
def what_can_i_cook(payload: FridgeIn, db: Session = Depends(get_db)) -> FridgeOut:
    """"Co mam w lodówce?" - POST, bo lista składników to treść zapytania (nic nie jest zapisywane)."""
    return fridge.find_recipes(db, payload)
