"""Wiele kategorii na przepis + nowy zestaw kategorii.

- tabela recipe_categories zastępuje kolumnę recipes.category_id (dotychczasowe
  przypisania są przenoszone),
- kategorie: Śniadanie, Obiad, Kolacja, Deser, Na słodko, Imprezowe, Do wypróbowania.
  "Śniadania", "Dania główne", "Desery" dostają nowe nazwy (przypisane przepisy zostają),
  stare domyślne kategorie bez przepisów są usuwane, kategorie dodane przez użytkownika
  zostają na końcu listy.

Revision ID: 0003_recipe_categories
Revises: 0002_login_attempts_display_name
Create Date: 2027-01-05
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_recipe_categories"
down_revision: str | None = "0002_login_attempts_display_name"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# (nazwa, normalized_name) - wpisane literalnie, test pilnuje zgodności z fold_text().
TARGET_CATEGORIES = [
    ("Śniadanie", "sniadanie"),
    ("Obiad", "obiad"),
    ("Kolacja", "kolacja"),
    ("Deser", "deser"),
    ("Na słodko", "na slodko"),
    ("Imprezowe", "imprezowe"),
    ("Do wypróbowania", "do wyprobowania"),
]
# nowa nazwa -> stara domyślna kategoria, która ją dostaje
RENAMED_FROM = {"sniadanie": "sniadania", "obiad": "dania glowne", "deser": "desery"}
# stare domyślne kategorie usuwane, o ile nie mają przepisów
OBSOLETE_DEFAULTS = ["zupy", "salatki", "wypieki", "przekaski", "napoje"]


def _move_category_links() -> None:
    op.create_table(
        "recipe_categories",
        sa.Column("recipe_id", sa.Integer(), nullable=False),
        sa.Column("category_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["recipe_id"], ["recipes.id"],
            name=op.f("fk_recipe_categories_recipe_id_recipes"), ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["category_id"], ["categories.id"],
            name=op.f("fk_recipe_categories_category_id_categories"), ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("recipe_id", "category_id", name=op.f("pk_recipe_categories")),
    )
    op.create_index(
        op.f("ix_recipe_categories_category_id"), "recipe_categories", ["category_id"]
    )
    op.execute(
        "INSERT INTO recipe_categories (recipe_id, category_id) "
        "SELECT r.id, r.category_id FROM recipes r "
        "JOIN categories c ON c.id = r.category_id"
    )
    with op.batch_alter_table("recipes") as batch:
        batch.drop_index("ix_recipes_category_id")
        batch.drop_constraint("fk_recipes_category_id_categories", type_="foreignkey")
        batch.drop_column("category_id")


def _update_category_set() -> None:
    bind = op.get_bind()
    existing = {
        row.normalized_name: row.id
        for row in bind.execute(sa.text("SELECT id, normalized_name FROM categories"))
    }

    for name, normalized in TARGET_CATEGORIES:
        old = RENAMED_FROM.get(normalized)
        if normalized in existing or old not in existing:
            continue
        category_id = existing.pop(old)
        bind.execute(
            sa.text("UPDATE categories SET name = :name, normalized_name = :norm WHERE id = :id"),
            {"name": name, "norm": normalized, "id": category_id},
        )
        existing[normalized] = category_id

    for normalized in OBSOLETE_DEFAULTS:
        category_id = existing.get(normalized)
        if category_id is None:
            continue
        used = bind.execute(
            sa.text("SELECT 1 FROM recipe_categories WHERE category_id = :id LIMIT 1"),
            {"id": category_id},
        ).first()
        if used is None:
            bind.execute(sa.text("DELETE FROM categories WHERE id = :id"), {"id": category_id})
            del existing[normalized]

    for name, normalized in TARGET_CATEGORIES:
        if normalized not in existing:
            bind.execute(
                sa.text(
                    "INSERT INTO categories (name, normalized_name, sort_order) "
                    "VALUES (:name, :norm, 0)"
                ),
                {"name": name, "norm": normalized},
            )

    # Kolejność: najpierw docelowe kategorie, potem pozostałe w dotychczasowej kolejności.
    target_order = {normalized: index for index, (_, normalized) in enumerate(TARGET_CATEGORIES)}
    rows = bind.execute(
        sa.text("SELECT id, normalized_name FROM categories ORDER BY sort_order, normalized_name")
    ).all()
    others = [row.id for row in rows if row.normalized_name not in target_order]
    for row in rows:
        if row.normalized_name in target_order:
            order = (target_order[row.normalized_name] + 1) * 10
        else:
            order = (len(TARGET_CATEGORIES) + 1 + others.index(row.id)) * 10
        bind.execute(
            sa.text("UPDATE categories SET sort_order = :order WHERE id = :id"),
            {"order": order, "id": row.id},
        )


def upgrade() -> None:
    _move_category_links()
    _update_category_set()


def downgrade() -> None:
    # Kategorie nie wracają do starego zestawu; przepis zachowuje pierwszą ze swoich kategorii.
    with op.batch_alter_table("recipes") as batch:
        batch.add_column(sa.Column("category_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_recipes_category_id_categories", "categories",
            ["category_id"], ["id"], ondelete="SET NULL",
        )
        batch.create_index("ix_recipes_category_id", ["category_id"])
    op.execute(
        "UPDATE recipes SET category_id = ("
        "SELECT MIN(category_id) FROM recipe_categories rc WHERE rc.recipe_id = recipes.id)"
    )
    op.drop_index(op.f("ix_recipe_categories_category_id"), table_name="recipe_categories")
    op.drop_table("recipe_categories")
