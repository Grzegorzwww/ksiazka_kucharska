from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.auth.dependencies import require_auth
from app.database import get_db
from app.schemas.category import CategoryIn, CategoryOut, CategoryUpdate
from app.services import categories

router = APIRouter(
    prefix="/api/categories", tags=["categories"], dependencies=[Depends(require_auth)]
)


def _out(category, count: int) -> CategoryOut:
    return CategoryOut(
        id=category.id, name=category.name, sort_order=category.sort_order, recipe_count=count
    )


@router.get("", response_model=list[CategoryOut])
def list_categories(db: Session = Depends(get_db)) -> list[CategoryOut]:
    return [_out(category, count) for category, count in categories.list_categories(db)]


@router.post("", response_model=CategoryOut, status_code=status.HTTP_201_CREATED)
def create_category(payload: CategoryIn, db: Session = Depends(get_db)) -> CategoryOut:
    return _out(categories.create_category(db, payload.name), 0)


@router.put("/{category_id}", response_model=CategoryOut)
def update_category(
    category_id: int, payload: CategoryUpdate, db: Session = Depends(get_db)
) -> CategoryOut:
    category = categories.get_category(db, category_id)
    category = categories.update_category(db, category, payload.name, payload.sort_order)
    return _out(category, categories.recipe_count(db, category.id))


@router.delete("/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_category(category_id: int, db: Session = Depends(get_db)) -> None:
    """Przepisy z tej kategorii zostają - tracą tylko przypisanie do kategorii."""
    categories.delete_category(db, categories.get_category(db, category_id))
