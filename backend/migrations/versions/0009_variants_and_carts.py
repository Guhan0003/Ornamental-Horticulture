"""Pot sizes (plant variants), carts and wishlists

Four tables for the cart module (ACCOUNTS_AND_ORDERS.md §4, decision D1), shaped
exactly like app/models/plant_variant.py and app/models/cart.py:

- `plant_variants`: the sizes a plant is sold in. At most one default per plant,
  held by a partial unique index on Postgres and SQLite alike.
- `carts`, `cart_items`: a signed-in customer's cart. No prices are stored.
- `wishlist_items`: plants saved for later.

Every existing plant is given its default variant here, copied from its own price
columns, so that the shop has a size to put in a cart from the moment this runs,
and nothing on any plant page changes. That copy is one INSERT ... SELECT, which
runs the same on both databases. From then on the application keeps the two in
step (app/services/variants.py).

Otherwise purely additive: the plant routes never read these tables, and the
cart routes exist only with ACCOUNTS_ENABLED. Every constraint and index is
named, so the downgrade can find them on Postgres and SQLite alike. There are no
server defaults, as in 0008: rows are written through the models.

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-29
"""
from alembic import op
import sqlalchemy as sa

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def _timestamp(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False)


def _foreign_key(column: str, target: str, table: str) -> sa.Column:
    target_table = target.split(".")[0]
    return sa.Column(
        column,
        sa.Integer(),
        sa.ForeignKey(target, name=f"fk_{table}_{column}_{target_table}", ondelete="CASCADE"),
        nullable=False,
    )


def _backfill_default_variants(variants: sa.Table) -> None:
    """One default variant per plant, priced exactly as the plant is."""
    plants = sa.table(
        "plants",
        sa.column("id", sa.Integer()),
        sa.column("price_minor", sa.Integer()),
        sa.column("original_price_minor", sa.Integer()),
        sa.column("currency", sa.String()),
        sa.column("price_note", sa.String()),
        sa.column("availability", sa.String()),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    copied = sa.select(
        plants.c.id,
        sa.literal("", sa.String()),
        plants.c.price_minor,
        plants.c.original_price_minor,
        plants.c.currency,
        plants.c.price_note,
        plants.c.availability,
        sa.literal(0, sa.Integer()),
        sa.true(),
        # The size has existed, priced like this, for as long as the plant has.
        plants.c.created_at,
        plants.c.updated_at,
    )
    op.execute(
        variants.insert().from_select(
            [
                "plant_id",
                "label",
                "price_minor",
                "original_price_minor",
                "currency",
                "price_note",
                "availability",
                "sort_order",
                "is_default",
                "created_at",
                "updated_at",
            ],
            copied,
        )
    )


def upgrade() -> None:
    variants = op.create_table(
        "plant_variants",
        sa.Column("id", sa.Integer(), primary_key=True),
        _foreign_key("plant_id", "plants.id", "plant_variants"),
        sa.Column("label", sa.String(80), nullable=False),
        sa.Column("sku", sa.String(64), nullable=True),
        sa.Column("price_minor", sa.Integer(), nullable=True),
        sa.Column("original_price_minor", sa.Integer(), nullable=True),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("price_note", sa.String(120), nullable=False),
        sa.Column("availability", sa.String(20), nullable=False),
        sa.Column("stock_quantity", sa.Integer(), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False),
        _timestamp("created_at"),
        _timestamp("updated_at"),
        sa.UniqueConstraint("sku", name="uq_plant_variants_sku"),
    )
    op.create_index("ix_plant_variants_plant_id", "plant_variants", ["plant_id"])
    op.create_index(
        "uq_plant_variants_one_default",
        "plant_variants",
        ["plant_id"],
        unique=True,
        postgresql_where=sa.text("is_default"),
        sqlite_where=sa.text("is_default"),
    )
    _backfill_default_variants(variants)

    op.create_table(
        "carts",
        sa.Column("id", sa.Integer(), primary_key=True),
        _foreign_key("user_id", "users.id", "carts"),
        _timestamp("created_at"),
        _timestamp("updated_at"),
        sa.UniqueConstraint("user_id", name="uq_carts_user_id"),
    )

    op.create_table(
        "cart_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        _foreign_key("cart_id", "carts.id", "cart_items"),
        _foreign_key("variant_id", "plant_variants.id", "cart_items"),
        sa.Column("quantity", sa.Integer(), nullable=False),
        _timestamp("added_at"),
        sa.UniqueConstraint("cart_id", "variant_id", name="uq_cart_items_cart_id_variant_id"),
    )
    op.create_index("ix_cart_items_variant_id", "cart_items", ["variant_id"])

    op.create_table(
        "wishlist_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        _foreign_key("user_id", "users.id", "wishlist_items"),
        _foreign_key("plant_id", "plants.id", "wishlist_items"),
        _timestamp("added_at"),
        sa.UniqueConstraint("user_id", "plant_id", name="uq_wishlist_items_user_id_plant_id"),
    )
    op.create_index("ix_wishlist_items_plant_id", "wishlist_items", ["plant_id"])


def downgrade() -> None:
    # Every cart and wishlist goes with this, and every size but what the plant's
    # own columns still say (the default's prices are kept there in step).
    op.drop_index("ix_wishlist_items_plant_id", table_name="wishlist_items")
    op.drop_table("wishlist_items")

    op.drop_index("ix_cart_items_variant_id", table_name="cart_items")
    op.drop_table("cart_items")

    op.drop_table("carts")

    op.drop_index("uq_plant_variants_one_default", table_name="plant_variants")
    op.drop_index("ix_plant_variants_plant_id", table_name="plant_variants")
    op.drop_table("plant_variants")
