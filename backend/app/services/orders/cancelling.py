"""
Cancelling an order: by the customer, by the shop, or by the system when an
order waited too long for its payment.

- The customer may cancel while it is awaiting payment, placed or confirmed, and
  not once it is paid: a paid order is the shop's to cancel, because the shop
  handles the refund.
- The shop may cancel any order not yet delivered, with a reason. A paid order
  keeps payment_status "paid" and its event says a refund is due. The refund is
  made from PayU's dashboard for now; refunds from here are not built yet.
- An order awaiting payment for longer than PAYMENT_WINDOW is cancelled by the
  system the next time orders are read (no scheduler needed yet). PayU is asked
  first: an order it says was paid is placed instead. While PayU can't be asked,
  or says a payment is still going through, the order waits up to CHECK_GRACE
  longer before it is cancelled anyway.

Cancelling before the plants leave the shop gives back the stock placing the
order took. Once shipped, the plant has gone, so nothing is given back.
"""

from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.order import Order, Payment
from app.services.orders import after_payment, payments, stock
from app.services.orders import statuses as s

# Statuses in which the plants are still at the shop.
STOCK_COMES_BACK_FROM = (s.AWAITING_PAYMENT, s.PLACED, s.CONFIRMED, s.PACKED)

CANNOT_CANCEL = "cannot_cancel"
EXPIRED_NOTE = "Payment wasn't completed within 30 minutes, so the order was cancelled."

# How much longer past PAYMENT_WINDOW an order waits while PayU can't be asked,
# or says its payment is still going through. Past it, the order is cancelled
# anyway, so its plants don't stay off sale; a payment that lands later is still
# recorded, for a refund (payments.REFUND_AFTER_CANCEL).
CHECK_GRACE = timedelta(minutes=30)

# A customer may press Pay near the end of the window. An attempt opened this
# recently is left to finish (within CHECK_GRACE) even when PayU has no payment
# for it yet: they may still be choosing UPI or a card on PayU's page.
FRESH_ATTEMPT = timedelta(minutes=15)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def cancel(
    db: Session, order: Order, *, actor: str, reason: str = "", now: datetime | None = None
) -> None:
    """
    Cancel a locked order, give back its stock if the plants are still here, close
    any payment still open, and record it. Raises BadTransition when `actor` may
    not. The caller commits.
    """
    now = now or _now()
    from_status = order.status
    reason = (reason or "").strip()[:500]

    note = reason
    if order.payment_status == s.PAID:
        note = f"Refund due. {reason}".strip()[:500]
    s.move(db, order, s.CANCELLED, actor=actor, note=note, now=now)

    order.cancel_reason = reason
    order.cancelled_by = actor
    if from_status in STOCK_COMES_BACK_FROM:
        stock.give_back(db, order)
    db.execute(
        update(Payment)
        .where(Payment.order_id == order.id, Payment.status == "created")
        .values(status="failed", failure_reason="Order cancelled", updated_at=now)
        .execution_options(synchronize_session=False)
    )


def customer_cancel(db: Session, order: Order, reason: str = "") -> Order:
    """The customer's Cancel button. 409 cannot_cancel when it is too late or already paid."""
    order = s.lock(db, order.id)
    if order.status not in (s.AWAITING_PAYMENT, s.PLACED, s.CONFIRMED):
        message = (
            "This order is already cancelled."
            if order.status == s.CANCELLED
            else "This order is already being packed, so it can't be cancelled here. "
            "Message us on WhatsApp and we'll help."
        )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": CANNOT_CANCEL, "message": message},
        )
    if order.payment_status == s.PAID:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": CANNOT_CANCEL,
                "message": "This order is paid, so the shop cancels it and refunds you. "
                "Message us on WhatsApp and we'll help.",
            },
        )
    cancel(db, order, actor=s.CUSTOMER, reason=reason or "Cancelled by the customer.")
    db.commit()
    return order


def _fresh_attempt(db: Session, order_id: int, now: datetime) -> bool:
    """Whether a payment for this order was started within FRESH_ATTEMPT."""
    return (
        db.scalar(
            select(Payment.id)
            .where(Payment.order_id == order_id, Payment.created_at > now - FRESH_ATTEMPT)
            .limit(1)
        )
        is not None
    )


def expire_stale(db: Session, now: datetime | None = None) -> int:
    """
    Cancel every order that has waited longer than PAYMENT_WINDOW for its payment,
    and give its stock back. Returns how many. Commits when there were any.

    Each is locked and checked again, so two requests doing this at once cancel
    an order once and give its stock back once.

    Before cancelling, the payment provider is asked about the order's open
    attempts (payments.check_with_provider). Paid: it is placed, not cancelled.
    Unsure, or a payment started within FRESH_ATTEMPT: it waits, until
    CHECK_GRACE past its window has gone too.
    """
    now = now or _now()
    cutoff = now - s.PAYMENT_WINDOW
    stale = list(
        db.execute(
            select(Order.id, Order.placed_at < cutoff - CHECK_GRACE).where(
                Order.status == s.AWAITING_PAYMENT, Order.placed_at < cutoff
            )
        ).all()
    )
    cancelled = 0
    for order_id, past_grace in stale:
        found = db.get(Order, order_id)
        if found is None:
            continue
        verdict = payments.check_with_provider(db, found, now=now)
        if verdict == payments.CHECK_PAID:
            continue
        if not past_grace and (verdict == payments.CHECK_UNSURE or _fresh_attempt(db, order_id, now)):
            continue
        order = s.lock(db, order_id)
        if order is None or order.status != s.AWAITING_PAYMENT:
            continue
        cancel(db, order, actor=s.SYSTEM, reason=EXPIRED_NOTE, now=now)
        cancelled += 1
    if stale:
        db.commit()
    # After-payment tasks that failed earlier get their next try here, so they
    # are retried whenever orders are read, without a scheduler.
    after_payment.run_due(db)
    return cancelled
