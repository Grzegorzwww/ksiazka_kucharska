from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.recipe import RecipeIngredient


class Ingredient(Base):
    """Słownik składników.

    - name            - nazwa do wyświetlania, w formie pierwszego wpisu ("Jajka")
    - normalized_name - fold_text(name): bez diakrytyków, małe litery ("jajka")
    - match_key       - ingredient_key(name): wspólny dla odmian ("jajk");
                        UNIKALNY, więc "jajko" i "jajek" nie utworzą duplikatów.
    """

    __tablename__ = "ingredients"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    match_key: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)

    recipe_links: Mapped[list["RecipeIngredient"]] = relationship(back_populates="ingredient")
    pantry_staple: Mapped["PantryStaple | None"] = relationship(
        back_populates="ingredient", cascade="all, delete-orphan", passive_deletes=True
    )


class PantryStaple(Base):
    """Składniki podstawowe ("zawsze mam") - nie są liczone jako brakujące w trybie lodówki."""

    __tablename__ = "pantry_staples"

    id: Mapped[int] = mapped_column(primary_key=True)
    ingredient_id: Mapped[int] = mapped_column(
        ForeignKey("ingredients.id", ondelete="CASCADE"), unique=True, nullable=False
    )

    ingredient: Mapped[Ingredient] = relationship(back_populates="pantry_staple")
