from typing import TYPE_CHECKING

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.recipe import Recipe


class Category(Base):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    # Postać po fold_text - unikalna, aby "Desery" i "desery" nie były dwiema kategoriami.
    normalized_name: Mapped[str] = mapped_column(String(60), unique=True, nullable=False)
    sort_order: Mapped[int] = mapped_column(default=0, nullable=False)

    # Usunięcie kategorii NIE usuwa przepisów - znika tylko powiązanie w recipe_categories.
    recipes: Mapped[list["Recipe"]] = relationship(
        secondary="recipe_categories", back_populates="categories", passive_deletes=True
    )
