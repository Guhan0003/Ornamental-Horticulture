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
"""

import secrets
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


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


class PaymentEvent(Base):
    """
    A provider's webhook we have accepted. Written, signature checked first,
    before it changes a payment; the event id is unique, so a second delivery of
    the same notice does nothing.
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
