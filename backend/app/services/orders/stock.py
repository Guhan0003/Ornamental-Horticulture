"""
Counted stock: taken when an order is placed, given back when it is cancelled.

Most sizes are not counted (stock_quantity is null) and nothing happens to them.
A counted one (a one-of-one rare plant) is taken with a single conditional
UPDATE, "take this many if at least this many are left", so two customers
racing for the last one cannot both have it: the second UPDATE changes no row.
"""

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.models.order import Order, OrderItem
from app.models.plant_variant import PlantVariant


def take(db: Session, variant_id: int, quantity: int) -> bool:
    """Take `quantity` from a counted size. False when there are not that many left."""
    result = db.execute(
        update(PlantVariant)
        .where(
            PlantVariant.id == variant_id,
            PlantVariant.stock_quantity.is_not(None),
            PlantVariant.stock_quantity >= quantity,
        )
        .values(stock_quantity=PlantVariant.stock_quantity - quantity)
        .execution_options(synchronize_session=False)
    )
    return result.rowcount == 1


def give_back(db: Session, order: Order) -> None:
    """
    Return what placing the order took. A size since deleted, or no longer
    counted, has nothing to return to.
    """
    # By size, the order placing takes them in, so a cancel and a placing that
    # share two sizes never wait on each other in a circle.
    items = db.query(OrderItem).filter(
        OrderItem.order_id == order.id, OrderItem.stock_taken.is_(True)
    ).order_by(OrderItem.variant_id)
    for item in items:
        if item.variant_id is not None:
            db.execute(
                update(PlantVariant)
                .where(
                    PlantVariant.id == item.variant_id,
                    PlantVariant.stock_quantity.is_not(None),
                )
                .values(stock_quantity=PlantVariant.stock_quantity + item.quantity)
                .execution_options(synchronize_session=False)
            )
        item.stock_taken = False
