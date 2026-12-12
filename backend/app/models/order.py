"""
Orders: what a customer bought, where it goes, and everything that happened to it.

An order is a record, not a view. Everything a customer saw when they placed it
is copied in: each plant's name, size, photo and price, the address, the contact
(ACCOUNTS_AND_ORDERS.md §1, rule 5). Editing a plant, an address or a profile
afterwards never rewrites an old order.

Orders are kept for the shop's books when an account is deleted: the order's
user goes (ON DELETE SET NULL, and deletion.py sets it null itself), and its
contact and address are blanked except the name, city, state and pincode.

The rules (numbering, statuses, payments, cancelling) live in app/services/orders/.

Money is guarded twice: by the code, and by the database itself. CHECK
constraints refuse a total that isn't subtotal + delivery, a line that isn't
price × quantity, and any amount of zero or less, so no bug can ever write a
wrong number. A payment record (`payment_records`), once written, can't have
its amount, ids or time changed or be deleted: triggers in the database refuse
it (RECORD_GUARDS).
"""

import secrets
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    DDL,
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    event,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

# The values each status column may hold. Kept here, beside the CHECK
# constraints that enforce them; services/orders/statuses.py names them.
ORDER_STATUSES = (
    "awaiting_payment",
    "placed",
    "confirmed",
    "packed",
    "shipped",
    "delivered",
    "cancelled",
)
ORDER_PAYMENT_STATUSES = ("due", "pending", "paid", "failed", "refunded")
ORDER_PROVIDERS = ("none", "simulated", "payu", "razorpay")
PAYMENT_PROVIDERS = ("simulated", "payu", "razorpay", "manual")
PAYMENT_STATUSES = ("created", "succeeded", "failed")
# How a payment was confirmed: PayU sending the browser back, PayU's webhook,
# asking PayU's verify API, Razorpay's browser message, the test page, or the
# shop recording money it collected itself.
CONFIRMED_VIA = ("return", "webhook", "check", "browser", "test", "shop")
TASK_STATUSES = ("pending", "done", "failed")


