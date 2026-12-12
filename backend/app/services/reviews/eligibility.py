"""
Which plants a customer may review: the ones they ordered here that have been
delivered to them, and that the shop still sells.

Worked out from the orders each time and never stored, so an order the shop
moves back from Delivered (a button pressed by mistake) takes it away again.
"""

from typing import NamedTuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.customer import User
from app.models.order import Order, OrderItem
from app.services.orders import statuses as s


class Delivered(NamedTuple):
    """A plant a customer has, and the order it came in."""

    order: Order
    item: OrderItem


def delivered_plants(db: Session, user: User, slug: str | None = None) -> list[Delivered]:
    """
    Newest delivery first, each plant once: two sizes of a plant, or the same
    plant ordered twice, are one plant to review.
    """
    query = (
        select(Order, OrderItem)
        .join(OrderItem, OrderItem.order_id == Order.id)
        .where(
            Order.user_id == user.id,
            Order.status == s.DELIVERED,
            # Null once the plant has been taken off the site.
            OrderItem.plant_id.is_not(None),
        )
        .order_by(Order.delivered_at.desc(), Order.id.desc(), OrderItem.id)
    )
    if slug is not None:
        query = query.where(OrderItem.plant_slug == slug)
    found: dict[str, Delivered] = {}
    for order, item in db.execute(query):
        found.setdefault(item.plant_slug, Delivered(order, item))
    return list(found.values())


def find(db: Session, user: User, slug: str) -> Delivered | None:
    """This plant, if it has been delivered to them."""
    plants = delivered_plants(db, user, slug)
    return plants[0] if plants else None
