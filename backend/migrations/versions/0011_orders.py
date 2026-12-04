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
- `payment_events`: each provider message believed (webhook, return, check),
  a webhook kept once by its event id.
- `payment_records`: one per payment received, written once with everything
  about it copied in, and guarded by triggers so its money, ids and times can
  never be changed and it can never be deleted.
- `after_payment_tasks`: what to do because a payment arrived, written with it,
  run until it succeeds.
- `order_number_counters`: the last number given out on each IST day.

CHECK constraints keep the money right in the database itself: a total is
subtotal + delivery, a line is price × quantity, no amount is zero or less, and
each status column holds only its known values.

Purely additive: nothing existing reads these tables. Every constraint and index
is named, so the downgrade can find them on Postgres and SQLite alike. No server
defaults, as in 0008: rows are written through the models.

The trigger SQL is written out here rather than imported from the model, so a
later change to the model can never change what this migration does.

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

ORDER_STATUSES = (
    "awaiting_payment",
    "placed",
    "confirmed",
    "packed",
    "shipped",
    "delivered",
    "cancelled",
)
ORDER_PAYMENT_STATUSES = ("due", "pending", "paid", "failed", "refunded")
ORDER_PROVIDERS = ("none", "simulated", "payu", "razorpay")
PAYMENT_PROVIDERS = ("simulated", "payu", "razorpay", "manual")
PAYMENT_STATUSES = ("created", "succeeded", "failed")
CONFIRMED_VIA = ("return", "webhook", "check", "browser", "test", "shop")
TASK_STATUSES = ("pending", "done", "failed")

FROZEN_RECORD_COLUMNS = (
    "payment_id",
    "order_id",
    "order_number",
    "customer_user_id",
    "amount_minor",
    "currency",
    "provider_debited_minor",
    "subtotal_minor",
    "delivery_fee_minor",
    "order_total_minor",
    "item_count",
    "items",
    "provider",
    "provider_txn_id",
    "provider_payment_id",
    "bank_ref",
    "method",
    "bank_code",
    "card_network",
    "issuing_bank",
    "gateway",
    "provider_time",
    "customer_name",
    "recipient_name",
    "city",
    "state",
    "pincode",
    "country",
    "paid_at",
    "confirmed_via",
    "order_status_before",
    "refund_due",
    "provider_payload",
    "created_at",
)
REFUSED = "payment records are never changed or deleted"


