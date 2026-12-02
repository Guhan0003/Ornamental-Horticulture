"""What a payment looks like on the way out. No salt, no key secret, no card."""

from datetime import datetime

from pydantic import BaseModel, Field


class PaymentRead(BaseModel):
    """A payment the customer, or the admin list, is allowed to see."""

    receipt: str
    amount_minor: int
    currency: str
    status: str
    provider: str
    created_at: datetime


class PaymentStart(PaymentRead):
    """
    What the browser needs next. PayU gets `action` and `fields`. Razorpay
    gets the public `key_id` and the order id. The other provider's fields
    are left out.
    """

    action: str | None = None
    fields: dict[str, str] | None = None
    key_id: str | None = None
    order_id: str | None = None


class RazorpayConfirm(BaseModel):
    """The three values Razorpay's checkout.js hands the browser."""

    razorpay_order_id: str = Field(min_length=1, max_length=64)
    razorpay_payment_id: str = Field(min_length=1, max_length=64)
    razorpay_signature: str = Field(min_length=1, max_length=128)


class PaymentConfig(BaseModel):
    """The public switch. No keys."""

    checkout_enabled: bool
    provider: str
