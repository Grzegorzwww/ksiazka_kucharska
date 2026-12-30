"""Kategorie przepisów. Przepis może mieć kilka kategorii; usunięcie kategorii nie usuwa przepisów."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.errors import ConflictError, NotFoundError
from app.models import Category, recipe_categories
from app.services.text_normalize import clean_display_name, fold_text


def list_categories(db: Session) -> list[tuple[Category, int]]:
    rows = db.execute(
        select(Category, func.count(recipe_categories.c.recipe_id))
        .outerjoin(recipe_categories, recipe_categories.c.category_id == Category.id)
        .group_by(Category.id)
        .order_by(Category.sort_order, Category.normalized_name)
    ).all()
    return [(row[0], row[1]) for row in rows]


def get_category(db: Session, category_id: int) -> Category:
    category = db.get(Category, category_id)
    if category is None:
        raise NotFoundError("Nie znaleziono kategorii.")
    return category


def _ensure_unique(db: Session, normalized: str, exclude_id: int | None = None) -> None:
    query = select(Category.id).where(Category.normalized_name == normalized)
    if exclude_id is not None:
        query = query.where(Category.id != exclude_id)
    if db.scalar(query) is not None:
        raise ConflictError("Kategoria o tej nazwie już istnieje.", field="name")


def create_category(db: Session, name: str) -> Category:
    name = clean_display_name(name)
    normalized = fold_text(name)
    _ensure_unique(db, normalized)
    max_order = db.scalar(select(func.max(Category.sort_order))) or 0
    category = Category(name=name, normalized_name=normalized, sort_order=max_order + 10)
    db.add(category)
    db.commit()
    return category


def update_category(db: Session, category: Category, name: str, sort_order: int | None) -> Category:
    name = clean_display_name(name)
    normalized = fold_text(name)
    _ensure_unique(db, normalized, exclude_id=category.id)
    category.name = name
    category.normalized_name = normalized
    if sort_order is not None:
        category.sort_order = sort_order
    db.commit()
    return category


def delete_category(db: Session, category: Category) -> None:
    db.delete(category)
    db.commit()


def recipe_count(db: Session, category_id: int) -> int:
    return (
        db.scalar(
            select(func.count()).select_from(recipe_categories).where(
                recipe_categories.c.category_id == category_id
            )
        )
        or 0
    )
