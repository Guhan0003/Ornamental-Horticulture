"""
What the API returns for an order: the customer's view, the dashboard's view,
and the short rows their lists are made of.

Field names are the column names, so the contract and the tables read the same.
Nothing internal goes out to a customer: no row ids, no account id, no
idempotency key, and no note the shop wrote for itself. Nor to the shop: no row
ids, and never a provider's stored message (`provider_payload`).

The Orders screen shows the shop five stages: Paid (the payment does that),
then the shop's own four: Noted, At nursery, Out from nursery, Delivered
(`stage`), and one button for the next (`shop_next`). Which status is which
stage is decided here, in STAGES, so changing a step later is a change on the
server only.
"""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.order import Order, OrderEvent, OrderItem, Payment, PaymentRecord
from app.services.orders import statuses as s

ADDRESS_FIELDS = (
    "recipient_name",
    "recipient_phone",
    "line1",
    "line2",
    "landmark",
    "city",
    "district",
    "state",
    "pincode",
    "country",
    "latitude",
    "longitude",
)
ORDER_FIELDS = (
    "public_id",
    "number",
    "status",
    "payment_status",
    "payment_provider",
    "channel",
    "currency",
    "item_count",
    "subtotal_minor",
    "delivery_fee_minor",
    "total_minor",
    "contact_name",
    "contact_phone",
    "contact_email",
    *ADDRESS_FIELDS,
    "customer_note",
    "placed_at",
    "paid_at",
    "confirmed_at",
    "packed_at",
    "shipped_at",
    "delivered_at",
    "cancelled_at",
    "cancel_reason",
    "cancelled_by",
)
ITEM_FIELDS = (
    "plant_slug",
    "plant_name",
    "scientific_name",
    "variant_label",
    "sku",
    "image_url",
    "unit_price_minor",
    "original_price_minor",
    "quantity",
    "line_total_minor",
)
CUSTOMER_CANCELLABLE = (s.AWAITING_PAYMENT, s.PLACED, s.CONFIRMED)

# The Orders screen's stages: each status, as the shop sees it.
STAGE_AWAITING = "awaiting"
STAGE_PAID = "paid"  # money in (or to collect), the shop hasn't noted it yet
STAGE_NOTED = "noted"  # the shop has seen it
STAGE_NURSERY = "nursery"  # "At nursery": the order's plants are at the nursery
STAGE_OUT = "out"  # "Out from nursery": on its way to the customer's door
STAGE_DELIVERED = "delivered"
STAGE_CANCELLED = "cancelled"
STAGES = {
    s.AWAITING_PAYMENT: STAGE_AWAITING,
    s.PLACED: STAGE_PAID,
    s.CONFIRMED: STAGE_NOTED,
    s.PACKED: STAGE_NURSERY,
    s.SHIPPED: STAGE_OUT,
    s.DELIVERED: STAGE_DELIVERED,
    s.CANCELLED: STAGE_CANCELLED,
}
# The status each stage's one button sends: one step at a time, never a jump.
# The status route checks it again.
SHOP_NEXT = {
    STAGE_PAID: s.CONFIRMED,  # Noted
    STAGE_NOTED: s.PACKED,  # At nursery
    STAGE_NURSERY: s.SHIPPED,  # Out from nursery
    STAGE_OUT: s.DELIVERED,  # Delivered
}


def items_of(db: Session, order: Order) -> list[OrderItem]:
    return list(
        db.scalars(select(OrderItem).where(OrderItem.order_id == order.id).order_by(OrderItem.id))
    )


def events_of(db: Session, order: Order) -> list[OrderEvent]:
    return list(
        db.scalars(
            select(OrderEvent)
            .where(OrderEvent.order_id == order.id)
            .order_by(OrderEvent.created_at, OrderEvent.id)
        )
    )


def customer_can_cancel(order: Order) -> bool:
    """Before it is packed, and never once paid: a paid order is the shop's to cancel and refund."""
    return order.status in CUSTOMER_CANCELLABLE and order.payment_status != s.PAID


