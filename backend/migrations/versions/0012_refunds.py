"""Refunds: the record that money was given back

One table, `refunds`, shaped exactly like the Refund model in
app/models/order.py.

Until now a refund that was due stayed due for ever. `payment_records.refund_due`
says a refund is owed, and it is frozen by triggers (rightly: a record states
what was true when the money arrived). There was nowhere to write down that the
shop had since paid it back, and no way to reach the `refunded` payment status
the orders contract already allowed. The dashboard therefore showed "Refund due"
on an order that had been refunded weeks earlier.

A refund is a later, separate fact, so it gets its own row rather than a change
to the record:

- `order_id` CASCADE: the refund is part of the order's history.
- `payment_id` SET NULL: the refund happened whatever becomes of the attempt.
- `(order_id, reference)` unique: the same refund keyed in twice is refused
  rather than counted twice, which matters because the amounts are added up to
  decide whether an order is fully refunded.
- CHECK on the amount and the method, as the other money tables have.

Purely additive: nothing existing reads this table, so the migration is safe to
run before the code that uses it. Every constraint and index is named so the
downgrade finds them on Postgres and SQLite alike.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-10
"""
from alembic import op
import sqlalchemy as sa

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "refunds",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("order_id", sa.Integer(), nullable=False),
        sa.Column("payment_id", sa.Integer(), nullable=True),
        sa.Column("amount_minor", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("method", sa.String(length=20), nullable=False),
        sa.Column("reference", sa.String(length=120), nullable=False),
        sa.Column("note", sa.String(length=500), nullable=False),
        sa.Column("actor", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["order_id"], ["orders.id"], name="fk_refunds_order_id", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["payment_id"], ["payments.id"], name="fk_refunds_payment_id", ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_refunds"),
        sa.CheckConstraint("amount_minor > 0", name="ck_refunds_amount_positive"),
        sa.CheckConstraint("method IN ('manual')", name="ck_refunds_method"),
    )
    op.create_index("ix_refunds_order_id", "refunds", ["order_id"])
    op.create_index(
        "ix_refunds_order_reference", "refunds", ["order_id", "reference"], unique=True
    )


def downgrade() -> None:
    op.drop_index("ix_refunds_order_reference", table_name="refunds")
    op.drop_index("ix_refunds_order_id", table_name="refunds")
    op.drop_table("refunds")
