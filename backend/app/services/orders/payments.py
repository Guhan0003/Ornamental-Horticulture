"""
Paying for an order.

Each attempt is a `payments` row, known at the provider by `provider_order_id`:
our own receipt ("sw" + 20 hex, PayU's txnid) for PayU and the simulated
provider, or the order Razorpay opened. Starting one asks the provider for what
the browser needs (`start`): for PayU, a signed form the browser posts to PayU's
page.

A result is believed only through the provider's signature check
(`verify_return`, `verify_webhook`) or from the provider's own API (`check`),
and every believed result goes through one function, `apply`, whichever way it
arrived: PayU posting the browser back, PayU's webhook, asking PayU, Razorpay's
browser message or webhook, or the test page's buttons. So a payment counts
once however many times it is reported.

Asking PayU (`check_with_provider`) covers the customer who paid and then closed
the tab, or lost their signal, before PayU sent them back, when the webhook is
missed too. It runs when they open the order (or press Pay or Cancel on it), and
before an order that waited too long is cancelled; see cancelling.expire_stale.

What `apply` does with a capture depends on where the order is by then:
- awaiting payment: it is paid and placed, and the "Order received" email goes.
- cancelled (it waited past PAYMENT_WINDOW, then the money arrived anyway): it
  stays cancelled, its stock already back on sale, and it is marked paid with
  "Refund due" on its timeline. Money for a cancelled order is never lost.
- already paid by another attempt: the second payment is kept and the timeline
  says one of the two is to be refunded.

The providers:
- `none`: no online payment. The order is placed with its payment "due", and the
  shop marks it paid by hand when it collects the money (`mark_paid`).
- `payu`: PayU's hosted page. What the shop uses.
- `razorpay`: built, unused.
- `simulated`: a pretend provider for development; "Pay (test)" and
  "Fail (test)" sign a result the way a provider's page would (`simulate`).
"""

import logging
import re
import secrets
import uuid
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from typing import Any, NoReturn

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.order import Order, Payment, PaymentEvent, PaymentRecord
from app.services.orders import after_payment, money
from app.services.orders import statuses as s
from app.services.orders.views import items_of
from app.services.providers.payments import (
    PAYU_SIGNED_FIELDS,
    PaymentCustomer,
    PaymentProviderError,
    PaymentRejected,
    SimulatedPaymentProvider,
    VerifiedPayment,
    get_payment_provider,
)

logger = logging.getLogger("stomatalworld.payments")

PAYMENTS_OFF = "payments_off"
NOTHING_TO_PAY = "nothing_to_pay"
PAYMENT_CLOSED = "payment_closed"
PAYMENT_UNVERIFIED = "payment_unverified"
PROVIDER_UNAVAILABLE = "provider_unavailable"
NOT_DUE = "not_due"
TOTAL_MISMATCH = money.TOTAL_MISMATCH

CREATED = "created"
SUCCEEDED = "succeeded"
FAILED = "failed"
MANUAL = "manual"

# PayU's txnid is at most 25 characters, and it is our receipt, so it has to be
# unique and fit. "sw" plus 20 hex characters is 22.
RECEIPT = re.compile(r"^sw[0-9a-f]{20}$")

# Providers whose page can be reopened with the same attempt. PayU refuses a
# txnid it has already seen, so every PayU start is a new attempt.
REUSABLE = ("simulated", "razorpay")

REFUND_AFTER_CANCEL = "Payment arrived after the order was cancelled. Refund due."
REFUND_SECOND_PAYMENT = "A second payment arrived for this order. Refund one of them."

# What asking the provider found, for the order as a whole.
CHECK_PAID = "paid"  # a capture was found and applied: the order is paid now
CHECK_UNSURE = "unsure"  # the provider couldn't be asked, or a payment is still in progress
CHECK_UNPAID = "unpaid"  # the provider has no capture for any open attempt

# One customer refreshing their order page should not become one request to
# PayU per refresh. An attempt asked about recently is answered from memory.
CHECK_EVERY = timedelta(seconds=15)
# The newest few attempts are enough: each Pay press opens one, and a customer
# who pressed it more often than this did not pay on the oldest.
CHECK_AT_MOST = 3

