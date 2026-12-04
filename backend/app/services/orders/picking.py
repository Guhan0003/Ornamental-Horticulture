"""
The pick list: every plant still to get ready, added up across orders.

An order is still to get ready while it is paid and its plants aren't at the
nursery yet (placed or confirmed: the Paid and Noted stages), whatever day it
came in. A cancelled
order is never in it, refund due or not; an order paid twice still is, since
only its second payment goes back.

Plants are grouped by name and size as ordered (the order's own copy), so a
plant renamed since still adds up with itself only within the same wording.
Two queries, however many orders there are.
"""

from sqlalchemy import distinct, func, select
from sqlalchemy.orm import Session

from app.models.order import Order, OrderItem
from app.services.orders import statuses as s

# The statuses of an order whose plants are still at the shop to be packed.
TO_PACK = (s.PLACED, s.CONFIRMED)


def _to_pack():
    """The WHERE for orders whose plants are still to be packed."""
    return (Order.status.in_(TO_PACK),)


def pick_list(db: Session) -> dict:
    """Each plant and size to pack, most first, with how many orders want it."""
    rows = db.execute(
        select(
            OrderItem.plant_name,
            OrderItem.variant_label,
            func.max(OrderItem.image_url),
            func.sum(OrderItem.quantity),
            func.count(distinct(OrderItem.order_id)),
        )
        .join(Order, Order.id == OrderItem.order_id)
        .where(*_to_pack())
        .group_by(OrderItem.plant_name, OrderItem.variant_label)
    ).all()
    items = sorted(
        (
            {
                "plant_name": name,
                "variant_label": size,
                "image_url": image or "",
                "quantity": int(quantity),
                "orders": orders,
            }
            for name, size, image, quantity, orders in rows
        ),
        key=lambda item: (-item["quantity"], item["plant_name"].lower(), item["variant_label"].lower()),
    )
    total_orders = db.scalar(select(func.count()).select_from(Order).where(*_to_pack()))
    return {
        "items": items,
        "total_plants": sum(item["quantity"] for item in items),
        "total_orders": total_orders,
    }
