"""
Paying for an order, shaped for Razorpay so it drops in with M5.

Each attempt is a `payments` row. Starting one asks the provider to open a
payment for the order's total (`create_order`), and the browser pays against the
provider's id for it. A payment is believed only when its signature checks out
(`verify_payment_signature`), and only then is the order paid and placed.

Today the provider is either:
- `none`: no online payment. The order is placed with its payment "due", and the
  shop marks it paid by hand when it collects the money (`mark_paid`).
- `simulated`: a pretend provider (providers/payments.py). The "Pay (test)" and
  "Fail (test)" buttons call `simulate`, which stands in for the provider's own
  checkout page and then goes through the same confirm step Razorpay will.
"""

from datetime import datetime, timezone
from typing import NoReturn

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.order import Order, Payment
from app.services.orders import emails
from app.services.orders import statuses as s
from app.services.providers.payments import SimulatedPaymentProvider, get_payment_provider

PAYMENTS_OFF = "payments_off"
NOTHING_TO_PAY = "nothing_to_pay"
PAYMENT_CLOSED = "payment_closed"
PAYMENT_UNVERIFIED = "payment_unverified"
NOT_DUE = "not_due"

CREATED = "created"
SUCCEEDED = "succeeded"
FAILED = "failed"
MANUAL = "manual"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _refuse(code: str, message: str, http: int = status.HTTP_409_CONFLICT) -> NoReturn:
    raise HTTPException(status_code=http, detail={"code": code, "message": message})


def _not_found(what: str = "Payment") -> NoReturn:
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{what} not found")


def start(db: Session, order: Order) -> dict:
    """
    Open a payment for an order awaiting one, or hand back the one already open,
    so a reloaded payment page does not start a second attempt. After a failed
    attempt this opens a new one, and the order's payment is pending again.
    """
    mode = settings.PAYMENT_PROVIDER
    if mode == "none":
        _refuse(
            PAYMENTS_OFF,
            "Online payment isn't switched on. The shop will confirm your order and "
            "collect the payment.",
        )
    order = s.lock(db, order.id)
    if order.status != s.AWAITING_PAYMENT or order.payment_provider != mode:
        _refuse(NOTHING_TO_PAY, "There is nothing to pay on this order.")

    payment = db.scalar(
        select(Payment)
        .where(
            Payment.order_id == order.id,
            Payment.status == CREATED,
            Payment.provider == mode,
            Payment.amount_minor == order.total_minor,
        )
        .order_by(Payment.id.desc())
    )
    if payment is None:
        now = _now()
        opened = get_payment_provider().create_order(
            order.total_minor, order.currency, receipt=order.number
        )
        payment = Payment(
            order_id=order.id,
            provider=mode,
            amount_minor=order.total_minor,
            currency=order.currency,
            status=CREATED,
            provider_order_id=opened["id"],
            created_at=now,
            updated_at=now,
        )
        db.add(payment)
        if order.payment_status == s.FAILED:
            order.payment_status = s.PENDING
            order.updated_at = now
            s.record(db, order, actor=s.CUSTOMER, note="Trying the payment again.", now=now)
    db.commit()
    return {
        "mode": mode,
        "payment_id": payment.provider_order_id,
        "amount_minor": payment.amount_minor,
        "currency": payment.currency,
    }


def confirm(
    db: Session, order: Order, payment: Payment, provider_payment_id: str, signature: str
) -> None:
    """
    The provider says this attempt was paid. Believed only with a good signature;
    then the payment succeeds and the order is paid and placed. Caller commits.
    """
    if not get_payment_provider().verify_payment_signature(
        payment.provider_order_id, provider_payment_id, signature
    ):
        _refuse(PAYMENT_UNVERIFIED, "We couldn't confirm that payment.", http=status.HTTP_400_BAD_REQUEST)
    now = _now()
    payment.status = SUCCEEDED
    payment.provider_payment_id = provider_payment_id
    payment.updated_at = now
    order.payment_status = s.PAID
    order.paid_at = now
    s.move(db, order, s.PLACED, actor=s.PAYMENT, note="Payment received.", now=now)


def fail(db: Session, order: Order, payment: Payment, reason: str) -> None:
    """The attempt failed. The order keeps waiting, and may be paid again. Caller commits."""
    now = _now()
    payment.status = FAILED
    payment.failure_reason = reason[:500]
    payment.updated_at = now
    order.payment_status = s.FAILED
    order.updated_at = now
    s.record(db, order, actor=s.PAYMENT, note="Payment failed. You can try again.", now=now)


def simulate(db: Session, order: Order, payment_id: str, outcome: str) -> Order:
    """
    The test payment page's two buttons. 404 unless PAYMENT_PROVIDER is
    "simulated", or when the payment is not this order's.
    """
    if settings.PAYMENT_PROVIDER != "simulated":
        # As if the route did not exist: there is no test payment to make.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")
    order = s.lock(db, order.id)
    payment = db.scalar(
        select(Payment).where(
            Payment.order_id == order.id,
            Payment.provider == "simulated",
            Payment.provider_order_id == payment_id,
        )
    )
    if payment is None:
        _not_found()
    if payment.status == SUCCEEDED and outcome == "success":
        # The same tap again: it has already been paid.
        return order
    if order.status != s.AWAITING_PAYMENT:
        _refuse(NOTHING_TO_PAY, "There is nothing to pay on this order.")
    if payment.status != CREATED:
        _refuse(PAYMENT_CLOSED, "This payment attempt has ended. Start a new one.")

    if outcome == "success":
        provider = get_payment_provider()
        assert isinstance(provider, SimulatedPaymentProvider)
        paid_as = provider.new_payment_id()
        confirm(db, order, payment, paid_as, provider.sign(payment.provider_order_id, paid_as))
    else:
        fail(db, order, payment, "Test payment failed.")
    db.commit()
    if order.status == s.PLACED:
        emails.send_order_received(db, order)
    return order


def mark_paid(db: Session, order: Order, note: str = "") -> Order:
    """
    The shop collected the money itself (cash or UPI): the order's payment was
    due and is now paid, with a `manual` payment row and an event.
    """
    order = s.lock(db, order.id)
    if order.payment_status != s.DUE or order.status == s.CANCELLED:
        _refuse(NOT_DUE, "Only an order whose payment is due can be marked paid.")
    now = _now()
    db.add(
        Payment(
            order_id=order.id,
            provider=MANUAL,
            amount_minor=order.total_minor,
            currency=order.currency,
            status=SUCCEEDED,
            created_at=now,
            updated_at=now,
        )
    )
    order.payment_status = s.PAID
    order.paid_at = now
    order.updated_at = now
    s.record(db, order, actor=s.ADMIN, note=(note or "").strip() or "Payment collected.", now=now)
    db.commit()
    return order
