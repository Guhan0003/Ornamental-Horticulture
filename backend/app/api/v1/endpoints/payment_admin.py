"""
The public payment switch, and the admin's read-only list.

The switch is always available, including while checkout is off, so the cart
can keep its WhatsApp button without guessing. It names the provider and
nothing else: the keys stay on the server.

The list is behind the same admin login as the rest of the dashboard. It does
not capture, refund or retry anything.
"""

from fastapi import APIRouter, Query

from app.api.deps import CurrentUser, DbSession
from app.core.config import settings
from app.schemas.payment import PaymentConfig, PaymentRead
from app.services import payments

public_router = APIRouter()
admin_router = APIRouter()


@public_router.get("/config", response_model=PaymentConfig)
def payment_config():
    """Which provider the shop is using, if it is taking payment at all."""
    return PaymentConfig(
        checkout_enabled=settings.CHECKOUT_ENABLED,
        provider=settings.PAYMENT_PROVIDER,
    )


@admin_router.get("", response_model=list[PaymentRead])
def list_payments(
    db: DbSession,
    _: CurrentUser,
    limit: int = Query(default=50, ge=1, le=100),
):
    """The latest payments: receipt, amount, status, provider and time."""
    return payments.list_for_admin(db, limit)
