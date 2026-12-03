"""
Whether the shop has seen an order yet: the count on the dashboard bar.

An order is unseen while `seen_at` is empty and it is one the shop has to act on
(placed, confirmed, packed, shipped). Awaiting payment isn't an order yet;
delivered and cancelled need nothing more, so neither counts.

`seen_at` is set once, the first time the shop opens the order on the Orders
screen (POST /orders/{public_id}/seen) or does anything to it (moves it,
cancels it, marks it paid), and never cleared. Opening the list doesn't count:
a glance at a row isn't reading the order.
"""

from datetime import datetime, timezone

from sqlalchemy import and_
from sqlalchemy.orm import Session

from app.models.order import Order
from app.services.orders import statuses as s

# The statuses an order can be unseen in.
UNSEEN_STATUSES = (s.PLACED, s.CONFIRMED, s.PACKED, s.SHIPPED)


def unseen_clause():
    """The WHERE for unseen orders."""
    return and_(Order.seen_at.is_(None), Order.status.in_(UNSEEN_STATUSES))


def note(order: Order, now: datetime | None = None) -> None:
    """Stamp the order seen, if it isn't already. The caller commits."""
    if order.seen_at is None:
        order.seen_at = now or datetime.now(timezone.utc)


def mark(db: Session, order: Order) -> Order:
    """The shop opened the order. Idempotent: the first time is the one kept."""
    if order.seen_at is not None:
        return order
    order = s.lock(db, order.id)
    note(order)
    db.commit()
    return order