# receipt -> (when we last asked, what we concluded). Per process, which is all
# it needs to be: it only spares PayU repeated questions.
_checked: dict[str, tuple[datetime, str]] = {}

# After PayU could not be reached, it is not asked again for a little while:
# orders are read often, and each would otherwise wait out its own timeout.
DOWN_FOR = timedelta(seconds=30)
_down_until: datetime | None = None


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _refuse(code: str, message: str, http: int = status.HTTP_409_CONFLICT) -> NoReturn:
    raise HTTPException(status_code=http, detail={"code": code, "message": message})


def _not_found(what: str = "Payment") -> NoReturn:
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{what} not found")


def new_receipt() -> str:
    return "sw" + secrets.token_hex(10)


def customer_for(order: Order) -> PaymentCustomer:
    """
    The name, email and phone a hosted page shows, as they were on the order.

    PayU's form and its hash both require an email. An order here does not: the
    courier rings the mobile. Without one, the field is a placeholder built from
    that mobile. Nothing is sent to it; it only has to be the same in the hash.
    """
    name = (order.contact_name or "").strip()
    digits = "".join(ch for ch in (order.contact_phone or "") if ch.isdigit())
    email = order.contact_email or f"{digits}@orders.stomatalworld.app"
    return PaymentCustomer(
        first_name=name.split()[0] if name else "Customer",
        email=email,
        phone=digits[-10:],
    )


def _open_attempt(db: Session, order: Order, mode: str) -> Payment | None:
    if mode not in REUSABLE:
        return None
    return db.scalar(
        select(Payment)
        .where(
            Payment.order_id == order.id,
            Payment.status == CREATED,
            Payment.provider == mode,
            Payment.amount_minor == order.total_minor,
        )
        .order_by(Payment.id.desc())
    )


