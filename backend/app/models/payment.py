"""
A payment taken for a cart, before orders exist.

`order_id` is empty on purpose: the orders table is a later module, and a
payment has to be recordable without it. The receipt is ours (and, for PayU,
the txnid). The provider's own ids are stored beside it once we have them.
Money is integer paise, the same as everywhere else.

A webhook is written to `payment_events` before it changes a payment, and the
event id is unique so a second delivery of the same notice does nothing.
"""

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Payment(Base):
    """One attempt to take money for a cart. `status` is created, captured or failed."""

    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(primary_key=True)
    # The customer who started it. The row stays if the account is later
    # anonymised; the users row itself is not deleted.
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    # Filled in when orders exist. Nullable until then, and not a foreign key:
    # there is no orders table to point at.
    order_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    provider: Mapped[str] = mapped_column(String(20))
    # Ours. Unique, and for PayU it is the txnid the form is posted with.
    receipt: Mapped[str] = mapped_column(String(40), unique=True)
    amount_minor: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3))
    # created / captured / failed
    status: Mapped[str] = mapped_column(String(20))
    # Razorpay's order id. For PayU, the same value as receipt. Indexed because
    # a webhook names the order, not our receipt.
    provider_order_id: Mapped[str] = mapped_column(String(64), default="", index=True)
    # Razorpay's pay_ id, or PayU's mihpayid. Empty until they tell us one.
    provider_payment_id: Mapped[str] = mapped_column(String(64), default="")
    method: Mapped[str] = mapped_column(String(32), default="")
    error_code: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )


class PaymentEvent(Base):
    """A webhook we have already accepted. The same event id is not processed twice."""

    __tablename__ = "payment_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    provider: Mapped[str] = mapped_column(String(20))
    event_id: Mapped[str] = mapped_column(String(120), unique=True)
    type: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    processed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
