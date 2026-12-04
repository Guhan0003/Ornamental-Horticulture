"""
An order's statuses, who may move it from one to another, and the one function
that does it.

    awaiting_payment -> placed -> confirmed -> packed -> shipped -> delivered
            \\              \\          \\          \\         \\
             `------------- cancelled --------------------------'

- awaiting_payment -> placed happens only when a payment succeeds.
- Forward moves after that are the shop's (the dashboard), and may skip a step:
  marking a confirmed order shipped also stamps it packed.
- The shop may also step back one place at a time (a button pressed by mistake):
  shipped back to packed, delivered back to shipped, confirmed back to placed. The
  step undone loses its time stamp; the history keeps both moves. Never back to
  awaiting_payment: only the payment puts an order there or takes it out.
- The customer may cancel while awaiting payment, placed or confirmed; the shop
  any time before delivery; the system only an unpaid order that waited too long.
  (Whether a *paid* order may be cancelled by the customer is cancelling.py's rule.)

A failed payment is not a status: the order stays awaiting_payment, with its
payment_status "failed", and the customer may try again.

Every change, of status or of payment, writes one order_events row.
"""

from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.order import Order, OrderEvent

AWAITING_PAYMENT = "awaiting_payment"
PLACED = "placed"
CONFIRMED = "confirmed"
PACKED = "packed"
SHIPPED = "shipped"
DELIVERED = "delivered"
CANCELLED = "cancelled"
STATUSES = (AWAITING_PAYMENT, PLACED, CONFIRMED, PACKED, SHIPPED, DELIVERED, CANCELLED)
FORWARD = (PLACED, CONFIRMED, PACKED, SHIPPED, DELIVERED)
FINAL = (DELIVERED, CANCELLED)

# Payment statuses.
DUE = "due"
PENDING = "pending"
PAID = "paid"
FAILED = "failed"
REFUNDED = "refunded"
PAYMENT_STATUSES = (DUE, PENDING, PAID, FAILED, REFUNDED)

# How long an order may wait for its payment before the system cancels it and
# lets its stock go back on sale.
PAYMENT_WINDOW = timedelta(minutes=30)

# Who does something to an order.
CUSTOMER = "customer"
ADMIN = "admin"
SYSTEM = "system"
PAYMENT = "payment"

# The stamp each status sets when an order reaches it.
STAMPS = {
    CONFIRMED: "confirmed_at",
    PACKED: "packed_at",
    SHIPPED: "shipped_at",
    DELIVERED: "delivered_at",
    CANCELLED: "cancelled_at",
}


def _transitions() -> dict[tuple[str, str], frozenset[str]]:
    table: dict[tuple[str, str], frozenset[str]] = {
        (AWAITING_PAYMENT, PLACED): frozenset({PAYMENT}),
        (AWAITING_PAYMENT, CANCELLED): frozenset({CUSTOMER, ADMIN, SYSTEM}),
        (PLACED, CANCELLED): frozenset({CUSTOMER, ADMIN}),
        (CONFIRMED, CANCELLED): frozenset({CUSTOMER, ADMIN}),
        (PACKED, CANCELLED): frozenset({ADMIN}),
        (SHIPPED, CANCELLED): frozenset({ADMIN}),
    }
    for position, start in enumerate(FORWARD):
        for later in FORWARD[position + 1 :]:
            table[(start, later)] = frozenset({ADMIN})
        if position > 0:
            # One step back, never more: each undo is its own deliberate press.
            table[(start, FORWARD[position - 1])] = frozenset({ADMIN})
    return table


# (from, to) -> who may make that move. Anything not here is refused.
TRANSITIONS = _transitions()


class BadTransition(Exception):
    def __init__(self, from_status: str, to_status: str):
        super().__init__(f"An order can't go from {from_status} to {to_status}.")
        self.from_status = from_status
        self.to_status = to_status


def allowed(from_status: str, to_status: str, actor: str) -> bool:
    return actor in TRANSITIONS.get((from_status, to_status), frozenset())


def is_back(from_status: str, to_status: str) -> bool:
    """Whether a move undoes a step (to an earlier place on the way to delivery)."""
    return (
        from_status in FORWARD
        and to_status in FORWARD
        and FORWARD.index(to_status) < FORWARD.index(from_status)
    )


def one_back(status: str) -> str | None:
    """The step before, for the shop's undo, or None: nothing comes before placed."""
    if status in FORWARD and status != PLACED:
        return FORWARD[FORWARD.index(status) - 1]
    return None


def next_forward(status: str) -> str | None:
    """The shop's next step for an order, or None when there is none."""
    if status in FORWARD and status != DELIVERED:
        return FORWARD[FORWARD.index(status) + 1]
    return None


def _now() -> datetime:
    return datetime.now(timezone.utc)


# record()'s default: the event changes the payment only.
UNCHANGED = object()


def record(
    db: Session,
    order: Order,
    *,
    actor: str,
    note: str = "",
    from_status: str | None | object = UNCHANGED,
    now: datetime | None = None,
) -> OrderEvent:
    """
    Write one timeline row for the order as it is now: its status, and its
    payment status. `from_status` defaults to the current status, for a change
    of payment alone; None for the event that creates the order.
    """
    event = OrderEvent(
        order_id=order.id,
        from_status=order.status if from_status is UNCHANGED else from_status,
        to_status=order.status,
        payment_status=order.payment_status,
        actor=actor,
        note=(note or "")[:500],
        created_at=now or _now(),
    )
    db.add(event)
    return event


def move(
    db: Session, order: Order, to_status: str, *, actor: str, note: str = "", now: datetime | None = None
) -> OrderEvent:
    """
    Move the order to `to_status` if `actor` may, stamp the time, and record it.
    Raises BadTransition otherwise. The caller holds the order locked and commits.
    """
    from_status = order.status
    if not allowed(from_status, to_status, actor):
        raise BadTransition(from_status, to_status)

    now = now or _now()
    back = is_back(from_status, to_status)
    order.status = to_status
    if back:
        # Undone: the steps after where it now stands didn't happen (yet).
        for undone in FORWARD[FORWARD.index(to_status) + 1 : FORWARD.index(from_status) + 1]:
            field = STAMPS.get(undone)
            if field:
                setattr(order, field, None)
        order.updated_at = now
        return record(db, order, actor=actor, note=note, from_status=from_status, now=now)
    stamp = STAMPS.get(to_status)
    if stamp:
        setattr(order, stamp, now)
    if to_status in FORWARD:
        # A step skipped still happened: a shipped order was confirmed and packed.
        start = FORWARD.index(from_status) + 1 if from_status in FORWARD else 0
        for passed in FORWARD[start : FORWARD.index(to_status)]:
            field = STAMPS.get(passed)
            if field and getattr(order, field) is None:
                setattr(order, field, now)
    order.updated_at = now
    return record(db, order, actor=actor, note=note, from_status=from_status, now=now)


def lock(db: Session, order_id: int) -> Order | None:
    """
    The order, read afresh and locked until the transaction ends (FOR UPDATE on
    Postgres; SQLite has one writer at a time anyway), so two changes to it at the
    same moment take turns and the second sees what the first did.
    """
    return db.scalar(
        select(Order)
        .where(Order.id == order_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