def start(db: Session, order: Order, *, return_url: str = "") -> dict:
    """
    Open a payment for an order awaiting one, and hand back what the browser
    needs to pay it. After a failed attempt this opens a new one, and the order's
    payment is pending again. `return_url` is where PayU posts the browser back.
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
    problem = money.totals_problem(db, order)
    if problem:
        # Never ask a customer to pay a total that doesn't add up.
        logger.error("Order %s can't be paid: %s", order.number, problem)
        db.rollback()
        _refuse(
            TOTAL_MISMATCH,
            "Something is wrong with this order's total, so it can't be paid online. "
            "Nothing was charged. Please message us on WhatsApp.",
        )

    provider = get_payment_provider()
    payment = _open_attempt(db, order, mode)
    receipt = payment.provider_order_id if payment else new_receipt()
    try:
        started = provider.start(
            order.total_minor,
            order.currency,
            receipt,
            customer_for(order),
            return_url=return_url,
            order_id=payment.provider_order_id if payment and mode == "razorpay" else "",
        )
    except PaymentProviderError:
        db.rollback()
        _refuse(
            PROVIDER_UNAVAILABLE,
            "The payment service did not answer. Nothing was charged. Please try again.",
            http=status.HTTP_502_BAD_GATEWAY,
        )

    if payment is None:
        now = _now()
        payment = Payment(
            order_id=order.id,
            provider=mode,
            amount_minor=order.total_minor,
            currency=order.currency,
            status=CREATED,
            # Razorpay's attempt is known by the order it opened; the others by our receipt.
            provider_order_id=started.order_id or receipt,
            created_at=now,
            updated_at=now,
        )
        db.add(payment)
        if order.payment_status == s.FAILED:
            order.payment_status = s.PENDING
            order.updated_at = now
            s.record(db, order, actor=s.CUSTOMER, note="Trying the payment again.", now=now)
    db.commit()

    body = {
        "mode": mode,
        "payment_id": payment.provider_order_id,
        "amount_minor": payment.amount_minor,
        "currency": payment.currency,
    }
    if started.provider == "payu":
        body["action"] = started.action
        body["fields"] = dict(started.fields)
    elif started.provider == "razorpay":
        body["key_id"] = started.key_id
        body["order_id"] = started.order_id
    return body


def _find(db: Session, verified: VerifiedPayment) -> Payment | None:
    for key in (verified.receipt, verified.provider_order_id):
        if key:
            found = db.scalar(select(Payment).where(Payment.provider_order_id == key))
            if found is not None:
                return found
    return None


def apply(db: Session, verified: VerifiedPayment, via: str) -> Order | None:
    """
    Write a believed result onto the attempt it names, and its order. Returns the
    order, or None when no attempt has that id. Safe to repeat: an attempt that
    has succeeded stays succeeded, whatever arrives after. Caller commits.

    `via` is how the result reached us (models.order.CONFIRMED_VIA). A capture
    writes the payment record and schedules the after-payment trigger, in the
    caller's transaction, so the payment, its record and its follow-ups are
    saved together or not at all.

    A capture for an amount or a currency other than the attempt's is refused
    (PaymentRejected) and changes nothing.
    """
    payment = _find(db, verified)
    if payment is None:
        logger.warning("A verified payment result named no attempt we know")
        return None
    order = s.lock(db, payment.order_id)
    # Read the attempt again now the order is locked: the browser's return and
    # PayU's webhook often land together, and the one that waited for the lock
    # must see what the other wrote, or it would take one payment for two.
    payment = db.scalar(
        select(Payment)
        .where(Payment.id == payment.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if payment.status == SUCCEEDED or verified.outcome == "pending":
        return order

    now = _now()
    if verified.outcome == "captured":
        if verified.amount_minor is not None and verified.amount_minor != payment.amount_minor:
            logger.error("Payment for order %s came back for a different amount", order.number)
            raise PaymentRejected("The amount did not match the payment we started.")
        if verified.currency and verified.currency != payment.currency:
            logger.error("Payment for order %s came back in a different currency", order.number)
            raise PaymentRejected("The currency did not match the payment we started.")
        payment.status = SUCCEEDED
        payment.failure_reason = ""
        payment.provider_payment_id = verified.provider_payment_id or payment.provider_payment_id
        payment.method = (verified.method or "")[:32]
        payment.updated_at = now
        before = order.status
        trigger = _captured(db, order, now)
        _write_record(db, order, payment, verified, via=via, before=before, trigger=trigger, now=now)
        after_payment.schedule(db, order, payment, trigger, now)
        return order

    # A signed failure. One for an attempt already closed changes nothing.
    if payment.status != CREATED:
        return order
    payment.status = FAILED
    payment.failure_reason = (verified.error_code or "Payment failed.")[:500]
    payment.provider_payment_id = verified.provider_payment_id or payment.provider_payment_id
    payment.method = (verified.method or "")[:32]
    payment.updated_at = now
    # The order says "failed" only when this was its newest attempt: a late
    # failure for an older one must not tell a customer paying on a newer one
    # that their payment failed.
    newer = db.scalar(
        select(Payment.id).where(
            Payment.order_id == order.id, Payment.id > payment.id, Payment.status == CREATED
        ).limit(1)
    )
    if order.status == s.AWAITING_PAYMENT and order.payment_status != s.PAID and newer is None:
        order.payment_status = s.FAILED
        order.updated_at = now
        s.record(db, order, actor=s.PAYMENT, note="Payment failed. You can try again.", now=now)
    return order


def _captured(db: Session, order: Order, now: datetime) -> str:
    """Move the order on for money received. Returns the after-payment trigger."""
    if order.status == s.AWAITING_PAYMENT:
        order.payment_status = s.PAID
        order.paid_at = now
        s.move(db, order, s.PLACED, actor=s.PAYMENT, note="Payment received.", now=now)
        return after_payment.ORDER_PAID
    if order.payment_status == s.PAID:
        logger.error("Order %s was paid twice", order.number)
        s.record(db, order, actor=s.PAYMENT, note=REFUND_SECOND_PAYMENT, now=now)
        return after_payment.PAID_TWICE
    # Cancelled while the customer was paying (the payment window ran out). The
    # stock is back on sale, so the order is not revived; the money is recorded
    # and the shop refunds it.
    logger.error("Order %s was paid after it was cancelled", order.number)
    order.payment_status = s.PAID
    order.paid_at = now
    order.updated_at = now
    s.record(db, order, actor=s.PAYMENT, note=REFUND_AFTER_CANCEL, now=now)
    return after_payment.PAID_AFTER_CANCEL


def _text(value: Any, limit: int) -> str:
    return ("" if value is None else str(value)).strip()[:limit]


def _paise_or_none(value: Any) -> int | None:
    """A provider's rupee string ("449.00") in paise, or None when it isn't one."""
    text = _text(value, 32)
    whole, dot, fraction = text.partition(".")
    if not whole.isdigit() or (dot and not fraction.isdigit()) or len(fraction) > 2:
        return None
    return int(whole) * 100 + int(fraction.ljust(2, "0") or "0")


def _bank_ref(details: dict) -> str:
    """The bank's reference: PayU's bank_ref_num; Razorpay's RRN or UPI id."""
    acquirer = details.get("acquirer_data") if isinstance(details.get("acquirer_data"), dict) else {}
    for value in (
        details.get("bank_ref_num"),
        details.get("bank_ref_no"),
        acquirer.get("rrn"),
        acquirer.get("upi_transaction_id"),
        acquirer.get("bank_transaction_id"),
    ):
        if value not in (None, "", "NA", "null"):
            return _text(value, 64)
    return ""


