"""
A plant's sizes, under /api/v1/plants/{slug}/variants. Registered only with
ACCOUNTS_ENABLED, because only the cart needs them; the plant routes themselves
never mention sizes, so the plant page and the baked catalogue are unchanged.
"""

from fastapi import APIRouter, BackgroundTasks, HTTPException, Response, status
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession
from app.api.v1.caching import cache_at_the_edge
from app.models.plant import Plant
from app.schemas.variant import VariantListWrite, VariantRead
from app.services import rebuild, variants

router = APIRouter()


def _plant_or_404(db: DbSession, slug: str) -> Plant:
    plant = db.scalar(select(Plant).where(Plant.slug == slug))
    if plant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plant not found")
    return plant


@router.get("/{slug}/variants", response_model=list[VariantRead])
def list_variants(slug: str, db: DbSession, response: Response, fresh: bool = False):
    """
    The sizes a shopper can choose from, in the shop's order, the default among
    them. Public, and kept at the CDN like the plant itself: the cart re-reads
    price and stock whenever it is opened, so a copy a minute old decides nothing.
    `?fresh=1` skips the cache; the dashboard asks that way.
    """
    plant = _plant_or_404(db, slug)
    cache_at_the_edge(response, fresh)
    return [variants.to_read(variant) for variant in variants.for_plant(db, plant.id)]


@router.put("/{slug}/variants", response_model=list[VariantRead])
def replace_variants(
    slug: str,
    payload: VariantListWrite,
    db: DbSession,
    user: CurrentUser,
    background: BackgroundTasks,
    response: Response,
):
    """
    Replace the plant's sizes with this list, in this order (admin).

    Exactly one is the default, and its price, original price, note and
    availability become the plant's, so the page shows them. Keep a size by
    sending its `id`; a size left out is removed from every cart it was in.
    """
    plant = _plant_or_404(db, slug)
    if variants.replace_variants(db, plant, payload.variants):
        background.add_task(rebuild.request_rebuild, f"resizing {slug}")
    response.headers["Cache-Control"] = "no-store"
    return [variants.to_read(variant) for variant in variants.for_plant(db, plant.id)]
