"""
A customer's orders and their own data: what the data export holds, and what an
account deletion keeps.

Orders are kept when an account is deleted: they are the shop's books. What
named the person goes, except what the shop's tax records need: the name, the
city, state and pincode, and the totals. The order stops pointing at the account.

An order still on its way (placed, confirmed, packed or shipped) stops the
deletion: blanking its address would leave the shop unable to deliver plants the
customer is owed. They cancel it, or wait for it to arrive, then delete. An
order still waiting for its payment is simply cancelled, its stock given back.

Only models and the order rules are imported here, so services/accounts can use
this module without a circle.
"""

from datetime import datetime

from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.customer import User
from app.models.order import Order, PaymentRecord
from app.services.orders import cancelling, views
from app.services.orders import statuses as s

ORDERS_IN_PROGRESS = "orders_in_progress"
ON_THE_WAY = (s.PLACED, s.CONFIRMED, s.PACKED, s.SHIPPED)
ACCOUNT_DELETED_NOTE = "The account was deleted before the order was paid for."


def _orders(db: Session, user: User) -> list[Order]:
    return list(
        db.scalars(
            select(Order)
            .where(Order.user_id == user.id)
            .order_by(Order.placed_at, Order.id)
        )
    )


def export_for(db: Session, user: User) -> list[dict]:
    """Every order, oldest first, for the customer's data download."""
    rows = []
    for order in _orders(db, user):
        rows.append(
            {
                "number": order.number,
                "placed_at": order.placed_at,
                "status": order.status,
                "payment_status": order.payment_status,
                "items": [
                    {
                        "plant_name": item.plant_name,
                        "variant_label": item.variant_label,
                        "quantity": item.quantity,
                        "unit_price_minor": item.unit_price_minor,
                        "line_total_minor": item.line_total_minor,
                    }
                    for item in views.items_of(db, order)
                ],
                "item_count": order.item_count,
                "subtotal_minor": order.subtotal_minor,
                "delivery_fee_minor": order.delivery_fee_minor,
                "total_minor": order.total_minor,
                "currency": order.currency,
                "contact": {
                    "name": order.contact_name,
                    "phone": order.contact_phone,
                    "email": order.contact_email,
                },
                "address": {field: getattr(order, field) for field in views.ADDRESS_FIELDS},
                "note": order.customer_note,
                "cancelled_at": order.cancelled_at,
                "cancel_reason": order.cancel_reason,
            }
        )
    return rows


def ensure_can_delete(db: Session, user: User) -> None:
    """409 orders_in_progress while an order is on its way to them."""
    open_numbers = [order.number for order in _orders(db, user) if order.status in ON_THE_WAY]
    if open_numbers:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": ORDERS_IN_PROGRESS,
                "message": "You have an order on its way ("
                + ", ".join(open_numbers)
                + "). Cancel it, or wait until it arrives, then delete your account.",
                "orders": open_numbers,
            },
        )


def forget_customer(db: Session, user: User, now: datetime) -> None:
    """
    Keep each order for the books without the person: cancel any still unpaid,
    blank the contact and the door, keep the name, city, state, pincode and
    totals, and let go of the account. The caller commits.
    """
    for order in _orders(db, user):
        if order.status == s.AWAITING_PAYMENT:
            locked = s.lock(db, order.id)
            cancelling.cancel(db, locked, actor=s.SYSTEM, reason=ACCOUNT_DELETED_NOTE, now=now)
            order = locked
        order.contact_phone = ""
        order.contact_email = None
        order.recipient_phone = ""
        order.line1 = ""
        order.line2 = ""
        order.landmark = ""
        order.district = ""
        # A map pin is as precise as a door number.
        order.latitude = None
        order.longitude = None
        order.customer_note = ""
        order.user_id = None
        order.updated_at = now
        # Its payment records lose the same details. Their money, ids, name,
        # city, state and pincode stay: the database refuses any change to those.
        db.execute(
            update(PaymentRecord)
            .where(PaymentRecord.order_id == order.id)
            .values(
                customer_phone="",
                customer_email=None,
                recipient_phone="",
                line1="",
                line2="",
                landmark="",
                district="",
                customer_note="",
            )
            .execution_options(synchronize_session=False)
        )
