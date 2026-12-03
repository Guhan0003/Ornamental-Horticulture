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
    # From its payment record, once the money arrived; None before.
    paid_at: datetime | None = None
    bank_ref: str | None = None
    confirmed_via: str | None = None
    refund_due: bool = False


class AdminPaymentRecord(BaseModel):
    """
    One payment record, exactly as written when the money arrived: who paid,
    where it goes, what for, how much, and the provider's and bank's ids.
    """

    id: int
    order_number: str
    order_id: str
    customer_user_id: int | None
    amount_minor: int
    currency: str
    provider_debited_minor: int | None
    subtotal_minor: int
    delivery_fee_minor: int
    order_total_minor: int
    item_count: int
    items: list[dict]
    provider: str
    provider_txn_id: str
    provider_payment_id: str
    bank_ref: str
    method: str
    bank_code: str
    card_network: str
    issuing_bank: str
    gateway: str
    provider_time: str
    customer_name: str
    customer_phone: str
    customer_email: str | None
    recipient_name: str
    recipient_phone: str
    line1: str
    line2: str
    landmark: str
    city: str
    district: str
    state: str
    pincode: str
    country: str
    customer_note: str
    paid_at: datetime
    confirmed_via: str
    order_status_before: str
    refund_due: bool
    provider_payload: dict


class AdminAfterPaymentTask(BaseModel):
    """One after-payment task: what it is for, and how it went."""

    id: int
    order_number: str
    order_id: str
    trigger: str
    action: str
    status: str
    attempts: int
    run_after: datetime
    last_error: str
    created_at: datetime
    done_at: datetime | None


class RazorpayConfirm(BaseModel):
    """The three values Razorpay's checkout.js hands the browser."""

    razorpay_order_id: str = Field(min_length=1, max_length=64)
    razorpay_payment_id: str = Field(min_length=1, max_length=64)
    razorpay_signature: str = Field(min_length=1, max_length=128)