def _write_record(
    db: Session,
    order: Order,
    payment: Payment,
    verified: VerifiedPayment,
    *,
    via: str,
    before: str,
    trigger: str,
    now: datetime,
) -> PaymentRecord:
    """
    The payment record: everything about this payment, copied in once. Money
    that arrived is always recorded, even for an order whose total looks wrong;
    that is logged loudly for the shop, never refused.
    """
    problem = money.totals_problem(db, order)
    if problem:
        logger.error("Order %s was paid, but its money doesn't add up: %s", order.number, problem)
    details = dict(verified.details or {})
    lines = items_of(db, order)
    record = PaymentRecord(
        payment_id=payment.id,
        order_id=order.id,
        order_number=order.number,
        customer_user_id=order.user_id,
        amount_minor=payment.amount_minor,
        currency=payment.currency,
        provider_debited_minor=_paise_or_none(details.get("net_amount_debit")),
        subtotal_minor=order.subtotal_minor,
        delivery_fee_minor=order.delivery_fee_minor,
        order_total_minor=order.total_minor,
        item_count=order.item_count,
        items=[
            {
                "plant_name": line.plant_name,
                "variant_label": line.variant_label,
                "sku": line.sku,
                "unit_price_minor": line.unit_price_minor,
                "quantity": line.quantity,
                "line_total_minor": line.line_total_minor,
            }
            for line in lines
        ],
        provider=payment.provider,
        provider_txn_id=payment.provider_order_id or "",
        provider_payment_id=payment.provider_payment_id or "",
        bank_ref=_bank_ref(details),
        method=payment.method or "",
        bank_code=_text(details.get("bankcode") or details.get("bank"), 32),
        card_network=_text(details.get("card_type") or details.get("network"), 32),
        issuing_bank=_text(details.get("issuing_bank"), 64),
        gateway=_text(details.get("PG_TYPE") or details.get("pg_type"), 32),
        provider_time=_text(details.get("addedon"), 32),
        customer_name=order.contact_name,
        customer_phone=order.contact_phone,
        customer_email=order.contact_email,
        recipient_name=order.recipient_name,
        recipient_phone=order.recipient_phone,
        line1=order.line1,
        line2=order.line2,
        landmark=order.landmark,
        city=order.city,
        district=order.district,
        state=order.state,
        pincode=order.pincode,
        country=order.country,
        customer_note=order.customer_note,
        paid_at=now,
        confirmed_via=via,
        order_status_before=before,
        refund_due=trigger in (after_payment.PAID_AFTER_CANCEL, after_payment.PAID_TWICE),
        provider_payload=details,
        created_at=now,
    )
    db.add(record)
    return record


