"""
Payments, under /api/v1.

    GET  /payments/config            public: is ordering on, and through which provider
    POST /payments/payu/return       PayU posts the customer's browser back here
    POST /payments/payu/webhook      PayU's server-to-server notice
    POST /payments/razorpay/webhook  Razorpay's (built, unused)
    GET  /admin/payments             the dashboard's list of payment attempts
    GET  /admin/payments/records     the payment records, each as written when the money arrived
    GET  /admin/payments/tasks       the after-payment tasks (?status=failed for the stuck ones)
    POST /admin/payments/tasks/{id}/retry   start a failed task over

The return and the webhooks are not signed in as anyone: PayU's page posts the
browser back, and the providers call the webhooks themselves. The signature is
what makes them believable (app/services/orders/payments.py). Each answers only
for the provider the shop is using; any other is 404.

Starting a payment is the customer's, under /account/orders/{id}/pay.
"""

import logging
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi.responses import RedirectResponse
from starlette.concurrency import run_in_threadpool

from app.api.deps import CurrentUser, DbSession
from app.core.config import settings
from app.schemas.payment import (
    AdminAfterPaymentTask,
    AdminPaymentRead,
    AdminPaymentRecord,
    PaymentConfig,
)
from app.services.orders import after_payment, payments
from app.services.providers.payments import PaymentRejected

logger = logging.getLogger("stomatalworld.payments")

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
    # The work below is blocking (the database, asking PayU, the email), so it
    # runs off the event loop and other requests aren't held up meanwhile.
    try:
        order = await run_in_threadpool(payments.confirm_return, db, fields)
    except Exception:  # noqa: BLE001 - the customer must get back to the shop, whatever broke
        # Their money is not lost: the order page asks PayU again, and so does
        # the webhook. An error page here would leave them on the API's address.
        db.rollback()
        logger.exception("A PayU return could not be applied")
        order = None
    if order is None:
        # Not believed (or not applied): still send them to their order if the
        # txnid is one we gave out, so they can see where it stands.
        try:
            order = await run_in_threadpool(payments.order_for_receipt, db, fields.get("txnid", ""))
        except Exception:  # noqa: BLE001
            db.rollback()
            logger.exception("A PayU return's order could not be looked up")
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
        body = await request.body()
        return await run_in_threadpool(payments.accept_webhook, db, body=body, signature="")
    except PaymentRejected as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from None


@public_router.post("/razorpay/webhook")
async def razorpay_webhook(request: Request, db: DbSession):
    """Razorpay's webhook. The signature is over the raw body, so it is read first."""
    _selected("razorpay")
    try:
        body = await request.body()
        return await run_in_threadpool(
            payments.accept_webhook,
            db,
            body=body,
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


@admin_router.get("/records", response_model=list[AdminPaymentRecord])
def list_payment_records(
    db: DbSession,
    _: CurrentUser,
    limit: int = Query(default=50, ge=1, le=200),
):
    """Payment records, newest first, each exactly as written when the money arrived."""
    return payments.list_records(db, limit)


@admin_router.get("/tasks", response_model=list[AdminAfterPaymentTask])
def list_after_payment_tasks(
    db: DbSession,
    _: CurrentUser,
    task_status: str | None = Query(default=None, alias="status", pattern="^(pending|done|failed)$"),
    limit: int = Query(default=50, ge=1, le=200),
):
    """What each payment set off, and how it went. ?status=failed for the stuck ones."""
    return after_payment.list_tasks(db, task_status, limit)


@admin_router.post("/tasks/{task_id}/retry", status_code=status.HTTP_204_NO_CONTENT)
def retry_after_payment_task(task_id: int, db: DbSession, _: CurrentUser):
    """Start a failed task over, and run it now. 404 when no failed task has that id."""
    if not after_payment.retry(db, task_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No failed task with that id")
