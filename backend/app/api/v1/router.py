from fastapi import APIRouter

from app.api.v1.endpoints import (
    account,
    auth,
    media,
    orders,
    payments,
    plant_variants,
    plants,
    review_files,
    reviews,
    settings,
    views,
)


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
    api_router.include_router(orders.router, prefix="/orders", tags=["orders"])
    api_router.include_router(reviews.router, prefix="/reviews", tags=["reviews"])

    # Customers.
    api_router.include_router(account.router, prefix="/account")
    # The cart reads /payments/config to know whether to offer "Order here"
    # (CHECKOUT_ENABLED). PayU's return and webhook stay registered either way,
    # so a payment made just before ordering was switched off is still counted.
    api_router.include_router(payments.public_router, prefix="/payments", tags=["payments"])
    api_router.include_router(
        payments.admin_router, prefix="/admin/payments", tags=["admin: payments"]
    )
    # Review photos and videos in development; 404 once they are in S3.
    api_router.include_router(review_files.router, prefix="/review-files", tags=["reviews: files"])
    # A plant's sizes: read by the cart, set from the dashboard.
    api_router.include_router(
        plant_variants.router, prefix="/plants", tags=["plants: sizes"]
    )

    return api_router


# Kept for anything that imports the router directly.
api_router = build_api_router()
