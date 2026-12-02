from fastapi import APIRouter

from app.api.v1.endpoints import (
    account,
    auth,
    media,
    payment_admin,
    plant_variants,
    plants,
    settings,
    views,
)
from app.core.config import settings as app_settings


def build_api_router() -> APIRouter:
    """Every API route, built afresh for each app create_app() makes."""
    api_router = APIRouter()

    # Public reads, admin writes.
    api_router.include_router(plants.router, prefix="/plants", tags=["plants"])
    api_router.include_router(settings.router, prefix="/settings", tags=["settings"])

    # Admin — behind the login.
    api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
    api_router.include_router(media.router, prefix="/media", tags=["media"])
    api_router.include_router(views.router, prefix="/views", tags=["views"])

    # Customers.
    api_router.include_router(account.router, prefix="/account")
    # Always on, and it carries no keys: the cart reads it to decide between
    # WhatsApp and a pay button. The routes that actually take money are not
    # registered unless checkout is on, so a deployed shop keeps WhatsApp
    # until the owner sets CHECKOUT_ENABLED.
    api_router.include_router(payment_admin.public_router, prefix="/payments", tags=["payments"])
    api_router.include_router(
        payment_admin.admin_router, prefix="/admin/payments", tags=["admin: payments"]
    )
    if app_settings.CHECKOUT_ENABLED:
        from app.api.v1.endpoints.account.payments import router as payment_router

        api_router.include_router(
            payment_router, prefix="/account/payments", tags=["account: payments"]
        )
    # A plant's sizes: read by the cart, set from the dashboard.
    api_router.include_router(
        plant_variants.router, prefix="/plants", tags=["plants: sizes"]
    )

    return api_router


# Kept for anything that imports the router directly.
api_router = build_api_router()