def _one_of(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def new_order_public_id() -> str:
    """The id in an order's URL. Random, so order pages can't be counted or guessed."""
    return secrets.token_urlsafe(16)


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        # A checkout attempt sent twice (a double tap, a retry on a bad network)
        # is one order. Null user_id (a deleted account) never clashes.
        UniqueConstraint("user_id", "idempotency_key"),
        # A customer's orders, newest first.
        Index("ix_orders_user_id_placed_at", "user_id", "placed_at"),
        # The dashboard's tabs, newest first, and the search for unpaid orders
        # that have waited too long.
        Index("ix_orders_status_placed_at", "status", "placed_at"),
        # The dashboard's "All" tab, newest first.
        Index("ix_orders_placed_at", "placed_at"),
        # The orders just delivered, for asking how the plants are
        # (services/reviews/reminders.py).
        Index("ix_orders_delivered_at", "delivered_at"),
        # The total is exactly its parts, and an order is never for nothing.
        CheckConstraint(
            "total_minor = subtotal_minor + delivery_fee_minor", name="ck_orders_total_adds_up"
        ),
        CheckConstraint("subtotal_minor > 0", name="ck_orders_subtotal_positive"),
        CheckConstraint("delivery_fee_minor >= 0", name="ck_orders_delivery_not_negative"),
        CheckConstraint("item_count > 0", name="ck_orders_item_count_positive"),
        CheckConstraint(_one_of("status", ORDER_STATUSES), name="ck_orders_status"),
        CheckConstraint(
            _one_of("payment_status", ORDER_PAYMENT_STATUSES), name="ck_orders_payment_status"
        ),
        CheckConstraint(
            _one_of("payment_provider", ORDER_PROVIDERS), name="ck_orders_payment_provider"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(32), unique=True, default=new_order_public_id
    )
    # SW-YYMMDD-NNNN, the IST day it was placed and its place in that day.
    number: Mapped[str] = mapped_column(String(20), unique=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    # awaiting_payment / placed / confirmed / packed / shipped / delivered / cancelled
    status: Mapped[str] = mapped_column(String(20))
    # due / pending / paid / failed / refunded
    payment_status: Mapped[str] = mapped_column(String(20))
    # none / simulated / payu / razorpay: how the customer was to pay when they ordered.
    payment_provider: Mapped[str] = mapped_column(String(20))
    channel: Mapped[str] = mapped_column(String(20), default="web")
    currency: Mapped[str] = mapped_column(String(3), default="INR")

    # Pieces: the sum of the quantities.
    item_count: Mapped[int] = mapped_column(Integer)
    subtotal_minor: Mapped[int] = mapped_column(Integer)
    # Zero for now: delivery charges, if any, are confirmed with the order.
    delivery_fee_minor: Mapped[int] = mapped_column(Integer, default=0)
    total_minor: Mapped[int] = mapped_column(Integer)

    # Who to ring about it. The phone was verified when the order was placed.
    contact_name: Mapped[str] = mapped_column(String(120))
    contact_phone: Mapped[str] = mapped_column(String(16))
    contact_email: Mapped[str | None] = mapped_column(String(254), nullable=True)

    # Where it goes, as the address said at the time.
    recipient_name: Mapped[str] = mapped_column(String(120))
    recipient_phone: Mapped[str] = mapped_column(String(16))
    line1: Mapped[str] = mapped_column(String(200))
    line2: Mapped[str] = mapped_column(String(200), default="")
    landmark: Mapped[str] = mapped_column(String(120), default="")
    city: Mapped[str] = mapped_column(String(100))
    district: Mapped[str] = mapped_column(String(100), default="")
    state: Mapped[str] = mapped_column(String(100))
    pincode: Mapped[str] = mapped_column(String(6))
    country: Mapped[str] = mapped_column(String(2), default="IN")
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)

    customer_note: Mapped[str] = mapped_column(String(500), default="")
    # From the checkout page, one per attempt.
    idempotency_key: Mapped[str] = mapped_column(String(64))

    # The exact moment it was placed, in UTC.
    placed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    packed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    shipped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancel_reason: Mapped[str] = mapped_column(String(500), default="")
    # customer / admin / system
    cancelled_by: Mapped[str | None] = mapped_column(String(20), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )


class OrderItem(Base):
    """
    One size of one plant in an order, as it was when ordered. The plant and size
    may later be deleted (SET NULL); the copy stays.
    """

    __tablename__ = "order_items"
    __table_args__ = (
        # A line is exactly price × quantity, at a real price.
        CheckConstraint(
            "line_total_minor = unit_price_minor * quantity", name="ck_order_items_line_adds_up"
        ),
        CheckConstraint("unit_price_minor > 0", name="ck_order_items_price_positive"),
        CheckConstraint("quantity > 0", name="ck_order_items_quantity_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), index=True
    )
    plant_id: Mapped[int | None] = mapped_column(
        ForeignKey("plants.id", ondelete="SET NULL"), nullable=True, index=True
    )
    variant_id: Mapped[int | None] = mapped_column(
        ForeignKey("plant_variants.id", ondelete="SET NULL"), nullable=True, index=True
    )

    plant_slug: Mapped[str] = mapped_column(String(160))
    plant_name: Mapped[str] = mapped_column(String(200))
    scientific_name: Mapped[str] = mapped_column(String(200), default="")
    variant_label: Mapped[str] = mapped_column(String(80), default="")
    sku: Mapped[str | None] = mapped_column(String(64), nullable=True)
    image_url: Mapped[str] = mapped_column(Text, default="")
    unit_price_minor: Mapped[int] = mapped_column(Integer)
    original_price_minor: Mapped[int | None] = mapped_column(Integer, nullable=True)
    quantity: Mapped[int] = mapped_column(Integer)
    line_total_minor: Mapped[int] = mapped_column(Integer)
    # Whether placing the order took this many from the size's counted stock, so
    # that cancelling gives back exactly what was taken, and nothing for a size
    # the shop only started counting afterwards.
    stock_taken: Mapped[bool] = mapped_column(Boolean, default=False)


class OrderEvent(Base):
    """One change to an order: its status, its payment, or both. The timeline."""

    __tablename__ = "order_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), index=True
    )
    # Null on the first event, when the order came into being.
    from_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    to_status: Mapped[str] = mapped_column(String(20))
    # The payment status after this change.
    payment_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # customer / admin / system / payment
    actor: Mapped[str] = mapped_column(String(20))
    note: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Payment(Base):
    """
    One attempt to pay for an order, or one payment the shop recorded by hand
    (provider "manual"). A retry after a failure is a new row.
    """

    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint("amount_minor > 0", name="ck_payments_amount_positive"),
        CheckConstraint(_one_of("status", PAYMENT_STATUSES), name="ck_payments_status"),
        CheckConstraint(_one_of("provider", PAYMENT_PROVIDERS), name="ck_payments_provider"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), index=True
    )
    # simulated / payu / razorpay / manual
    provider: Mapped[str] = mapped_column(String(20))
    amount_minor: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    # created / succeeded / failed
    status: Mapped[str] = mapped_column(String(20))
    # What the attempt is known by at the provider: for PayU and the simulated
    # provider, our own receipt (PayU's txnid, "sw" + 20 hex, new for every
    # attempt); for Razorpay, the order it opened. Unique, so a reply or a
    # webhook names exactly one attempt. Empty for a payment recorded by hand.
    provider_order_id: Mapped[str | None] = mapped_column(
        String(64), nullable=True, unique=True, index=True
    )
    # The provider's id for the money itself: PayU's mihpayid, Razorpay's pay_.
    provider_payment_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # upi / card / netbanking ..., as the provider reports it. Never a card number.
    method: Mapped[str] = mapped_column(String(32), default="")
    failure_reason: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )


