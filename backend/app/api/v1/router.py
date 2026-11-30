from fastapi import APIRouter

from app.api.v1.endpoints import (
    account,
    auth,
    media,
    plant_variants,
    plants,
    settings,
    views,
)
from app.core.config import Settings
from app.core.config import settings as app_settings


def build_api_router(config: Settings = app_settings) -> APIRouter:
    """
    Every API route, given the switches in `config`.

    Built when the app is created rather than at import, so a test can build an
    app with accounts on and another with them off, whatever the developer's .env
    says.
    """
    api_router = APIRouter()

    # Public reads, admin writes.
    api_router.include_router(plants.router, prefix="/plants", tags=["plants"])
    api_router.include_router(settings.router, prefix="/settings", tags=["settings"])

    # Admin — behind the login.
    api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
    api_router.include_router(media.router, prefix="/media", tags=["media"])
    api_router.include_router(views.router, prefix="/views", tags=["views"])

    # Customers. Off means the routes do not exist at all, not that they refuse:
    # gate the API, not just the button (COMMERCE.md §4).
    if config.ACCOUNTS_ENABLED:
        api_router.include_router(account.router, prefix="/account")
        # A plant's sizes: read by the cart, set from the dashboard.
        api_router.include_router(
            plant_variants.router, prefix="/plants", tags=["plants: sizes"]
        )

    return api_router


# Kept for anything that imports the router directly.
api_router = build_api_router()
