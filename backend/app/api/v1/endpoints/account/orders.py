"""
Checkout and the customer's orders, under /api/v1/account.

    POST /checkout/preview                 what the review page shows
    POST /orders                           place it (201; 200 for the same attempt again)
    GET  /orders                           theirs, newest first
    GET  /orders/{public_id}               one, with its timeline
    GET  /orders/{public_id}/invoice       its invoice, a PDF, once paid
    POST /orders/{public_id}/pay           start paying: PayU's signed form, or a test attempt
    POST /orders/{public_id}/pay/simulate  the test payment page's buttons (development)
    POST /orders/{public_id}/pay/razorpay  Razorpay's "paid" message (built, unused)
    POST /orders/{public_id}/cancel

PayU's reply comes back to /payments/payu/return (endpoints/payments.py).
The rules are in app/services/orders/.
"""

from fastapi import APIRouter, HTTPException, Query, Request, Response, status

from app.api.deps import CurrentCustomer, DbSession
from app.api.v1.endpoints.account.private import PrivateRoute
from app.api.v1.endpoints.payments import payu_return_url
from app.core.config import settings
from app.schemas.order import (
    CheckoutPreview,
    CheckoutPreviewRequest,
    OrderCancel,
    OrderCreate,
    OrderList,
    OrderRead,
    PaymentSimulate,
    PaymentStart,
)
from app.schemas.payment import RazorpayConfirm
from app.services.orders import cancelling, checkout, invoice, payments, queries, views

checkout_router = APIRouter(route_class=PrivateRoute)
router = APIRouter(route_class=PrivateRoute)


@checkout_router.post("/preview", response_model=CheckoutPreview)
def preview_checkout(db: DbSession, user: CurrentCustomer, data: CheckoutPreviewRequest | None = None):
    """
    The cart at today's prices with anything wrong with each line, the totals,
    how payment works (`payment_mode`), and `blockers`: what still stands in the
    way. `ready` is true when nothing does. `address_id` defaults to their
    default address; another customer's is 404. `buy_now` previews one plant
    instead of the cart (404 plant_unavailable when it has gone).
    """
    return checkout.preview(
        db, user, data.address_id if data else None, data.buy_now if data else None
    )


@router.post("", response_model=OrderRead, status_code=status.HTTP_201_CREATED)
def place_order(data: OrderCreate, response: Response, db: DbSession, user: CurrentCustomer):
    """
    Place the order from their cart, or with `buy_now` the one plant it names,
    leaving the cart as it was. 409s carry `{code, message}`:
    phone_required / not_ready_to_order, cart_empty, cart_problems (with `lines`),
    price_changed (with the fresh `preview`). The same `idempotency_key` again
    returns the order it made, with 200.
    """
    order, created = checkout.place(
        db,
        user,
        address_id=data.address_id,
        expected_total_minor=data.expected_total_minor,
        idempotency_key=data.idempotency_key,
        note=data.note,
        buy_now=data.buy_now,
    )
    if not created:
        response.status_code = status.HTTP_200_OK
    return views.for_customer(db, order)


@router.get("", response_model=OrderList)
def list_orders(
    db: DbSession,
    user: CurrentCustomer,
    cursor: str | None = None,
    limit: int = Query(default=queries.DEFAULT_LIMIT, ge=1, le=queries.MAX_LIMIT),
):
    """Their orders, newest first. Pass `next_cursor` back as `cursor` for more."""
    return queries.list_own(db, user, cursor, limit)


def _own(db, user, public_id: str):
    """
    One of their orders, up to date: if it is awaiting payment, PayU is asked
    first whether it was paid (the customer may have closed PayU's page before
    it sent them back), then orders that waited too long are cancelled.
    """
    payments.check_with_provider(db, queries.own(db, user, public_id))
    cancelling.expire_stale(db)
    return queries.own(db, user, public_id)


@router.get("/{public_id}", response_model=OrderRead)
def read_order(public_id: str, db: DbSession, user: CurrentCustomer):
    """One of their orders. Anyone else's is 404."""
    return views.for_customer(db, _own(db, user, public_id))


@router.get("/{public_id}/invoice", response_class=Response)
def download_invoice(public_id: str, db: DbSession, user: CurrentCustomer):
    """
    The invoice of one of their orders, as a PDF to keep. 409 invoice_not_ready
    until it is paid, and for a cancelled one. Anyone else's is 404.
    """
    return invoice.pdf_response(db, queries.own(db, user, public_id))


@router.post("/{public_id}/pay", response_model=PaymentStart, response_model_exclude_none=True)
def start_payment(public_id: str, request: Request, db: DbSession, user: CurrentCustomer):
    """
    Open a payment for an order awaiting one. For PayU: `action` and the signed
    `fields` the browser posts there. 409 payments_off when the shop takes no
    online payments; 409 nothing_to_pay when the order is not awaiting payment;
    502 provider_unavailable when the provider could not open one.
    """
    return payments.start(db, _own(db, user, public_id), return_url=payu_return_url(request))


@router.post("/{public_id}/pay/simulate", response_model=OrderRead)
def simulate_payment(public_id: str, data: PaymentSimulate, db: DbSession, user: CurrentCustomer):
    """
    "Pay (test)" or "Fail (test)". 404 unless PAYMENT_PROVIDER is "simulated".
    Success places the order and marks it paid; failure leaves it awaiting
    payment with payment_status "failed", to try again.
    """
    order = payments.simulate(db, _own(db, user, public_id), data.payment_id, data.outcome)
    return views.for_customer(db, order)


@router.post("/{public_id}/pay/razorpay", response_model=OrderRead)
def confirm_razorpay(public_id: str, data: RazorpayConfirm, db: DbSession, user: CurrentCustomer):
    """Razorpay checkout's "paid" message. 400 payment_unverified when the signature fails."""
    if settings.PAYMENT_PROVIDER != "razorpay":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")
    order = payments.confirm_razorpay(db, _own(db, user, public_id), data.model_dump())
    return views.for_customer(db, order)


@router.post("/{public_id}/cancel", response_model=OrderRead)
def cancel_order(
    public_id: str, db: DbSession, user: CurrentCustomer, data: OrderCancel | None = None
):
    """
    Cancel while awaiting payment, placed or confirmed, and not once paid.
    409 cannot_cancel otherwise.
    """
    order = cancelling.customer_cancel(db, _own(db, user, public_id), data.reason if data else "")
    return views.for_customer(db, order)
