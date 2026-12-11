"""
Giving money back, written down.

Nothing here moves money. The shop refunds in PayU's own dashboard, or by UPI,
and then records it here with the provider's reference. That is what makes a
refund that is due stop being due, and what lets an order reach the `refunded`
payment status the orders contract has always allowed but nothing could set.

Three rules:

- **Only money that arrived can go back.** A refund is refused on an order that
  was never paid, and refused past what it was paid.
- **The same refund is never counted twice.** `(order_id, reference)` is unique,
  so keying PayU's refund id in again is refused, not added. That matters because
  the amounts are added up to decide whether an order is fully refunded.
- **The record is not touched.** `payment_records.refund_due` stays exactly as it
  was written, triggers and all. Whether a refund is *outstanding* is worked out
  from these rows instead (views.refunds_due).

A full refund sets the order's payment status to `refunded`. A partial one leaves
it `paid`, because the order has still been paid for; the timeline and the
refunded total say what came back. Either way one order_events row is written, so
the refund shows up in the order's history beside everything else.
"""

import logging
from datetime import datetime, timezone
from typing import NoReturn

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.order import Order, Payment, Refund
from app.services.orders import statuses as s
from app.services.rupees import rupees

logger = logging.getLogger("stomatalworld.refunds")

NOT_PAID = "not_paid"
TOO_MUCH = "refund_too_much"
DUPLICATE = "refund_already_recorded"

SUCCEEDED = "succeeded"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _refuse(code: str, message: str, http: int = status.HTTP_409_CONFLICT) -> NoReturn:
    raise HTTPException(status_code=http, detail={"code": code, "message": message})


def paid_minor(db: Session, order: Order) -> int:
    """
    How much actually arrived for this order: every succeeded attempt added up.

    Attempts, not the order's total, because a second payment that should not
    have happened is money the shop holds and may have to give back in full.
    """
    total = db.scalar(
        select(func.coalesce(func.sum(Payment.amount_minor), 0)).where(
            Payment.order_id == order.id, Payment.status == SUCCEEDED
        )
    )
    return int(total or 0)


def refunded_minor(db: Session, order: Order) -> int:
    """How much has been given back, from the refund rows. 0 if the table isn't there yet."""
    return refunded_totals(db, [order.id]).get(order.id, 0)


def refunded_totals(db: Session, order_ids: list[int]) -> dict[int, int]:
    """
    order_id -> how much has been given back. One query for a whole list.

    Empty, not an error, if the table is not there yet. Reading an order goes
    through here, and the deploy restarts the API whether or not the migration
    ran, so a missing `refunds` would otherwise turn every order on the
    dashboard into a 500 — the same reason taps.totals is written this way.
    Recording a refund does not swallow it: see `record`.
    """
    if not order_ids:
        return {}
    try:
        rows = db.execute(
            select(Refund.order_id, func.coalesce(func.sum(Refund.amount_minor), 0))
            .where(Refund.order_id.in_(order_ids))
            .group_by(Refund.order_id)
        ).all()
    except SQLAlchemyError:
        db.rollback()
        logger.warning(
            "Could not read the refunds (has migration 0012 run?)", exc_info=True
        )
        return {}
    return {order_id: int(total or 0) for order_id, total in rows}


def fully_refunded(db: Session, order_ids: list[int]) -> set[int]:
    """
    The orders whose refunds cover everything that arrived for them.

    Used by views.refunds_due to stop showing "Refund due" on an order the shop
    has already paid back.
    """
    if not order_ids:
        return set()
    paid = dict(
        db.execute(
            select(Payment.order_id, func.coalesce(func.sum(Payment.amount_minor), 0))
            .where(Payment.order_id.in_(order_ids), Payment.status == SUCCEEDED)
            .group_by(Payment.order_id)
        ).all()
    )
    back = refunded_totals(db, order_ids)
    return {
        order_id
        for order_id, arrived in paid.items()
        if arrived > 0 and back.get(order_id, 0) >= int(arrived or 0)
    }


def list_for(db: Session, order: Order) -> list[Refund]:
    """
    This order's refunds, oldest first, for its page and its timeline. Empty if
    the table is not there yet, for the same reason as `refunded_totals`.
    """
    try:
        return list(
            db.scalars(
                select(Refund).where(Refund.order_id == order.id).order_by(Refund.id)
            )
        )
    except SQLAlchemyError:
        db.rollback()
        logger.warning("Could not list the refunds (has migration 0012 run?)", exc_info=True)
        return []


def record(
    db: Session,
    order: Order,
    *,
    amount_minor: int,
    reference: str,
    note: str = "",
    actor: str = s.ADMIN,
    now: datetime | None = None,
) -> Refund:
    """
    Write down a refund the shop has already made. Returns the row.

    Refusals:
      409 not_paid                  nothing arrived for this order
      409 refund_too_much           more than what arrived, counting earlier refunds
      409 refund_already_recorded   this reference is already on this order
    """
    order = s.lock(db, order.id)
    arrived = paid_minor(db, order)
    if arrived <= 0:
        _refuse(
            NOT_PAID,
            "Nothing has been paid on this order, so there is nothing to give back.",
        )

    already = refunded_minor(db, order)
    if already + amount_minor > arrived:
        left = arrived - already
        _refuse(
            TOO_MUCH,
            f"That is more than is left to refund on this order "
            f"({left} paise of {arrived} paise).",
        )

    now = now or _now()
    # The attempt the money came in on, newest first: what a refund is made
    # against in the provider's dashboard.
    payment = db.scalar(
        select(Payment)
        .where(Payment.order_id == order.id, Payment.status == SUCCEEDED)
        .order_by(Payment.id.desc())
    )
    refund = Refund(
        order_id=order.id,
        payment_id=payment.id if payment else None,
        amount_minor=amount_minor,
        currency=order.currency,
        method="manual",
        reference=reference.strip()[:120],
        note=(note or "").strip()[:500],
        actor=actor,
        created_at=now,
    )
    db.add(refund)

    whole = already + amount_minor >= arrived
    if whole:
        # The order has been made whole again. Its status is left alone: a
        # cancelled order stays cancelled, a delivered one stays delivered.
        order.payment_status = s.REFUNDED
    order.updated_at = now
    s.record(
        db,
        order,
        actor=actor,
        note=(
            f"Refunded {rupees(amount_minor)} ({refund.reference})."
            if whole
            else f"Refunded {rupees(amount_minor)} of {rupees(arrived)} ({refund.reference})."
        )[:500],
        now=now,
    )

    try:
        db.commit()
    except IntegrityError:
        # The unique (order_id, reference): this refund is already written down.
        db.rollback()
        logger.warning("A refund was recorded twice for order %s", order.number)
        _refuse(
            DUPLICATE,
            "A refund with that reference is already recorded on this order.",
        )
    db.refresh(refund)
    return refund
