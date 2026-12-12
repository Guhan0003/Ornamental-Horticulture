"""
Checkout and orders, as the API takes and returns them. Field names are the
column names in app/models/order.py. Money is always paise, as integers.
"""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.cart import ProblemCode
from app.services.cart import MAX_QTY
from app.schemas.common import Text

OrderStatus = Literal[
    "awaiting_payment", "placed", "confirmed", "packed", "shipped", "delivered", "cancelled"
]
PaymentStatus = Literal["due", "pending", "paid", "failed", "refunded"]
# The shop's stages on the Orders screen (services/orders/views.py STAGES):
# Paid, Noted, At nursery ("nursery"), Out from nursery ("out"), Delivered.
Stage = Literal["awaiting", "paid", "noted", "nursery", "out", "delivered", "cancelled"]
# The status the Orders screen's one button sends.
ShopNext = Literal["confirmed", "packed", "shipped", "delivered"]
# The status the Orders screen's "back one step" sends.
ShopBack = Literal["placed", "confirmed", "packed", "shipped"]
# What stands between the customer and placing the order.
Blocker = Literal["name_required", "phone_required", "email_required", "address_required", "cart_empty", "cart_problems"]


# ---------------------------------------------------------------- checkout


class BuyNow(BaseModel):
    """"Buy now" on a plant's page: this one plant, instead of the cart."""

    model_config = ConfigDict(extra="forbid")

    slug: str = Field(min_length=1, max_length=160)
    # The size chosen; the plant's default size when left out.
    variant_id: int | None = None
    quantity: int = Field(default=1, ge=1, le=MAX_QTY)


class CheckoutPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Their default address when left out.
    address_id: int | None = None
    # One plant from its page, instead of the cart.
    buy_now: BuyNow | None = None


class PreviewProblem(BaseModel):
    code: ProblemCode
    message: str
    # For limited_stock: how many the shop has.
    available: int | None = None


class PreviewLine(BaseModel):
    variant_id: int
    plant_slug: str
    plant_name: str
    variant_label: str
    image_url: str
    # Null: price on request, which can't be ordered here.
    unit_price_minor: int | None
    original_price_minor: int | None
    quantity: int
    line_total_minor: int | None
    # The first thing wrong with the line, or null when it can be ordered.
    problem: PreviewProblem | None


class CheckoutPreview(BaseModel):
    lines: list[PreviewLine]
    item_count: int
    subtotal_minor: int
    delivery_fee_minor: int
    total_minor: int
    currency: str
    payment_mode: str
    # The contact the checkout asks to prove: "phone", or "email" for now.
    contact_channel: Literal["phone", "email"] = "phone"
    # The address the preview used: the one asked for, or their default.
    address_id: int | None
    blockers: list[Blocker]
    ready: bool


class OrderCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    address_id: int
    # The total on the review screen. A different total today is a 409 price_changed.
    expected_total_minor: int = Field(ge=0)
    # One per checkout attempt (a UUID). Sent again, the same order comes back.
    idempotency_key: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    note: Text(500) = ""
    # One plant from its page, instead of the cart, which is then left as it was.
    buy_now: BuyNow | None = None


# ---------------------------------------------------------------- an order


class OrderItemRead(BaseModel):
    plant_slug: str
    plant_name: str
    scientific_name: str
    variant_label: str
    sku: str | None
    image_url: str
    unit_price_minor: int
    original_price_minor: int | None
    quantity: int
    line_total_minor: int


class OrderFields(BaseModel):
    public_id: str
    number: str
    status: OrderStatus
    payment_status: PaymentStatus
    payment_provider: str
    channel: str
    currency: str
    item_count: int
    subtotal_minor: int
    delivery_fee_minor: int
    total_minor: int
    contact_name: str
    contact_phone: str
    contact_email: str | None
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
    latitude: float | None
    longitude: float | None
    customer_note: str
    placed_at: datetime
    paid_at: datetime | None
    confirmed_at: datetime | None
    packed_at: datetime | None
    shipped_at: datetime | None
    delivered_at: datetime | None
    cancelled_at: datetime | None
    cancel_reason: str
    cancelled_by: str | None
    # While awaiting payment: when it is cancelled if still unpaid.
    pay_by: datetime | None
    items: list[OrderItemRead]


class CustomerEvent(BaseModel):
    status: OrderStatus
    payment_status: PaymentStatus | None
    note: str
    at: datetime


class OrderRead(OrderFields):
    events: list[CustomerEvent]
    can_cancel: bool
    can_pay: bool
    # The invoice can be downloaded: paid, and not cancelled.
    can_invoice: bool


class OrderSummary(BaseModel):
    public_id: str
    number: str
    status: OrderStatus
    payment_status: PaymentStatus
    placed_at: datetime
    item_count: int
    total_minor: int
    currency: str
    first_item_name: str
    first_item_image_url: str
    # Lines after the first.
    more_count: int
    can_pay: bool


class OrderList(BaseModel):
    items: list[OrderSummary]
    next_cursor: str | None


# ---------------------------------------------------------------- paying and cancelling


