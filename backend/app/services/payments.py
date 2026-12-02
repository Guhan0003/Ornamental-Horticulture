"""
Recording a payment against the signed-in customer's cart.

The amount is the cart's total, read again here, never the number the browser
sends. Orders are not built yet, so a payment stands on its own: `order_id`
stays empty, and the cart is not cleared when money is captured.

Starting twice while a payment for the same total is still `created` returns
that payment again, so the customer is not charged twice for one cart. A
second verified confirmation of a payment that is already captured changes
nothing.
"""

import re
import secrets
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.customer import User
from app.models.payment import Payment, PaymentEvent
from app.services import cart
from app.services.accounts import profile
from app.services.providers.payments import (
    PaymentCustomer,
    PaymentProviderError,
    PaymentRejected,
    PaymentsNotEnabled,
    VerifiedPayment,
    get_payment_provider,
)

# PayU's txnid is at most 25 characters, and it is our receipt, so the receipt
# has to be unique and fit. "sw" plus 20 hex characters is 22.
_RECEIPT = re.compile(r"^sw[0-9a-f]{20}$")

CART_NOT_READY = "cart_not_ready"
PAYMENTS_NOT_ENABLED = "payments_not_enabled"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def new_receipt() -> str:
    return "sw" + secrets.token_hex(10)


def customer_for(user: User) -> PaymentCustomer:
    """
    The name, email and phone a hosted page shows.

    PayU's form and its hash both require an email. An order here does not:
    the courier rings the mobile (`profile.ensure_can_order`). When the
    customer has no email, the field is a placeholder built from that mobile.
    Nothing is sent to it; it only has to be the same string in the hash.
    """
    name = (user.name or "").strip()
    first = name.split()[0] if name else "Customer"
    if user.email:
        email = user.email
    else:
        digits = "".join(ch for ch in (user.phone_e164 or "") if ch.isdigit())
        email = f"{digits}@orders.stomatalworld.app"
    phone = "".join(ch for ch in (user.phone_e164 or "") if ch.isdigit())[-10:]
    return PaymentCustomer(first_name=first, email=email, phone=phone)


def _refuse(code: str, message: str) -> None:
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT, detail={"code": code, "message": message}
    )


def _public(payment: Payment) -> dict:
    return {
        "receipt": payment.receipt,
        "amount_minor": payment.amount_minor,
        "currency": payment.currency,
        "status": payment.status,
        "provider": payment.provider,
        "created_at": payment.created_at,
    }


def _checkout_body(payment: Payment, started) -> dict:
    body = _public(payment)
    if started.provider == "payu":
        body["action"] = started.action
        body["fields"] = dict(started.fields)
    else:
        body["key_id"] = started.key_id
        body["order_id"] = started.order_id
    return body


def _open_created(db: Session, user: User, amount_minor: int, currency: str) -> Payment | None:
    """A payment we already started for this cart's total and have not finished."""
    return db.scalar(
        select(Payment)
        .where(
            Payment.user_id == user.id,
            Payment.status == "created",
            Payment.provider == settings.PAYMENT_PROVIDER,
            Payment.amount_minor == amount_minor,
            Payment.currency == currency,
        )
        .order_by(Payment.created_at.desc(), Payment.id.desc())
    )


def start_for_cart(db: Session, user: User, return_url: str) -> dict:
    """
    Open a payment for this customer's cart, or hand back the one already open
    for the same total.
    """
    profile.ensure_can_order(db, user)
    current = cart.read(db, user)
    if not current["checkout_ready"]:
        _refuse(
            CART_NOT_READY,
            "The cart is not ready to pay. Take out anything sold out or still "
            "waiting on a price, then try again.",
        )
    amount_minor = current["subtotal_minor"]
    currency = current["currency"]
    if amount_minor < 1:
        _refuse(CART_NOT_READY, "There is nothing to pay for in the cart.")

    provider = get_payment_provider()
    customer = customer_for(user)
    existing = _open_created(db, user, amount_minor, currency)
    if existing is not None:
        try:
            started = provider.start(
                existing.amount_minor,
                existing.currency,
                existing.receipt,
                customer,
                return_url=return_url,
                order_id=existing.provider_order_id,
            )
        except PaymentsNotEnabled as exc:
            _refuse(PAYMENTS_NOT_ENABLED, str(exc))
        return _checkout_body(existing, started)

    receipt = new_receipt()
    try:
        started = provider.start(
            amount_minor, currency, receipt, customer, return_url=return_url
        )
    except PaymentsNotEnabled as exc:
        _refuse(PAYMENTS_NOT_ENABLED, str(exc))
    except PaymentProviderError:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={
                "code": "provider_unavailable",
                "message": "The payment service did not answer. Nothing was charged. "
                "You can try again, or send the cart on WhatsApp.",
            },
        ) from None

    payment = Payment(
        user_id=user.id,
        provider=settings.PAYMENT_PROVIDER,
        receipt=receipt,
        amount_minor=amount_minor,
        currency=currency,
        status="created",
        provider_order_id=started.order_id or receipt,
        provider_payment_id="",
        method="",
        error_code="",
    )
    db.add(payment)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "payment_conflict",
                "message": "That payment was already started. Open the cart and try again.",
            },
        ) from None
    db.refresh(payment)
    return _checkout_body(payment, started)


