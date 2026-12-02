"""What a payment looks like on the way out. No salt, no key secret, no card."""

from datetime import datetime

from pydantic import BaseModel, Field


class PaymentConfig(BaseModel):
    """The public switch the cart reads. No keys."""

    checkout_enabled: bool
    provider: str


class AdminPaymentRead(BaseModel):
    """One payment attempt in the dashboard's list, with the order it is for."""

    order_number: str
    order_id: str
    provider: str
    amount_minor: int
    currency: str
    status: str
    method: str
    # Ours: PayU's txnid. Empty for a payment the shop recorded by hand.
    receipt: str | None
    # PayU's mihpayid, the id to search for in PayU's dashboard.
    provider_payment_id: str | None
    failure_reason: str
    created_at: datetime
    updated_at: datetime


class RazorpayConfirm(BaseModel):
    """The three values Razorpay's checkout.js hands the browser."""

    razorpay_order_id: str = Field(min_length=1, max_length=64)
    razorpay_payment_id: str = Field(min_length=1, max_length=64)
    razorpay_signature: str = Field(min_length=1, max_length=128)
