"""
Payments, under /api/v1.

    GET  /payments/config            public: is ordering on, and through which provider
    POST /payments/payu/return       PayU posts the customer's browser back here
    POST /payments/payu/webhook      PayU's server-to-server notice
    POST /payments/razorpay/webhook  Razorpay's (built, unused)
    GET  /admin/payments             the dashboard's list of payment attempts

The return and the webhooks are not signed in as anyone: PayU's page posts the
browser back, and the providers call the webhooks themselves. The signature is
what makes them believable (app/services/orders/payments.py). Each answers only
for the provider the shop is using; any other is 404.

Starting a payment is the customer's, under /account/orders/{id}/pay.
"""

from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi.responses import RedirectResponse

from app.api.deps import CurrentUser, DbSession
from app.core.config import settings
from app.schemas.payment import AdminPaymentRead, PaymentConfig
from app.services.orders import payments
from app.services.providers.payments import PaymentRejected

public_router = APIRouter()
admin_router = APIRouter()


def _selected(provider: str) -> None:
    if settings.PAYMENT_PROVIDER != provider:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="This payment provider is not the one the shop is using.",
        )


def payu_return_url(request: Request) -> str:
    """Where PayU sends the browser back: PUBLIC_API_URL when set, else this request's own address."""
    base = (settings.PUBLIC_API_URL or str(request.base_url)).rstrip("/")
    return f"{base}{settings.API_V1_PREFIX}/payments/payu/return"


def _shop(path: str) -> str:
    return f"{settings.PUBLIC_SITE_URL.rstrip('/')}{path}"


@public_router.get("/config", response_model=PaymentConfig)
def payment_config():
    """Whether the shop takes orders here, and which provider pays for them. No keys."""
    return PaymentConfig(
        checkout_enabled=settings.CHECKOUT_ENABLED,
        provider=settings.PAYMENT_PROVIDER,
    )


@public_router.post("/payu/return", response_class=RedirectResponse)
async def payu_return(request: Request, db: DbSession):
    """
    Where PayU posts the browser when the customer finishes, paid or not. The
    hash is checked before anything changes. The browser is then sent to that
    order's page, which reads the outcome from us, never from this request.
    A reply that can't be believed, or names no attempt, goes to "Your orders".
    """
    _selected("payu")
    form = await request.form()
    fields = {key: value for key, value in form.items() if isinstance(value, str)}
    order = payments.confirm_return(db, fields)
    if order is None:
        # Not believed: still send them to their order if the txnid is one we
        # gave out, so they can see it is unpaid and try again.
        order = payments.order_for_receipt(db, fields.get("txnid", ""))
    if order is None:
        return RedirectResponse(_shop("/orders"), status_code=status.HTTP_303_SEE_OTHER)
    return RedirectResponse(
        _shop(f"/orders/{quote(order.public_id, safe='')}?from=payment"),
        status_code=status.HTTP_303_SEE_OTHER,
    )


@public_router.post("/payu/webhook")
async def payu_webhook(request: Request, db: DbSession):
    """PayU's server-to-server notice. The hash is inside the body."""
    _selected("payu")
    try:
        return payments.accept_webhook(db, body=await request.body(), signature="")
    except PaymentRejected as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from None


@public_router.post("/razorpay/webhook")
async def razorpay_webhook(request: Request, db: DbSession):
    """Razorpay's webhook. The signature is over the raw body, so it is read first."""
    _selected("razorpay")
    try:
        return payments.accept_webhook(
            db,
            body=await request.body(),
            signature=request.headers.get("x-razorpay-signature", ""),
            header_event_id=request.headers.get("x-razorpay-event-id", ""),
        )
    except PaymentRejected as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from None


@admin_router.get("", response_model=list[AdminPaymentRead])
def list_payments(
    db: DbSession,
    _: CurrentUser,
    limit: int = Query(default=50, ge=1, le=100),
):
    """The latest payment attempts: order, amount, status, method, PayU's ids. Read only."""
    return payments.list_recent(db, limit)
