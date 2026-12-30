from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, Column, Float, ForeignKey, Integer, String, Table, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.category import Category
    from app.models.ingredient import Ingredient

# Przepis może mieć kilka kategorii (np. "Deser" i "Imprezowe").
# Usunięcie przepisu lub kategorii usuwa tylko powiązanie.
recipe_categories = Table(
    "recipe_categories",
    Base.metadata,
    Column("recipe_id", ForeignKey("recipes.id", ondelete="CASCADE"), primary_key=True),
    Column(
        "category_id", ForeignKey("categories.id", ondelete="CASCADE"), primary_key=True, index=True
    ),
)


class Recipe(TimestampMixin, Base):
    __tablename__ = "recipes"
    __table_args__ = (
        CheckConstraint("preparation_time IS NULL OR preparation_time >= 0", name="prep_time_positive"),
        CheckConstraint("servings IS NULL OR servings > 0", name="servings_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(150), nullable=False)
    # fold_text(title) - wyszukiwanie bez względu na wielkość liter i polskie znaki
    title_normalized: Mapped[str] = mapped_column(String(150), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text)
    # Nazwa pliku względem katalogu uploads/recipes (nigdy ścieżka podana przez użytkownika)
    image_path: Mapped[str | None] = mapped_column(String(100))
    preparation_time: Mapped[int | None] = mapped_column(Integer)  # minuty
    servings: Mapped[int | None] = mapped_column(Integer)
    notes: Mapped[str | None] = mapped_column(Text)
    is_favorite: Mapped[bool] = mapped_column(default=False, nullable=False, index=True)

    categories: Mapped[list["Category"]] = relationship(
        secondary=recipe_categories,
        back_populates="recipes",
        passive_deletes=True,
        order_by="[Category.sort_order, Category.normalized_name]",
    )
    ingredients: Mapped[list["RecipeIngredient"]] = relationship(
        back_populates="recipe",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="RecipeIngredient.position",
    )
    steps: Mapped[list["RecipeStep"]] = relationship(
        back_populates="recipe",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="RecipeStep.position",
    )


class RecipeIngredient(Base):
    """Pozycja składnika w przepisie: Mąka - 300 g."""

    __tablename__ = "recipe_ingredients"

    id: Mapped[int] = mapped_column(primary_key=True)
    recipe_id: Mapped[int] = mapped_column(
        ForeignKey("recipes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # RESTRICT: składnika używanego w przepisie nie da się usunąć ze słownika.
    ingredient_id: Mapped[int] = mapped_column(
        ForeignKey("ingredients.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    # Nazwa w formie wpisanej w tym przepisie ("Jajko"), słownik może mieć inną ("Jajka").
    display_name: Mapped[str | None] = mapped_column(String(100))
    quantity: Mapped[float | None] = mapped_column(Float)  # NULL np. dla "sól do smaku"
    unit: Mapped[str | None] = mapped_column(String(20))
    position: Mapped[int] = mapped_column(default=0, nullable=False)

    recipe: Mapped[Recipe] = relationship(back_populates="ingredients")
    ingredient: Mapped["Ingredient"] = relationship(back_populates="recipe_links", lazy="joined")


class RecipeStep(Base):
    """Krok przygotowania - kolejność według position."""

    __tablename__ = "recipe_steps"

    id: Mapped[int] = mapped_column(primary_key=True)
    recipe_id: Mapped[int] = mapped_column(
        ForeignKey("recipes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)

    recipe: Mapped[Recipe] = relationship(back_populates="steps")