def _keep_message(db: Session, verified: VerifiedPayment, via: str) -> None:
    """
    Keep the provider's message itself, as believed, among the payment events.
    Webhooks are kept by accept_webhook, by their own event id.
    """
    mode = settings.PAYMENT_PROVIDER
    now = _now()
    if via == "return":
        # The browser carries the return, so it can be sent again and again.
        # One kept message per attempt and outcome is enough.
        event_id = f"{mode}:return:{verified.receipt}:{verified.outcome}"[:120]
        if db.scalar(select(PaymentEvent.id).where(PaymentEvent.event_id == event_id)) is not None:
            return
    else:
        event_id = f"{mode}:{via}:{uuid.uuid4().hex}"
    db.add(
        PaymentEvent(
            provider=mode,
            event_id=event_id,
            type=f"{mode}.{via}.{verified.outcome}"[:64],
            payload=dict(verified.details or {}),
            received_at=now,
            processed_at=now,
        )
    )


def _settle(db: Session, verified: VerifiedPayment, via: str) -> Order | None:
    """
    Keep the message, apply it, and commit, all in one transaction; then run the
    after-payment tasks it scheduled.
    """
    _keep_message(db, verified, via)
    order = apply(db, verified, via)
    db.commit()
    after_payment.run_due(db)
    return order


def confirm_return(db: Session, fields: dict[str, str]) -> Order | None:
    """
    PayU posted the browser back. Believed only when the hash matches; then the
    result is applied. Returns the order, or None when the reply could not be
    believed or named no attempt.
    """
    try:
        verified = _confirmed(get_payment_provider().verify_return(fields))
        return _settle(db, verified, "return")
    except PaymentRejected as exc:
        db.rollback()
        logger.warning("A payment return was not believed: %s", exc)
        return None


def order_for_receipt(db: Session, receipt: str) -> Order | None:
    """The order an attempt belongs to, for sending the browser back to it."""
    if not RECEIPT.fullmatch(receipt or ""):
        return None
    payment = db.scalar(select(Payment).where(Payment.provider_order_id == receipt))
    return db.get(Order, payment.order_id) if payment else None


def _remember(receipt: str, now: datetime, result: str) -> None:
    if len(_checked) > 1000:
        for old in [key for key, (when, _) in _checked.items() if now - when >= CHECK_EVERY]:
            del _checked[old]
    _checked[receipt] = (now, result)


def _ask(provider, receipt: str, now: datetime) -> VerifiedPayment | str | None:
    """
    The provider's answer for one attempt: a VerifiedPayment, None when it has
    no payment under that id, or CHECK_UNSURE when it couldn't be asked.
    """
    global _down_until
    if _down_until is not None and now < _down_until:
        return CHECK_UNSURE
    try:
        return provider.check(receipt)
    except PaymentProviderError as exc:
        logger.warning("Could not ask the payment provider about an attempt: %s", exc)
        _down_until = now + DOWN_FOR
        return CHECK_UNSURE


def _confirmed(verified: VerifiedPayment) -> VerifiedPayment:
    """
    A signed capture from the browser or a webhook, with PayU's own word for
    what its hash does not cover. Only the status, amount and txnid are signed;
    the PayU id, bank reference and method kept in the payment record for good
    are taken from PayU's verify API. When PayU can't confirm it just now, the
    capture still counts (its status and amount are signed), but only the
    signed fields are kept.
    """
    if verified.outcome != "captured":
        return verified
    provider = get_payment_provider()
    if not provider.can_check:
        return verified
    answer = _ask(provider, verified.receipt, _now())
    if (
        isinstance(answer, VerifiedPayment)
        and answer.outcome == "captured"
        and answer.amount_minor == verified.amount_minor
    ):
        return answer
    logger.warning("PayU could not confirm payment %s just now; keeping its signed fields only", verified.receipt)
    details = verified.details or {}
    return replace(
        verified,
        provider_payment_id="",
        method="",
        details={key: details[key] for key in PAYU_SIGNED_FIELDS if key in details},
    )


