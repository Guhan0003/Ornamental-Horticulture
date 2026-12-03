"""
The one rule every order's money must keep, checked in code as well as by the
database's CHECK constraints (models/order.py):

    each line   = unit price × quantity, at a price above zero
    subtotal    = the sum of the lines
    total       = subtotal + delivery, above zero
    item count  = the sum of the quantities

The database can check one row at a time; the sum of the lines across rows is
checked here: when an order is placed, before a payment for it is opened, and
when a payment for it is recorded.
"""

from sqlalchemy.orm import Session

from app.models.order import Order
from app.services.orders.views import items_of

TOTAL_MISMATCH = "order_total_mismatch"


def totals_problem(db: Session, order: Order) -> str | None:
    """What is wrong with this order's money, or None when it all adds up."""
    items = items_of(db, order)
    if not items:
        return "the order has no lines"
    for item in items:
        if item.unit_price_minor is None or item.unit_price_minor <= 0:
            return f"line {item.id} has no price"
        if item.quantity <= 0:
            return f"line {item.id} has no quantity"
        if item.line_total_minor != item.unit_price_minor * item.quantity:
            return f"line {item.id} is not price × quantity"
    if sum(item.line_total_minor for item in items) != order.subtotal_minor:
        return "the lines do not add up to the subtotal"
    if sum(item.quantity for item in items) != order.item_count:
        return "the quantities do not add up to the item count"
    if order.delivery_fee_minor < 0:
        return "the delivery fee is negative"
    if order.subtotal_minor + order.delivery_fee_minor != order.total_minor:
        return "the subtotal and delivery do not add up to the total"
    if order.total_minor <= 0:
        return "the total is not above zero"
    return None