def can_pay(order: Order) -> bool:
    """Awaiting payment, through the provider the shop takes payments with today."""
    return (
        order.status == s.AWAITING_PAYMENT
        and order.payment_provider == settings.PAYMENT_PROVIDER
        and order.payment_provider != "none"
        and order.payment_status in (s.PENDING, s.FAILED)
    )


def pay_by(order: Order) -> datetime | None:
    """When an unpaid order will be cancelled, while it is awaiting payment."""
    if order.status != s.AWAITING_PAYMENT:
        return None
    return order.placed_at + s.PAYMENT_WINDOW


def stage(order: Order) -> str:
    """Which of the shop's stages the order is in."""
    return STAGES[order.status]


def shop_next(order: Order) -> str | None:
    """
    The status the Orders screen's one button moves the order to, or None: an
    order still awaiting payment, cancelled or delivered has no button.

    A refund due doesn't stop it. A cancelled order has no button anyway; an
    order paid twice is still a real order to send, and only its second
    payment goes back.
    """
    return SHOP_NEXT.get(stage(order))


def refunds_due(db: Session, orders: list[Order]) -> set[int]:
    """
    The ids of the orders a refund is due on: cancelled after being paid, or
    with a payment that arrived when it shouldn't have (after cancelling, or a
    second one). One query for the whole list. Worked out, never stored.
    """
    due = {
        order.id
        for order in orders
        if order.status == s.CANCELLED and order.payment_status == s.PAID
    }
    ids = [order.id for order in orders]
    if ids:
        due.update(
            db.scalars(
                select(PaymentRecord.order_id)
                .where(PaymentRecord.order_id.in_(ids), PaymentRecord.refund_due.is_(True))
                .distinct()
            )
        )
    return due


def _board(order: Order, refund_due: bool) -> dict:
    """What the Orders screen needs beside the order's own fields."""
    return {
        "stage": stage(order),
        "shop_next": shop_next(order),
        "refund_due": refund_due,
        "paid_at": order.paid_at,
    }


def item_view(item: OrderItem) -> dict:
    return {field: getattr(item, field) for field in ITEM_FIELDS}


def _base(order: Order) -> dict:
    data = {field: getattr(order, field) for field in ORDER_FIELDS}
    data["pay_by"] = pay_by(order)
    return data


def for_customer(db: Session, order: Order) -> dict:
    """
    The order page. The timeline shows every change; notes the shop wrote for
    itself stay out (a cancelled order's reason is in cancel_reason).
    """
    return {
        **_base(order),
        "items": [item_view(item) for item in items_of(db, order)],
        "events": [
            {
                "status": event.to_status,
                "payment_status": event.payment_status,
                "note": "" if event.actor == s.ADMIN else event.note,
                "at": event.created_at,
            }
            for event in events_of(db, order)
        ],
        "can_cancel": customer_can_cancel(order),
        "can_pay": can_pay(order),
    }


def payments_of(db: Session, order: Order) -> list[dict]:
    """
    Each attempt to pay, oldest first, with what its payment record says when
    money arrived: the bank's reference, how it was confirmed, when. Never the
    provider's stored message.
    """
    rows = db.execute(
        select(Payment, PaymentRecord)
        .outerjoin(PaymentRecord, PaymentRecord.payment_id == Payment.id)
        .where(Payment.order_id == order.id)
        .order_by(Payment.created_at, Payment.id)
    ).all()
    return [
        {
            "provider": payment.provider,
            "amount_minor": payment.amount_minor,
            "currency": payment.currency,
            "status": payment.status,
            "provider_order_id": payment.provider_order_id,
            "provider_payment_id": payment.provider_payment_id,
            "method": payment.method,
            "failure_reason": payment.failure_reason,
            "created_at": payment.created_at,
            "updated_at": payment.updated_at,
            "bank_ref": record.bank_ref if record else None,
            "confirmed_via": record.confirmed_via if record else None,
            "paid_at": record.paid_at if record else None,
            "refund_due": bool(record and record.refund_due),
        }
        for payment, record in rows
    ]