def _one_of(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


def _check(condition: str, name: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=name)


def _guards(dialect: str) -> list[str]:
    frozen = ", ".join(FROZEN_RECORD_COLUMNS)
    if dialect == "sqlite":
        return [
            f"CREATE TRIGGER trg_payment_records_no_update BEFORE UPDATE OF {frozen} "
            f"ON payment_records BEGIN SELECT RAISE(ABORT, '{REFUSED}'); END",
            "CREATE TRIGGER trg_payment_records_no_delete BEFORE DELETE ON payment_records "
            f"BEGIN SELECT RAISE(ABORT, '{REFUSED}'); END",
        ]
    if dialect == "postgresql":
        changed = " OR ".join(
            f"NEW.{column}::text IS DISTINCT FROM OLD.{column}::text"
            for column in FROZEN_RECORD_COLUMNS
        )
        return [
            # DELETE is checked on its own: a delete has no NEW row to compare.
            "CREATE OR REPLACE FUNCTION payment_records_guard() RETURNS trigger AS $$ "
            "BEGIN "
            "IF TG_OP = 'DELETE' THEN "
            f"RAISE EXCEPTION '{REFUSED}'; "
            "END IF; "
            f"IF {changed} THEN "
            f"RAISE EXCEPTION '{REFUSED}'; "
            "END IF; "
            "RETURN NEW; "
            "END; $$ LANGUAGE plpgsql",
            "CREATE TRIGGER trg_payment_records_guard BEFORE UPDATE OR DELETE "
            "ON payment_records FOR EACH ROW EXECUTE FUNCTION payment_records_guard()",
        ]
    return []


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
        _check("total_minor = subtotal_minor + delivery_fee_minor", "ck_orders_total_adds_up"),
        _check("subtotal_minor > 0", "ck_orders_subtotal_positive"),
        _check("delivery_fee_minor >= 0", "ck_orders_delivery_not_negative"),
        _check("item_count > 0", "ck_orders_item_count_positive"),
        _check(_one_of("status", ORDER_STATUSES), "ck_orders_status"),
        _check(_one_of("payment_status", ORDER_PAYMENT_STATUSES), "ck_orders_payment_status"),
        _check(_one_of("payment_provider", ORDER_PROVIDERS), "ck_orders_payment_provider"),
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
        _check("line_total_minor = unit_price_minor * quantity", "ck_order_items_line_adds_up"),
        _check("unit_price_minor > 0", "ck_order_items_price_positive"),
        _check("quantity > 0", "ck_order_items_quantity_positive"),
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
        _check("amount_minor > 0", "ck_payments_amount_positive"),
        _check(_one_of("status", PAYMENT_STATUSES), "ck_payments_status"),
        _check(_one_of("provider", PAYMENT_PROVIDERS), "ck_payments_provider"),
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
        "payment_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "payment_id",
            sa.Integer(),
            sa.ForeignKey(
                "payments.id", name="fk_payment_records_payment_id_payments", ondelete="RESTRICT"
            ),
            nullable=False,
        ),
        sa.Column(
            "order_id",
            sa.Integer(),
            sa.ForeignKey(
                "orders.id", name="fk_payment_records_order_id_orders", ondelete="RESTRICT"
            ),
            nullable=False,
        ),
        sa.Column("order_number", sa.String(20), nullable=False),
        sa.Column("customer_user_id", sa.Integer(), nullable=True),
        sa.Column("amount_minor", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("provider_debited_minor", sa.Integer(), nullable=True),
        sa.Column("subtotal_minor", sa.Integer(), nullable=False),
        sa.Column("delivery_fee_minor", sa.Integer(), nullable=False),
        sa.Column("order_total_minor", sa.Integer(), nullable=False),
        sa.Column("item_count", sa.Integer(), nullable=False),
        sa.Column("items", sa.JSON(), nullable=False),
        sa.Column("provider", sa.String(20), nullable=False),
        sa.Column("provider_txn_id", sa.String(64), nullable=False),
        sa.Column("provider_payment_id", sa.String(64), nullable=False),
        sa.Column("bank_ref", sa.String(64), nullable=False),
        sa.Column("method", sa.String(32), nullable=False),
        sa.Column("bank_code", sa.String(32), nullable=False),
        sa.Column("card_network", sa.String(32), nullable=False),
        sa.Column("issuing_bank", sa.String(64), nullable=False),
        sa.Column("gateway", sa.String(32), nullable=False),
        sa.Column("provider_time", sa.String(32), nullable=False),
        sa.Column("customer_name", sa.String(120), nullable=False),
        sa.Column("customer_phone", sa.String(16), nullable=False),
        sa.Column("customer_email", sa.String(254), nullable=True),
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
        sa.Column("customer_note", sa.String(500), nullable=False),
        _when("paid_at"),
        sa.Column("confirmed_via", sa.String(20), nullable=False),
        sa.Column("order_status_before", sa.String(20), nullable=False),
        sa.Column("refund_due", sa.Boolean(), nullable=False),
        sa.Column("provider_payload", sa.JSON(), nullable=False),
        _when("created_at"),
        sa.UniqueConstraint("payment_id", name="uq_payment_records_payment_id"),
        _check("amount_minor > 0", "ck_payment_records_amount_positive"),
        _check(
            "order_total_minor = subtotal_minor + delivery_fee_minor",
            "ck_payment_records_total_adds_up",
        ),
        _check(_one_of("confirmed_via", CONFIRMED_VIA), "ck_payment_records_confirmed_via"),
    )
    op.create_index("ix_payment_records_order_id", "payment_records", ["order_id"])
    op.create_index("ix_payment_records_paid_at", "payment_records", ["paid_at"])
    for statement in _guards(op.get_bind().dialect.name):
        op.execute(statement)

    op.create_table(
        "after_payment_tasks",
        sa.Column("id", sa.Integer(), primary_key=True),
        _order_id("after_payment_tasks"),
        sa.Column(
            "payment_id",
            sa.Integer(),
            sa.ForeignKey(
                "payments.id", name="fk_after_payment_tasks_payment_id_payments", ondelete="CASCADE"
            ),
            nullable=False,
        ),
        sa.Column("trigger", sa.String(40), nullable=False),
        sa.Column("action", sa.String(60), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        _when("run_after"),
        sa.Column("last_error", sa.String(500), nullable=False),
        _when("created_at"),
        _when("done_at", nullable=True),
        sa.UniqueConstraint(
            "payment_id", "action", name="uq_after_payment_tasks_payment_action"
        ),
        _check(_one_of("status", TASK_STATUSES), "ck_after_payment_tasks_status"),
    )
    op.create_index("ix_after_payment_tasks_order_id", "after_payment_tasks", ["order_id"])
    op.create_index(
        "ix_after_payment_tasks_status_run_after", "after_payment_tasks", ["status", "run_after"]
    )

    op.create_table(
        "order_number_counters",
        sa.Column("day", sa.String(6), primary_key=True),
        sa.Column("last", sa.Integer(), nullable=False),
    )


def downgrade() -> None:
    # Every order goes with this. Take a backup first (scripts/backup.py).
    op.drop_table("order_number_counters")

    op.drop_index("ix_after_payment_tasks_status_run_after", table_name="after_payment_tasks")
    op.drop_index("ix_after_payment_tasks_order_id", table_name="after_payment_tasks")
    op.drop_table("after_payment_tasks")

    # Dropping the table drops its triggers; Postgres's function goes on its own.
    op.drop_index("ix_payment_records_paid_at", table_name="payment_records")
    op.drop_index("ix_payment_records_order_id", table_name="payment_records")
    op.drop_table("payment_records")
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP FUNCTION IF EXISTS payment_records_guard()")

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