class PaymentStart(BaseModel):
    mode: str
    # The attempt's id: PayU's txnid, or Razorpay's order. The test page sends it back.
    payment_id: str
    amount_minor: int
    currency: str
    # PayU: the address the browser posts to, and the signed fields it posts.
    action: str | None = None
    fields: dict[str, str] | None = None
    # Razorpay: the public key id and the order checkout.js pays against.
    key_id: str | None = None
    order_id: str | None = None


class PaymentSimulate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    payment_id: str = Field(max_length=64)
    outcome: Literal["success", "failure"]


class OrderCancel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Text(500) = ""


# ---------------------------------------------------------------- the dashboard


class AdminEvent(BaseModel):
    from_status: str | None
    to_status: OrderStatus
    payment_status: PaymentStatus | None
    actor: str
    note: str
    at: datetime


class PaymentRead(BaseModel):
    provider: str
    amount_minor: int
    currency: str
    status: str
    provider_order_id: str | None
    provider_payment_id: str | None
    method: str
    failure_reason: str
    created_at: datetime
    updated_at: datetime
    # From the payment's record, once money arrived; null before.
    bank_ref: str | None
    confirmed_via: str | None
    paid_at: datetime | None
    refund_due: bool


class BoardFields(BaseModel):
    """What the Orders screen needs beside the order itself."""

    stage: Stage
    # The status the one button moves it to; null for no button (awaiting
    # payment, cancelled, delivered).
    shop_next: ShopNext | None
    # The status one step back, to undo a press; null when there is none (paid,
    # awaiting payment, cancelled).
    shop_back: ShopBack | None
    # Cancelled after it was paid, or money arrived that has to go back.
    refund_due: bool
    paid_at: datetime | None


class RefundRead(BaseModel):
    """One refund the shop has recorded. Money it moved itself, written down."""

    amount_minor: int
    currency: str
    # PayU's refund id, or the bank's UTR: what ties this to the money.
    reference: str
    note: str
    actor: str
    at: datetime


class RefundCreate(BaseModel):
    """A refund the shop has already made, being written down."""

    model_config = ConfigDict(extra="forbid")

    # Paise, as everywhere else. Above zero, and the service refuses more than
    # is left to refund on the order.
    amount_minor: int = Field(gt=0)
    # Required: a refund nobody can trace is not a record of anything.
    reference: str = Field(min_length=1, max_length=120)
    note: Text(500) = ""


class AdminOrderRead(OrderFields, BoardFields):
    account_deleted: bool
    events: list[AdminEvent]
    payments: list[PaymentRead]
    refunds: list[RefundRead]
    # What arrived, and what has gone back. Paise.
    paid_minor: int
    refunded_minor: int
    # The next forward step, the one button to make prominent; null when none.
    next_status: OrderStatus | None
    can_cancel: bool
    can_mark_paid: bool
    can_invoice: bool
    can_refund: bool


class OrderLine(BaseModel):
    plant_name: str
    variant_label: str
    image_url: str
    quantity: int


class AdminOrderSummary(OrderSummary, BoardFields):
    contact_name: str
    contact_phone: str
    city: str
    state: str
    pincode: str
    payment_provider: str
    # Every line of the order, for the card.
    lines: list[OrderLine]


class PickItem(BaseModel):
    plant_name: str
    variant_label: str
    image_url: str
    # How many to pack, across every order.
    quantity: int
    # How many orders want it.
    orders: int


class PickList(BaseModel):
    """Every plant still to get ready: paid, not yet sent to the hub."""

    items: list[PickItem]
    total_plants: int
    total_orders: int


class OrderDay(BaseModel):
    # A day in India.
    day: date
    # Orders on the board that day.
    count: int


class AdminOrderList(BaseModel):
    items: list[AdminOrderSummary]
    next_cursor: str | None


class StatusChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    to: OrderStatus
    # The status the shop's screen showed when the button was pressed. When it is
    # sent and the order has moved since (another phone, another tab), the move is
    # refused (409 order_moved) rather than made from a status nobody saw.
    from_status: OrderStatus | None = None
    note: Text(500) = ""
    # Required to cancel; `note` is used when this is left out.
    reason: Text(500) = ""


class BulkMove(BaseModel):
    model_config = ConfigDict(extra="forbid")

    public_id: str = Field(min_length=1, max_length=64)
    # Where the screen showed it, and the next step from there.
    from_status: OrderStatus
    to: OrderStatus


class BulkStatusChange(BaseModel):
    """Several orders, each one step forward, from the Orders screen's Select."""

    model_config = ConfigDict(extra="forbid")

    moves: list[BulkMove] = Field(min_length=1, max_length=100)


class BulkRefusal(BaseModel):
    public_id: str
    number: str | None
    message: str


class BulkStatusResult(BaseModel):
    moved: list[str]
    refused: list[BulkRefusal]


class MarkPaid(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["paid"]
    note: Text(500) = ""


class OrderCounts(BaseModel):
    # Every status, zero included.
    counts: dict[str, int]
    total: int
    # Not cancelled, payment still to collect.
    payment_due: int
    # Placed, confirmed, packed or shipped, and not yet opened by the shop.
    unseen: int
    # Started today (in India) and still awaiting payment.
    awaiting_today: int