def for_admin(db: Session, order: Order) -> dict:
    refund_due = order.id in refunds_due(db, [order])
    return {
        **_base(order),
        **_board(order, refund_due),
        "account_deleted": order.user_id is None,
        "items": [item_view(item) for item in items_of(db, order)],
        "events": [
            {
                "from_status": event.from_status,
                "to_status": event.to_status,
                "payment_status": event.payment_status,
                "actor": event.actor,
                "note": event.note,
                "at": event.created_at,
            }
            for event in events_of(db, order)
        ],
        "payments": payments_of(db, order),
        "next_status": next_status(order),
        "can_cancel": order.status not in s.FINAL,
        "can_mark_paid": order.payment_status == s.DUE and order.status != s.CANCELLED,
    }


def next_status(order: Order) -> str | None:
    """The dashboard's one prominent button."""
    if order.status == s.AWAITING_PAYMENT:
        return None
    return s.next_forward(order.status)


def first_items(db: Session, order_ids: list[int]) -> dict[int, tuple[OrderItem, int]]:
    """Each order's first line, and how many lines it has, for a list row."""
    found: dict[int, tuple[OrderItem, int]] = {}
    if not order_ids:
        return found
    rows = db.scalars(
        select(OrderItem).where(OrderItem.order_id.in_(order_ids)).order_by(OrderItem.id)
    )
    for item in rows:
        first, lines = found.get(item.order_id, (item, 0))
        found[item.order_id] = (first, lines + 1)
    return found


def customer_summary(order: Order, first: tuple[OrderItem, int] | None) -> dict:
    item, lines = first if first else (None, 0)
    return {
        "public_id": order.public_id,
        "number": order.number,
        "status": order.status,
        "payment_status": order.payment_status,
        "placed_at": order.placed_at,
        "item_count": order.item_count,
        "total_minor": order.total_minor,
        "currency": order.currency,
        "first_item_name": item.plant_name if item else "",
        "first_item_image_url": item.image_url if item else "",
        "more_count": max(0, lines - 1),
        "can_pay": can_pay(order),
    }


def lines_of(db: Session, order_ids: list[int]) -> dict[int, list[OrderItem]]:
    """Every line of each order, in order, for a page of the shop's list. One query."""
    found: dict[int, list[OrderItem]] = {}
    if not order_ids:
        return found
    rows = db.scalars(
        select(OrderItem).where(OrderItem.order_id.in_(order_ids)).order_by(OrderItem.id)
    )
    for item in rows:
        found.setdefault(item.order_id, []).append(item)
    return found


def admin_rows(db: Session, orders: list[Order]) -> list[dict]:
    """A page of the shop's list. Two queries however long the page is."""
    lines = lines_of(db, [order.id for order in orders])
    due = refunds_due(db, orders)
    rows = []
    for order in orders:
        items = lines.get(order.id, [])
        first = (items[0], len(items)) if items else None
        rows.append(admin_summary(order, first, items, order.id in due))
    return rows


def admin_summary(
    order: Order,
    first: tuple[OrderItem, int] | None,
    lines: list[OrderItem] | None = None,
    refund_due: bool = False,
) -> dict:
    return {
        **customer_summary(order, first),
        **_board(order, refund_due),
        "contact_name": order.contact_name,
        "contact_phone": order.contact_phone,
        "city": order.city,
        "state": order.state,
        "pincode": order.pincode,
        "payment_provider": order.payment_provider,
        # Every line, for the card: the photo, the name, the size, how many.
        "lines": [
            {
                "plant_name": item.plant_name,
                "variant_label": item.variant_label,
                "image_url": item.image_url,
                "quantity": item.quantity,
            }
            for item in lines or []
        ],
    }