def check_with_provider(db: Session, order: Order, now: datetime | None = None) -> str:
    """
    Ask the provider how this order's attempts (open, or failed) ended, and apply what it
    says, for an order still awaiting payment. Returns CHECK_PAID when a capture
    was found (the order is paid and placed now, and emailed), CHECK_UNSURE when
    the provider couldn't be asked or a payment is still in progress, and
    CHECK_UNPAID otherwise, including for an order there is nothing to ask about.

    No row is locked while the provider is asked; `apply` locks and checks
    again, so a return or webhook landing at the same moment counts once.
    """
    mode = settings.PAYMENT_PROVIDER
    if order.status != s.AWAITING_PAYMENT or order.payment_provider != mode:
        return CHECK_UNPAID
    provider = get_payment_provider()
    if not provider.can_check:
        return CHECK_UNPAID
    now = now or _now()
    attempts = list(
        db.scalars(
            select(Payment)
            .where(
                Payment.order_id == order.id,
                Payment.provider == mode,
                # A failed attempt too: PayU lets the customer try again under
                # the same txnid, and that retry may have gone through.
                Payment.status.in_((CREATED, FAILED)),
            )
            .order_by(Payment.id.desc())
            .limit(CHECK_AT_MOST)
        )
    )
    # Nothing is written while the provider is asked; end the read first.
    db.commit()

    found = CHECK_UNPAID
    for index, attempt in enumerate(attempts):
        receipt = attempt.provider_order_id
        recent = _checked.get(receipt)
        if recent is not None and now - recent[0] < CHECK_EVERY:
            if recent[1] == CHECK_UNSURE:
                found = CHECK_UNSURE
            continue

        answer = _ask(provider, receipt, now)
        result = CHECK_UNPAID
        if answer == CHECK_UNSURE:
            result = CHECK_UNSURE
        elif isinstance(answer, VerifiedPayment):
            if answer.outcome == "captured":
                try:
                    _settle(db, answer, "check")
                except PaymentRejected:
                    db.rollback()
                    logger.error("PayU reported a payment for order %s of a different amount", order.number)
                    result = CHECK_UNSURE
                else:
                    logger.info("Order %s was found paid by asking the provider", order.number)
                    _remember(receipt, now, CHECK_PAID)
                    return CHECK_PAID
            elif answer.outcome == "pending":
                result = CHECK_UNSURE
            elif index == 0 and attempt.status == CREATED:
                # A failure is written for the newest attempt only: an older one
                # failing must not tell a customer paying on a newer one that
                # their payment failed. One already failed needs nothing new.
                _settle(db, answer, "check")
        _remember(receipt, now, result)
        if result == CHECK_UNSURE:
            found = CHECK_UNSURE
    return found


def confirm_razorpay(db: Session, order: Order, fields: dict[str, str]) -> Order:
    """Razorpay checkout's "paid" message for this order. 400 when the signature fails."""
    try:
        verified = get_payment_provider().verify_return(fields)
    except PaymentRejected:
        _refuse(PAYMENT_UNVERIFIED, "We couldn't confirm that payment.", http=status.HTTP_400_BAD_REQUEST)
    payment = _find(db, verified)
    if payment is None or payment.order_id != order.id:
        _not_found()
    return _settle(db, verified, "browser")


def accept_webhook(
    db: Session, *, body: bytes, signature: str, header_event_id: str = ""
) -> dict:
    """
    Verify a provider's webhook, keep it, and act on it once.

    The signature is checked before anything is written, so a forged body is not
    kept. A second delivery of an event already processed is answered and ignored.
    Raises PaymentRejected for a bad signature or an amount that does not match.
    """
    mode = settings.PAYMENT_PROVIDER
    notice = get_payment_provider().verify_webhook(body, signature)
    event_id = f"{mode}:{header_event_id}" if header_event_id else notice.event_id

    event = db.scalar(select(PaymentEvent).where(PaymentEvent.event_id == event_id))
    if event is not None and event.processed_at is not None:
        return {"received": True}
    # PayU's own word on what its hash doesn't cover, asked before anything is
    # written, so no row is held while PayU answers.
    payment = _confirmed(notice.payment) if notice.payment is not None else None
    if event is None:
        event = PaymentEvent(
            provider=mode,
            event_id=event_id,
            type=notice.type[:64],
            payload=notice.payload,
            processed_at=None,
        )
        db.add(event)
        try:
            db.flush()
        except IntegrityError:
            # The same notice, delivered twice at once: the other one has it.
            db.rollback()
            return {"received": True}

    if payment is not None and payment.outcome in ("captured", "failed"):
        apply(db, payment, "webhook")
    event.processed_at = _now()
    db.commit()
    after_payment.run_due(db)
    return {"received": True}


