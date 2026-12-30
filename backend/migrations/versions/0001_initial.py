"""Schemat początkowy + dane startowe (kategorie, składniki podstawowe).

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-29
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Wartości normalized_name / match_key wpisane literalnie (a nie liczone funkcją),
# aby migracja dawała zawsze ten sam wynik, niezależnie od przyszłych zmian w kodzie.
# Test tests/test_normalization.py pilnuje zgodności z ingredient_key().
DEFAULT_CATEGORIES = [
    ("Śniadania", "sniadania"),
    ("Zupy", "zupy"),
    ("Dania główne", "dania glowne"),
    ("Sałatki", "salatki"),
    ("Desery", "desery"),
    ("Wypieki", "wypieki"),
    ("Przekąski", "przekaski"),
    ("Napoje", "napoje"),
]

DEFAULT_STAPLES = [
    # (name, normalized_name, match_key)
    ("Sól", "sol", "sol"),
    ("Pieprz", "pieprz", "pieprz"),
    ("Woda", "woda", "wod"),
    ("Olej", "olej", "olej"),
]


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("username", sa.String(length=50), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("username", name=op.f("uq_users_username")),
    )
    op.create_table(
        "auth_sessions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("csrf_token", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"],
            name=op.f("fk_auth_sessions_user_id_users"), ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_auth_sessions")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_auth_sessions_token_hash")),
    )
    op.create_index(op.f("ix_auth_sessions_user_id"), "auth_sessions", ["user_id"])
    op.create_index(op.f("ix_auth_sessions_expires_at"), "auth_sessions", ["expires_at"])

    categories = op.create_table(
        "categories",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=60), nullable=False),
        sa.Column("normalized_name", sa.String(length=60), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_categories")),
        sa.UniqueConstraint("normalized_name", name=op.f("uq_categories_normalized_name")),
    )

    ingredients = op.create_table(
        "ingredients",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("normalized_name", sa.String(length=100), nullable=False),
        sa.Column("match_key", sa.String(length=100), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ingredients")),
        sa.UniqueConstraint("match_key", name=op.f("uq_ingredients_match_key")),
    )
    op.create_index(op.f("ix_ingredients_normalized_name"), "ingredients", ["normalized_name"])

    staples = op.create_table(
        "pantry_staples",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("ingredient_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["ingredient_id"], ["ingredients.id"],
            name=op.f("fk_pantry_staples_ingredient_id_ingredients"), ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pantry_staples")),
        sa.UniqueConstraint("ingredient_id", name=op.f("uq_pantry_staples_ingredient_id")),
    )

    op.create_table(
        "recipes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=150), nullable=False),
        sa.Column("title_normalized", sa.String(length=150), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("image_path", sa.String(length=100), nullable=True),
        sa.Column("category_id", sa.Integer(), nullable=True),
        sa.Column("preparation_time", sa.Integer(), nullable=True),
        sa.Column("servings", sa.Integer(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("is_favorite", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "preparation_time IS NULL OR preparation_time >= 0",
            name=op.f("ck_recipes_prep_time_positive"),
        ),
        sa.CheckConstraint(
            "servings IS NULL OR servings > 0", name=op.f("ck_recipes_servings_positive")
        ),
        sa.ForeignKeyConstraint(
            ["category_id"], ["categories.id"],
            name=op.f("fk_recipes_category_id_categories"), ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_recipes")),
    )
    op.create_index(op.f("ix_recipes_title_normalized"), "recipes", ["title_normalized"])
    op.create_index(op.f("ix_recipes_category_id"), "recipes", ["category_id"])
    op.create_index(op.f("ix_recipes_is_favorite"), "recipes", ["is_favorite"])

    op.create_table(
        "recipe_ingredients",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("recipe_id", sa.Integer(), nullable=False),
        sa.Column("ingredient_id", sa.Integer(), nullable=False),
        sa.Column("quantity", sa.Float(), nullable=True),
        sa.Column("unit", sa.String(length=20), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["ingredient_id"], ["ingredients.id"],
            name=op.f("fk_recipe_ingredients_ingredient_id_ingredients"), ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["recipe_id"], ["recipes.id"],
            name=op.f("fk_recipe_ingredients_recipe_id_recipes"), ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_recipe_ingredients")),
    )
    op.create_index(op.f("ix_recipe_ingredients_recipe_id"), "recipe_ingredients", ["recipe_id"])
    op.create_index(
        op.f("ix_recipe_ingredients_ingredient_id"), "recipe_ingredients", ["ingredient_id"]
    )

    op.create_table(
        "recipe_steps",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("recipe_id", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["recipe_id"], ["recipes.id"],
            name=op.f("fk_recipe_steps_recipe_id_recipes"), ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_recipe_steps")),
    )
    op.create_index(op.f("ix_recipe_steps_recipe_id"), "recipe_steps", ["recipe_id"])

    # --- dane startowe ---
    op.bulk_insert(
        categories,
        [
            {"name": name, "normalized_name": norm, "sort_order": i * 10}
            for i, (name, norm) in enumerate(DEFAULT_CATEGORIES, start=1)
        ],
    )
    op.bulk_insert(
        ingredients,
        [
            {"id": i, "name": name, "normalized_name": norm, "match_key": key}
            for i, (name, norm, key) in enumerate(DEFAULT_STAPLES, start=1)
        ],
    )
    op.bulk_insert(
        staples, [{"ingredient_id": i} for i in range(1, len(DEFAULT_STAPLES) + 1)]
    )


def downgrade() -> None:
    op.drop_table("recipe_steps")
    op.drop_table("recipe_ingredients")
    op.drop_table("recipes")
    op.drop_table("pantry_staples")
    op.drop_table("ingredients")
    op.drop_table("categories")
    op.drop_table("auth_sessions")
    op.drop_table("users")