class PaymentRecord(Base):
    """
    The record of money received for an order: written once, in the same
    transaction that marks the payment succeeded, and never changed after.

    Everything about the payment is copied in, so it reads on its own without
    the order: who paid (name, phone, email), where the plants go, what was
    bought at what price, how much was paid, PayU's ids and the bank's
    reference, the method, when, and how it was confirmed. `provider_payload` is
    the provider's own message, without any card field.

    The database refuses any change to the money, the ids or the times, and any
    delete (RECORD_GUARDS). The only change allowed is the one the law asks for:
    when the customer deletes their account, the phone, email, door, landmark and
    note are blanked (orders/records.py), as they are on the order.
    """

    __tablename__ = "payment_records"
    __table_args__ = (
        CheckConstraint("amount_minor > 0", name="ck_payment_records_amount_positive"),
        CheckConstraint(
            "order_total_minor = subtotal_minor + delivery_fee_minor",
            name="ck_payment_records_total_adds_up",
        ),
        CheckConstraint(
            _one_of("confirmed_via", CONFIRMED_VIA), name="ck_payment_records_confirmed_via"
        ),
        # The order's payments, oldest first; the dashboard's newest first.
        Index("ix_payment_records_paid_at", "paid_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # One record per payment, ever. RESTRICT: an order or attempt with money
    # recorded against it can't be deleted out from under the books.
    payment_id: Mapped[int] = mapped_column(
        ForeignKey("payments.id", ondelete="RESTRICT"), unique=True
    )
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="RESTRICT"), index=True
    )
    order_number: Mapped[str] = mapped_column(String(20))
    # The account that paid, as a plain number: kept even after the account
    # itself is deleted (no foreign key, so nothing cascades into the books).
    customer_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # The money.
    amount_minor: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3))
    # What the provider says it took from the customer, fees included, when it says.
    provider_debited_minor: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # What the order was for, as it stood when paid.
    subtotal_minor: Mapped[int] = mapped_column(Integer)
    delivery_fee_minor: Mapped[int] = mapped_column(Integer)
    order_total_minor: Mapped[int] = mapped_column(Integer)
    item_count: Mapped[int] = mapped_column(Integer)
    # [{plant_name, variant_label, sku, unit_price_minor, quantity, line_total_minor}]
    items: Mapped[list[dict[str, Any]]] = mapped_column(JSON)

    # How it was paid. simulated / payu / razorpay / manual
    provider: Mapped[str] = mapped_column(String(20))
    # PayU's txnid (our receipt) and its mihpayid; Razorpay's order and pay_ ids.
    provider_txn_id: Mapped[str] = mapped_column(String(64), default="")
    provider_payment_id: Mapped[str] = mapped_column(String(64), default="")
    # The bank's own reference for the transfer (UTR / RRN): what a customer's
    # bank statement shows, and what PayU support asks for.
    bank_ref: Mapped[str] = mapped_column(String(64), default="")
    # UPI / CC / DC / NB ..., the bank or app code, the network (VISA, RUPAY),
    # the issuing bank and PayU's gateway. Never a card number.
    method: Mapped[str] = mapped_column(String(32), default="")
    bank_code: Mapped[str] = mapped_column(String(32), default="")
    card_network: Mapped[str] = mapped_column(String(32), default="")
    issuing_bank: Mapped[str] = mapped_column(String(64), default="")
    gateway: Mapped[str] = mapped_column(String(32), default="")
    # The time the provider gives for the payment, exactly as it gives it
    # (PayU's "addedon", IST, no zone). Ours is paid_at.
    provider_time: Mapped[str] = mapped_column(String(32), default="")

    # Who paid, as the order says.
    customer_name: Mapped[str] = mapped_column(String(120))
    customer_phone: Mapped[str] = mapped_column(String(16))
    customer_email: Mapped[str | None] = mapped_column(String(254), nullable=True)
    # Where the plants go.
    recipient_name: Mapped[str] = mapped_column(String(120))
    recipient_phone: Mapped[str] = mapped_column(String(16))
    line1: Mapped[str] = mapped_column(String(200))
    line2: Mapped[str] = mapped_column(String(200), default="")
    landmark: Mapped[str] = mapped_column(String(120), default="")
    city: Mapped[str] = mapped_column(String(100))
    district: Mapped[str] = mapped_column(String(100), default="")
    state: Mapped[str] = mapped_column(String(100))
    pincode: Mapped[str] = mapped_column(String(6))
    country: Mapped[str] = mapped_column(String(2))
    customer_note: Mapped[str] = mapped_column(String(500), default="")

    # The moment we knew it was paid, in UTC, and how we came to know.
    paid_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    confirmed_via: Mapped[str] = mapped_column(String(20))
    # What the order was when the money arrived: placed by it, or already
    # cancelled or paid (then a refund is due; see `refund_due`).
    order_status_before: Mapped[str] = mapped_column(String(20))
    refund_due: Mapped[bool] = mapped_column(Boolean, default=False)
    provider_payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