def read_for_customer(db: Session, user: User, receipt: str) -> dict:
    payment = db.scalar(
        select(Payment).where(Payment.receipt == receipt, Payment.user_id == user.id)
    )
    if payment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="No payment with that receipt."
        )
    return _public(payment)


def list_for_admin(db: Session, limit: int = 50) -> list[dict]:
    rows = db.scalars(
        select(Payment).order_by(Payment.created_at.desc(), Payment.id.desc()).limit(limit)
    )
    return [_public(row) for row in rows]


def apply_result(db: Session, verified: VerifiedPayment) -> Payment | None:
    """
    Write a verified result onto the payment it names.

    A payment that is already captured is left as it is, whichever result
    arrives second. A result whose amount is not the one we started is not
    written at all.
    """
    payment = _find(db, verified)
    if payment is None:
        return None
    if payment.status == "captured":
        return payment
    if verified.outcome == "captured":
        if verified.amount_minor is not None and verified.amount_minor != payment.amount_minor:
            raise PaymentRejected("The amount did not match the payment we started.")
        payment.status = "captured"
        payment.error_code = ""
        if verified.provider_payment_id:
            payment.provider_payment_id = verified.provider_payment_id
        if verified.provider_order_id:
            payment.provider_order_id = verified.provider_order_id
        if verified.method:
            payment.method = verified.method[:32]
    elif verified.outcome == "failed" and payment.status == "created":
        payment.status = "failed"
        payment.error_code = (verified.error_code or "")[:64]
        if verified.provider_payment_id:
            payment.provider_payment_id = verified.provider_payment_id
        if verified.method:
            payment.method = verified.method[:32]
    payment.updated_at = _now()
    return payment


def _find(db: Session, verified: VerifiedPayment) -> Payment | None:
    if verified.receipt:
        found = db.scalar(select(Payment).where(Payment.receipt == verified.receipt))
        if found is not None:
            return found
    if verified.provider_order_id:
        return db.scalar(
            select(Payment).where(Payment.provider_order_id == verified.provider_order_id)
        )
    return None


def confirm_return(db: Session, fields: dict[str, str]) -> Payment | None:
    """Check a browser reply and, when the signature matches, record it."""
    verified = get_payment_provider().verify_return(fields)
    payment = apply_result(db, verified)
    db.commit()
    return payment


def confirm_razorpay(db: Session, user: User, fields: dict[str, str]) -> dict:
    verified = get_payment_provider().verify_return(fields)
    payment = apply_result(db, verified)
    db.commit()
    if payment is None or payment.user_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="No payment with that receipt."
        )
    return _public(payment)


def accept_webhook(
    db: Session, *, body: bytes, signature: str, header_event_id: str = ""
) -> dict:
    """
    Verify a webhook, store it, and act on it once.

    The signature is checked before the row is written, so a forged body is
    not kept. A second delivery of an event we have already processed is
    answered and ignored.
    """
    provider = get_payment_provider()
    notice = provider.verify_webhook(body, signature)
    event_id = (
        f"{settings.PAYMENT_PROVIDER}:{header_event_id}" if header_event_id else notice.event_id
    )
    existing = db.scalar(select(PaymentEvent).where(PaymentEvent.event_id == event_id))
    if existing is not None and existing.processed_at is not None:
        return {"received": True}

    if existing is None:
        event = PaymentEvent(
            provider=settings.PAYMENT_PROVIDER,
            event_id=event_id,
            type=notice.type[:64],
            payload=notice.payload,
            processed_at=None,
        )
        db.add(event)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            existing = db.scalar(select(PaymentEvent).where(PaymentEvent.event_id == event_id))
            if existing is None or existing.processed_at is not None:
                return {"received": True}
            event = existing
    else:
        event = existing

    if notice.payment is not None and notice.payment.outcome in ("captured", "failed"):
        apply_result(db, notice.payment)
    event.processed_at = _now()
    db.commit()
    return {"received": True}


def shop_redirect(receipt: str) -> str:
    """
    The shop page for a receipt we issued. Anything else goes to the shop's
    front door, so a posted txnid cannot choose the address.
    """
    root = settings.PUBLIC_SITE_URL.rstrip("/")
    if _RECEIPT.fullmatch(receipt or ""):
        return f"{root}/payment/{receipt}"
    return f"{root}/"
