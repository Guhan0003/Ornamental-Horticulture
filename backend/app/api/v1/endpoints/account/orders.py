"""
Checkout and the customer's orders, under /api/v1/account.

    POST /checkout/preview                 what the review page shows
    POST /orders                           place it (201; 200 for the same attempt again)
    GET  /orders                           theirs, newest first
    GET  /orders/{public_id}               one, with its timeline
    POST /orders/{public_id}/pay           start paying (simulated now, Razorpay in M5)
    POST /orders/{public_id}/pay/simulate  the test payment page's buttons
    POST /orders/{public_id}/cancel

The rules are in app/services/orders/.
"""

from fastapi import APIRouter, Query, Response, status

from app.api.deps import CurrentCustomer, DbSession
from app.api.v1.endpoints.account.private import PrivateRoute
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
from app.services.orders import cancelling, checkout, payments, queries, views

checkout_router = APIRouter(route_class=PrivateRoute)
router = APIRouter(route_class=PrivateRoute)


@checkout_router.post("/preview", response_model=CheckoutPreview)
def preview_checkout(db: DbSession, user: CurrentCustomer, data: CheckoutPreviewRequest | None = None):
    """
    The cart at today's prices with anything wrong with each line, the totals,
    how payment works (`payment_mode`), and `blockers`: what still stands in the
    way. `ready` is true when nothing does. `address_id` defaults to their
    default address; another customer's is 404.
    """
    return checkout.preview(db, user, data.address_id if data else None)


@router.post("", response_model=OrderRead, status_code=status.HTTP_201_CREATED)
def place_order(data: OrderCreate, response: Response, db: DbSession, user: CurrentCustomer):
    """
    Place the order from their cart. 409s carry `{code, message}`:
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
    cancelling.expire_stale(db)
    return queries.own(db, user, public_id)


@router.get("/{public_id}", response_model=OrderRead)
def read_order(public_id: str, db: DbSession, user: CurrentCustomer):
    """One of their orders. Anyone else's is 404."""
    return views.for_customer(db, _own(db, user, public_id))


@router.post("/{public_id}/pay", response_model=PaymentStart)
def start_payment(public_id: str, db: DbSession, user: CurrentCustomer):
    """
    Open a payment for an order awaiting one (or hand back the one already open).
    409 payments_off when the shop takes no online payments; 409 nothing_to_pay
    when the order is not awaiting payment.
    """
    return payments.start(db, _own(db, user, public_id))


@router.post("/{public_id}/pay/simulate", response_model=OrderRead)
def simulate_payment(public_id: str, data: PaymentSimulate, db: DbSession, user: CurrentCustomer):
    """
    "Pay (test)" or "Fail (test)". 404 unless PAYMENT_PROVIDER is "simulated".
    Success places the order and marks it paid; failure leaves it awaiting
    payment with payment_status "failed", to try again.
    """
    order = payments.simulate(db, _own(db, user, public_id), data.payment_id, data.outcome)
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
