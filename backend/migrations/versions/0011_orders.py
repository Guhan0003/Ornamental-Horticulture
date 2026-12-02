"""Orders, their lines, their timeline, their payments, the payment webhooks, and the daily order numbers

Six tables for orders (the orders contract, M4), shaped exactly like
app/models/order.py:

- `orders`: one order, with its address, contact, prices and totals copied in.
  Its user is SET NULL when the account goes, so the shop's books keep it.
- `order_items`: one line each, a copy of the plant and size as ordered. The
  plant and size it came from are SET NULL if they are deleted later.
- `order_events`: every change of status or payment, the order's timeline.
- `payments`: one row per attempt to pay (PayU, or the simulated provider in
  development), or per payment recorded by hand. `provider_order_id` is unique:
  a PayU reply or webhook names exactly one attempt by its txnid.
- `payment_events`: each provider webhook accepted, kept once by its event id.
- `order_number_counters`: the last number given out on each IST day.

Purely additive: nothing existing reads these tables. Every constraint and index
is named, so the downgrade can find them on Postgres and SQLite alike. No server
defaults, as in 0008: rows are written through the models.

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-01
"""
from alembic import op
import sqlalchemy as sa

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def _when(name: str, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def _order_id(table: str) -> sa.Column:
    return sa.Column(
        "order_id",
        sa.Integer(),
        sa.ForeignKey("orders.id", name=f"fk_{table}_order_id_orders", ondelete="CASCADE"),
        nullable=False,
    )


def upgrade() -> None:
    op.create_table(
        "orders",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("public_id", sa.String(32), nullable=False),
        sa.Column("number", sa.String(20), nullable=False),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", name="fk_orders_user_id_users", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("payment_status", sa.String(20), nullable=False),
        sa.Column("payment_provider", sa.String(20), nullable=False),
        sa.Column("channel", sa.String(20), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("item_count", sa.Integer(), nullable=False),
        sa.Column("subtotal_minor", sa.Integer(), nullable=False),
        sa.Column("delivery_fee_minor", sa.Integer(), nullable=False),
        sa.Column("total_minor", sa.Integer(), nullable=False),
        sa.Column("contact_name", sa.String(120), nullable=False),
        sa.Column("contact_phone", sa.String(16), nullable=False),
        sa.Column("contact_email", sa.String(254), nullable=True),
        sa.Column("recipient_name", sa.String(120), nullable=False),
        sa.Column("recipient_phone", sa.String(16), nullable=False),
        sa.Column("line1", sa.String(200), nullable=False),
        sa.Column("line2", sa.String(200), nullable=False),
        sa.Column("landmark", sa.String(120), nullable=False),
        sa.Column("city", sa.String(100), nullable=False),
        sa.Column("district", sa.String(100), nullable=False),
        sa.Column("state", sa.String(100), nullable=False),
        sa.Column("pincode", sa.String(6), nullable=False),
        sa.Column("country", sa.String(2), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=True),
        sa.Column("longitude", sa.Float(), nullable=True),
        sa.Column("customer_note", sa.String(500), nullable=False),
        sa.Column("idempotency_key", sa.String(64), nullable=False),
        _when("placed_at"),
        _when("paid_at", nullable=True),
        _when("confirmed_at", nullable=True),
        _when("packed_at", nullable=True),
        _when("shipped_at", nullable=True),
        _when("delivered_at", nullable=True),
        _when("cancelled_at", nullable=True),
        sa.Column("cancel_reason", sa.String(500), nullable=False),
        sa.Column("cancelled_by", sa.String(20), nullable=True),
        _when("created_at"),
        _when("updated_at"),
        sa.UniqueConstraint("public_id", name="uq_orders_public_id"),
        sa.UniqueConstraint("number", name="uq_orders_number"),
        sa.UniqueConstraint(
            "user_id", "idempotency_key", name="uq_orders_user_id_idempotency_key"
        ),
    )
    op.create_index("ix_orders_user_id_placed_at", "orders", ["user_id", "placed_at"])
    op.create_index("ix_orders_status_placed_at", "orders", ["status", "placed_at"])
    op.create_index("ix_orders_placed_at", "orders", ["placed_at"])

    op.create_table(
        "order_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        _order_id("order_items"),
        sa.Column(
            "plant_id",
            sa.Integer(),
            sa.ForeignKey("plants.id", name="fk_order_items_plant_id_plants", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "variant_id",
            sa.Integer(),
            sa.ForeignKey(
                "plant_variants.id",
                name="fk_order_items_variant_id_plant_variants",
                ondelete="SET NULL",
            ),
            nullable=True,
        ),
        sa.Column("plant_slug", sa.String(160), nullable=False),
        sa.Column("plant_name", sa.String(200), nullable=False),
        sa.Column("scientific_name", sa.String(200), nullable=False),
        sa.Column("variant_label", sa.String(80), nullable=False),
        sa.Column("sku", sa.String(64), nullable=True),
        sa.Column("image_url", sa.Text(), nullable=False),
        sa.Column("unit_price_minor", sa.Integer(), nullable=False),
        sa.Column("original_price_minor", sa.Integer(), nullable=True),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("line_total_minor", sa.Integer(), nullable=False),
        sa.Column("stock_taken", sa.Boolean(), nullable=False),
    )
    op.create_index("ix_order_items_order_id", "order_items", ["order_id"])
    op.create_index("ix_order_items_plant_id", "order_items", ["plant_id"])
    op.create_index("ix_order_items_variant_id", "order_items", ["variant_id"])

    op.create_table(
        "order_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        _order_id("order_events"),
        sa.Column("from_status", sa.String(20), nullable=True),
        sa.Column("to_status", sa.String(20), nullable=False),
        sa.Column("payment_status", sa.String(20), nullable=True),
        sa.Column("actor", sa.String(20), nullable=False),
        sa.Column("note", sa.String(500), nullable=False),
        _when("created_at"),
    )
    op.create_index("ix_order_events_order_id", "order_events", ["order_id"])

    op.create_table(
        "payments",
        sa.Column("id", sa.Integer(), primary_key=True),
        _order_id("payments"),
        sa.Column("provider", sa.String(20), nullable=False),
        sa.Column("amount_minor", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("provider_order_id", sa.String(64), nullable=True),
        sa.Column("provider_payment_id", sa.String(64), nullable=True),
        sa.Column("method", sa.String(32), nullable=False),
        sa.Column("failure_reason", sa.String(500), nullable=False),
        _when("created_at"),
        _when("updated_at"),
    )
    op.create_index("ix_payments_order_id", "payments", ["order_id"])
    op.create_index(
        "ix_payments_provider_order_id", "payments", ["provider_order_id"], unique=True
    )

    op.create_table(
        "payment_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("provider", sa.String(20), nullable=False),
        sa.Column("event_id", sa.String(120), nullable=False),
        sa.Column("type", sa.String(64), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        _when("received_at"),
        _when("processed_at", nullable=True),
        sa.UniqueConstraint("event_id", name="uq_payment_events_event_id"),
    )

    op.create_table(
        "order_number_counters",
        sa.Column("day", sa.String(6), primary_key=True),
        sa.Column("last", sa.Integer(), nullable=False),
    )


def downgrade() -> None:
    # Every order goes with this. Take a backup first (scripts/backup.py).
    op.drop_table("order_number_counters")

    op.drop_table("payment_events")

    op.drop_index("ix_payments_provider_order_id", table_name="payments")
    op.drop_index("ix_payments_order_id", table_name="payments")
    op.drop_table("payments")

    op.drop_index("ix_order_events_order_id", table_name="order_events")
    op.drop_table("order_events")

    op.drop_index("ix_order_items_variant_id", table_name="order_items")
    op.drop_index("ix_order_items_plant_id", table_name="order_items")
    op.drop_index("ix_order_items_order_id", table_name="order_items")
    op.drop_table("order_items")

    op.drop_index("ix_orders_placed_at", table_name="orders")
    op.drop_index("ix_orders_status_placed_at", table_name="orders")
    op.drop_index("ix_orders_user_id_placed_at", table_name="orders")
    op.drop_table("orders")
