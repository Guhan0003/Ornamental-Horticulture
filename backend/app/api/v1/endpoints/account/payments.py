"""
Taking payment for the signed-in customer's cart.

Registered only when CHECKOUT_ENABLED is on. While it is off these routes do
not exist, and the cart keeps sending the order on WhatsApp.

PayU's return and both webhooks are not signed in as the customer: PayU's
browser posts the form back, and the providers call the webhook themselves.
The signature is what makes those requests believable. A webhook for the
provider that is not selected is rejected.
"""

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import RedirectResponse

from app.api.deps import CurrentCustomer, DbSession
from app.api.v1.endpoints.account.private import PrivateRoute
from app.core.config import settings
from app.schemas.payment import PaymentRead, PaymentStart, RazorpayConfirm
from app.services import payments
from app.services.providers.payments import PaymentRejected

router = APIRouter(route_class=PrivateRoute)


def _selected(provider: str) -> None:
    if settings.PAYMENT_PROVIDER != provider:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="This payment provider is not the one the shop is using.",
        )


def _return_url(request: Request) -> str:
    base = str(request.base_url).rstrip("/")
    return f"{base}{settings.API_V1_PREFIX}/account/payments/payu/return"


@router.post("", response_model=PaymentStart, response_model_exclude_none=True)
def start_payment(request: Request, db: DbSession, user: CurrentCustomer):
    """
    Start a payment for the signed-in customer's cart. The total is read from
    the cart again here. Starting again while that payment is still open
    returns the same one.
    """
    return payments.start_for_cart(db, user, _return_url(request))


@router.get("/{receipt}", response_model=PaymentRead)
def read_payment(receipt: str, db: DbSession, user: CurrentCustomer):
    """This customer's payment, by the receipt we gave them."""
    return payments.read_for_customer(db, user, receipt)


@router.post("/payu/return", response_class=RedirectResponse)
async def payu_return(request: Request, db: DbSession):
    """
    Where PayU posts the browser when the customer finishes. The hash is
    checked before the payment is updated. The browser is then sent to the
    shop page for that receipt; the page reads the result from us, not from
    anything in this request's query string.
    """
    _selected("payu")
    form = await request.form()
    fields = {key: value for key, value in form.items() if isinstance(value, str)}
    receipt = fields.get("txnid", "")
    try:
        payment = payments.confirm_return(db, fields)
    except PaymentRejected:
        payment = None
        if receipt:
            # A bad hash is not a success, and it is not trusted far enough to
            # change the row: the receipt is in the form the browser holds, so
            # a stranger could post one.
            pass
    if payment is not None:
        receipt = payment.receipt
    return RedirectResponse(payments.shop_redirect(receipt), status_code=303)


@router.post("/payu/webhook")
async def payu_webhook(request: Request, db: DbSession):
    """PayU's server-to-server notice. The hash is inside the body."""
    _selected("payu")
    try:
        return payments.accept_webhook(db, body=await request.body(), signature="")
    except PaymentRejected as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from None


@router.post("/razorpay/confirm", response_model=PaymentRead)
def razorpay_confirm(data: RazorpayConfirm, db: DbSession, user: CurrentCustomer):
    """
    The browser's "paid" message from Razorpay checkout. Believed only when
    the signature matches. Confirming a payment that is already captured
    leaves it captured.
    """
    _selected("razorpay")
    try:
        return payments.confirm_razorpay(
            db,
            user,
            {
                "razorpay_order_id": data.razorpay_order_id,
                "razorpay_payment_id": data.razorpay_payment_id,
                "razorpay_signature": data.razorpay_signature,
            },
        )
    except PaymentRejected as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from None


@router.post("/razorpay/webhook")
async def razorpay_webhook(request: Request, db: DbSession):
    """
    Razorpay's webhook. The signature is over the raw body, so it is read
    before anything parses it.
    """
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