# Columns of a payment record that never change once written. The personal ones
# (phone, email, door, landmark, note) are left out on purpose: account deletion
# blanks them, as it does on the order.
FROZEN_RECORD_COLUMNS = (
    "payment_id",
    "order_id",
    "order_number",
    "customer_user_id",
    "amount_minor",
    "currency",
    "provider_debited_minor",
    "subtotal_minor",
    "delivery_fee_minor",
    "order_total_minor",
    "item_count",
    "items",
    "provider",
    "provider_txn_id",
    "provider_payment_id",
    "bank_ref",
    "method",
    "bank_code",
    "card_network",
    "issuing_bank",
    "gateway",
    "provider_time",
    "customer_name",
    "recipient_name",
    "city",
    "state",
    "pincode",
    "country",
    "paid_at",
    "confirmed_via",
    "order_status_before",
    "refund_due",
    "provider_payload",
    "created_at",
)
RECORD_CHANGE_REFUSED = "payment records are never changed or deleted"


def record_guard_sql(dialect: str) -> list[str]:
    """
    The triggers that keep payment records as written, for SQLite or Postgres.
    Used by the model (create_all, the tests) and by migration 0011 alike.
    """
    frozen = ", ".join(FROZEN_RECORD_COLUMNS)
    if dialect == "sqlite":
        return [
            f"CREATE TRIGGER trg_payment_records_no_update BEFORE UPDATE OF {frozen} "
            f"ON payment_records BEGIN SELECT RAISE(ABORT, '{RECORD_CHANGE_REFUSED}'); END",
            "CREATE TRIGGER trg_payment_records_no_delete BEFORE DELETE ON payment_records "
            f"BEGIN SELECT RAISE(ABORT, '{RECORD_CHANGE_REFUSED}'); END",
        ]
    if dialect == "postgresql":
        changed = " OR ".join(
            f"NEW.{column}::text IS DISTINCT FROM OLD.{column}::text"
            for column in FROZEN_RECORD_COLUMNS
        )
        return [
            # DELETE is checked on its own: a delete has no NEW row to compare.
            "CREATE OR REPLACE FUNCTION payment_records_guard() RETURNS trigger AS $$ "
            "BEGIN "
            "IF TG_OP = 'DELETE' THEN "
            f"RAISE EXCEPTION '{RECORD_CHANGE_REFUSED}'; "
            "END IF; "
            f"IF {changed} THEN "
            f"RAISE EXCEPTION '{RECORD_CHANGE_REFUSED}'; "
            "END IF; "
            "RETURN NEW; "
            "END; $$ LANGUAGE plpgsql",
            "CREATE TRIGGER trg_payment_records_guard BEFORE UPDATE OR DELETE "
            "ON payment_records FOR EACH ROW EXECUTE FUNCTION payment_records_guard()",
        ]
    return []