def simulate(db: Session, order: Order, payment_id: str, outcome: str) -> Order:
    """
    The test payment page's two buttons. 404 unless PAYMENT_PROVIDER is
    "simulated", or when the attempt is not this order's. Signs the result as a
    provider's page would, then goes through the same `apply` as PayU's reply.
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

    provider = get_payment_provider()
    assert isinstance(provider, SimulatedPaymentProvider)
    word = "success" if outcome == "success" else "failure"
    paid_as = provider.new_payment_id()
    verified = provider.verify_return(
        {
            "receipt": payment.provider_order_id,
            "payment_id": paid_as,
            "status": word,
            "signature": provider.sign(payment.provider_order_id, paid_as, word),
        }
    )
    return _settle(db, verified, "test")


def mark_paid(db: Session, order: Order, note: str = "") -> Order:
    """
    The shop collected the money itself (cash or UPI): the order's payment was
    due and is now paid, with a `manual` payment row, its payment record, an
    event, and the after-payment trigger "paid_by_hand".
    """
    order = s.lock(db, order.id)
    if order.payment_status != s.DUE or order.status == s.CANCELLED:
        _refuse(NOT_DUE, "Only an order whose payment is due can be marked paid.")
    now = _now()
    note = (note or "").strip()[:500]
    payment = Payment(
        order_id=order.id,
        provider=MANUAL,
        amount_minor=order.total_minor,
        currency=order.currency,
        status=SUCCEEDED,
        created_at=now,
        updated_at=now,
    )
    db.add(payment)
    db.flush()
    before = order.status
    order.payment_status = s.PAID
    order.paid_at = now
    order.updated_at = now
    s.record(db, order, actor=s.ADMIN, note=note or "Payment collected.", now=now)
    by_hand = VerifiedPayment(outcome="captured", receipt="", details={"note": note} if note else {})
    _write_record(
        db, order, payment, by_hand, via="shop", before=before,
        trigger=after_payment.PAID_BY_HAND, now=now,
    )
    after_payment.schedule(db, order, payment, after_payment.PAID_BY_HAND, now)
    db.commit()
    after_payment.run_due(db)
    return order


def list_recent(db: Session, limit: int = 50) -> list[dict]:
    """The latest payment attempts across all orders, with their records, for the dashboard."""
    rows = db.execute(
        select(Payment, Order.number, Order.public_id, PaymentRecord)
        .join(Order, Order.id == Payment.order_id)
        .outerjoin(PaymentRecord, PaymentRecord.payment_id == Payment.id)
        .order_by(Payment.created_at.desc(), Payment.id.desc())
        .limit(limit)
    ).all()
    return [
        {
            "order_number": number,
            "order_id": public_id,
            "provider": payment.provider,
            "amount_minor": payment.amount_minor,
            "currency": payment.currency,
            "status": payment.status,
            "method": payment.method,
            "receipt": payment.provider_order_id,
            "provider_payment_id": payment.provider_payment_id,
            "failure_reason": payment.failure_reason,
            "created_at": payment.created_at,
            "updated_at": payment.updated_at,
            "paid_at": record.paid_at if record else None,
            "bank_ref": record.bank_ref if record else None,
            "confirmed_via": record.confirmed_via if record else None,
            "refund_due": bool(record and record.refund_due),
        }
        for payment, number, public_id, record in rows
    ]


def list_records(db: Session, limit: int = 50) -> list[dict]:
    """Payment records, newest first, each exactly as written."""
    rows = db.execute(
        select(PaymentRecord, Order.public_id)
        .join(Order, Order.id == PaymentRecord.order_id)
        .order_by(PaymentRecord.paid_at.desc(), PaymentRecord.id.desc())
        .limit(limit)
    ).all()
    out = []
    for record, public_id in rows:
        data = {column.name: getattr(record, column.name) for column in PaymentRecord.__table__.columns}
        data["order_id"] = public_id
        out.append(data)
    return out
