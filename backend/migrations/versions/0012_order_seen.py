"""When the shop first saw each order

- `orders.seen_at`: when the shop first opened the order on the Orders screen,
  or first moved, cancelled or marked it paid. Null is "unseen", which is what
  the dashboard bar counts. Set once and never cleared.
- `ix_orders_seen_at_status`: that count (seen_at IS NULL, in a few statuses).

No backfill: orders placed before this are unseen until the shop opens them,
which is the honest answer, and there are few of them.

Purely additive and nullable, so it can run before the code that uses it.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-03
"""
from alembic import op
import sqlalchemy as sa

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("orders", sa.Column("seen_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_orders_seen_at_status", "orders", ["seen_at", "status"])


def downgrade() -> None:
    # Not batch mode: rebuilding `orders` on SQLite would mean copying a table
    # that payment records point at. SQLite (3.35+) drops a column in place once
    # nothing indexes it, as Postgres does.
    op.drop_index("ix_orders_seen_at_status", table_name="orders")
    op.drop_column("orders", "seen_at")