for _dialect in ("sqlite", "postgresql"):
    for _statement in record_guard_sql(_dialect):
        event.listen(
            PaymentRecord.__table__,
            "after_create",
            DDL(_statement).execute_if(dialect=_dialect),
        )


class AfterPaymentTask(Base):
    """
    One thing to do because a payment arrived: the after-payment trigger.

    Written in the same transaction as the payment, so it can't be lost: if the
    server stops a moment later, the task is still there and runs next time.
    Each task runs until it succeeds, with a growing wait between tries, up to
    MAX_ATTEMPTS (services/orders/after_payment.py); then it stays "failed" for
    the dashboard. One task per payment per action, so nothing runs twice.

    `trigger` says what happened: order_paid (the payment placed the order),
    paid_after_cancel and paid_twice (a refund is due), paid_by_hand (the shop
    recorded money it collected). `action` is what to do about it.
    """

    __tablename__ = "after_payment_tasks"
    __table_args__ = (
        UniqueConstraint("payment_id", "action", name="uq_after_payment_tasks_payment_action"),
        CheckConstraint(_one_of("status", TASK_STATUSES), name="ck_after_payment_tasks_status"),
        # The runner's question: what is pending and due now.
        Index("ix_after_payment_tasks_status_run_after", "status", "run_after"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), index=True
    )
    payment_id: Mapped[int] = mapped_column(ForeignKey("payments.id", ondelete="CASCADE"))
    trigger: Mapped[str] = mapped_column(String(40))
    action: Mapped[str] = mapped_column(String(60))
    # pending / done / failed
    status: Mapped[str] = mapped_column(String(10), default="pending")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    # Not before this moment: now for a new task, later after a failed try, and
    # a short lease while one runner has it, so two runners never both run it.
    run_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    last_error: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PaymentEvent(Base):
    """
    A provider's message we have believed: a webhook (kept by its event id, so a
    second delivery of the same notice does nothing), PayU sending the browser
    back, or PayU's answer when we asked it. Written, signature checked first,
    before it changes a payment.
    """

    __tablename__ = "payment_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    provider: Mapped[str] = mapped_column(String(20))
    event_id: Mapped[str] = mapped_column(String(120), unique=True)
    type: Mapped[str] = mapped_column(String(64))
    # The notice as received, without any card field.
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    processed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class OrderNumberCounter(Base):
    """The last order number given out on one IST day (YYMMDD)."""

    __tablename__ = "order_number_counters"

    day: Mapped[str] = mapped_column(String(6), primary_key=True)
    last: Mapped[int] = mapped_column(Integer)


# Who gave the money back. The shop does it in the provider's own dashboard
# today, so "manual" is the only one; a provider-API refund would add its name.
REFUND_METHODS = ("manual",)


class Refund(Base):
    """
    Money given back, written down once it has been.

    The shop refunds in PayU's own dashboard — nothing here moves money. This is
    the record that it happened, so a refund that is due stops being due
    (services/orders/views.refunds_due) and the books say who did it and when.

    Kept apart from `payment_records` on purpose. A record states what was true
    when the money arrived and is frozen by triggers; a refund is a later, separate
    fact. One payment may be refunded in parts, so there can be several rows.

    `reference` is the provider's own id for the refund (PayU's request id, or the
    UTR the bank gives), which is what ties this row to the money that moved. It
    is required: a refund nobody can trace is not a record of anything.
    """

    __tablename__ = "refunds"
    __table_args__ = (
        CheckConstraint("amount_minor > 0", name="ck_refunds_amount_positive"),
        CheckConstraint(_one_of("method", REFUND_METHODS), name="ck_refunds_method"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), index=True
    )
    # The attempt the money came in on. SET NULL rather than CASCADE: the refund
    # happened whatever becomes of the attempt row.
    payment_id: Mapped[int | None] = mapped_column(
        ForeignKey("payments.id", ondelete="SET NULL"), nullable=True
    )
    amount_minor: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    method: Mapped[str] = mapped_column(String(20), default="manual")
    # PayU's refund id, or the bank's UTR. Unique per order, so the same refund
    # keyed in twice is refused rather than counted twice.
    reference: Mapped[str] = mapped_column(String(120))
    note: Mapped[str] = mapped_column(String(500), default="")
    # "admin": the shop. Kept so the books say who, as order_events does.
    actor: Mapped[str] = mapped_column(String(20), default="admin")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


Index("ix_refunds_order_reference", Refund.order_id, Refund.reference, unique=True)
