from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response, status

from app.api.deps import CurrentUser, DbSession
from app.api.v1.caching import cache_at_the_edge
from app.models.plant import Plant, RetiredSlug
from app.schemas.plant import (
    PlantCreate,
    PlantRead,
    PlantSummary,
    PlantUpdate,
    price_problem,
)
from app.services import rebuild, taps, variants, views
from app.services.photos import discard_unused, photo_urls
from app.services.related import find_related
from app.services.views import looks_like_a_person

router = APIRouter()


def _get_or_404(db: DbSession, slug: str) -> Plant:
    plant = db.query(Plant).filter(Plant.slug == slug).first()
    if plant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plant not found")
    return plant


def _exists_or_404(db: DbSession, slug: str) -> None:
    """
    Is there a plant at this address? Nothing else is read, because nothing else
    is needed.

    The two signals below arrive on every page view and every order tap, and they
    only ask this to keep the counts from being padded by guessing addresses.
    Loading the row would drag back four JSON blobs with it — the cover, the
    gallery, the quick profile and the deep dive — to answer a yes or no, so this
    asks the slug's own unique index for a single column instead.
    """
    if db.query(Plant.id).filter(Plant.slug == slug).first() is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plant not found")


@router.get("", response_model=list[PlantSummary])
def list_plants(db: DbSession, response: Response, fresh: bool = False):
    """
    Every plant, A–Z. Feeds the home page, the My list sheet and the admin list.

    `?fresh=1` skips the cache. The dashboard asks that way, so what you have
    just saved is never hidden behind a copy from a minute ago.
    """
    cache_at_the_edge(response, fresh)
    return db.query(Plant).order_by(Plant.common_name).all()


@router.get("/{slug}", response_model=PlantRead)
def get_plant(slug: str, db: DbSession, response: Response, fresh: bool = False):
    """
    Everything needed to render one plant page, in a single request.

    Reading a plant does not count as a view, so it can be kept at the CDN and so a
    page fetched ahead of time, in case a suggestion gets tapped, is not somebody
    looking at a plant. The page counts itself (POST /{slug}/view) when it is shown.
    `?fresh=1` skips the cache; the dashboard's editor asks that way.
    """
    plant = _get_or_404(db, slug)

    page = PlantRead.model_validate(plant)
    page.related = [PlantSummary.model_validate(other) for other in find_related(db, plant)]

    cache_at_the_edge(response, fresh)
    return page


@router.post("/{slug}/view", status_code=status.HTTP_204_NO_CONTENT)
def count_page_view(slug: str, db: DbSession, request: Request):
    """
    A plant's page was shown to someone: this is a scan.

    Sent by the page itself once it is on screen, which is what makes a scan mean
    "a person looked at this plant" rather than "something fetched its data".
    Quiet like the order-button tap: it answers with nothing, and the page sends it
    as a beacon and never waits for the answer, so nobody on a shop's Wi-Fi waits
    on analytics. A plant that does not exist, or a crawler, counts for nothing, so
    the numbers cannot be padded by guessing addresses or by link previews.
    """
    _exists_or_404(db, slug)
    if looks_like_a_person(request.headers.get("user-agent", "")):
        views.record_view(db, slug)


@router.post("/{slug}/tap", status_code=status.HTTP_204_NO_CONTENT)
def count_order_tap(slug: str, db: DbSession, request: Request):
    """
    The WhatsApp order button on this plant's page was pressed.

    Public, like opening the page, and just as quiet: it answers with nothing. A
    plant that does not exist, or a crawler, counts for nothing, so the numbers
    cannot be padded by guessing addresses or by link previews.
    """
    _exists_or_404(db, slug)
    if looks_like_a_person(request.headers.get("user-agent", "")):
        taps.record_tap(db, slug)


@router.post("/taps", status_code=status.HTTP_204_NO_CONTENT)
def count_order_taps(db: DbSession, request: Request, p: str = ""):
    """
    A whole "My list" was sent to the shop: one tap for each plant in it.

    `?p=philodendron-birkin,neon-pothos`, the same shape as the order link in the
    message. The plants go in the address and not in a body on purpose: a beacon
    that sends a body has to declare a content type, and a cross-site request that
    declares one makes the browser ask the server's permission in a separate round
    trip first. With nothing to declare, the beacon just goes.

    This replaces one request per plant. A ten-plant list was ten beacons, so ten
    function wake-ups each doing their own two queries, fired in the same moment
    the customer leaves for WhatsApp — the worst moment to be making the server
    work. Now it is one request, one lookup for all of the plants, and one count
    each. An address that is not a plant's counts for nothing, as before.
    """
    wanted = taps.parse_slugs(p)
    if not wanted or not looks_like_a_person(request.headers.get("user-agent", "")):
        return

    known = {slug for (slug,) in db.query(Plant.slug).filter(Plant.slug.in_(wanted))}
    for slug in wanted:
        if slug in known:
            taps.record_tap(db, slug)


@router.post("", response_model=PlantRead, status_code=status.HTTP_201_CREATED)
def create_plant(
    payload: PlantCreate, db: DbSession, user: CurrentUser, background: BackgroundTasks
):
    if db.query(Plant).filter(Plant.slug == payload.slug).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Another plant already uses that address.",
        )
    if db.get(RetiredSlug, payload.slug):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="That address belonged to a deleted plant and can't be reused — "
            "an old QR label may still point at it.",
        )

    plant = Plant(**payload.model_dump())
    db.add(plant)
    # Its one size, priced as the plant is, in the same transaction.
    variants.sync_default_from_plant(db, plant)
    db.commit()
    db.refresh(plant)

    background.add_task(rebuild.request_rebuild, f"adding {plant.slug}")
    return plant


@router.patch("/{slug}", response_model=PlantRead)
def update_plant(
    slug: str,
    payload: PlantUpdate,
    db: DbSession,
    user: CurrentUser,
    background: BackgroundTasks,
):
    plant = _get_or_404(db, slug)
    previous_photos = photo_urls(plant)
    changes = payload.model_dump(exclude_unset=True)

    # Checked against what the plant will look like afterwards, and before
    # anything is changed: a PATCH can send either price on its own.
    problem = price_problem(
        changes.get("price_minor", plant.price_minor),
        changes.get("original_price_minor", plant.original_price_minor),
    )
    if problem:
        # The constant's name changed between Starlette versions; the number did not.
        raise HTTPException(status_code=422, detail=problem)

    for field, value in changes.items():
        setattr(plant, field, value)
    # The default size follows the plant's price, in the same transaction.
    variants.sync_default_from_plant(db, plant)

    db.commit()
    db.refresh(plant)

    # A photo taken out, or swapped for another, is left behind unused. One that
    # only moved — from the cover into the gallery, say — is still shown, and stays.
    discard_unused(db, previous_photos - photo_urls(plant))

    background.add_task(rebuild.request_rebuild, f"editing {slug}")
    return plant


@router.delete("/{slug}", status_code=status.HTTP_204_NO_CONTENT)
def delete_plant(
    slug: str, db: DbSession, user: CurrentUser, background: BackgroundTasks
):
    plant = _get_or_404(db, slug)
    photos = photo_urls(plant)

    db.delete(plant)
    db.add(RetiredSlug(slug=slug))
    db.commit()

    # The row is gone either way; its photos are tidied up afterwards.
    discard_unused(db, photos)

    background.add_task(rebuild.request_rebuild, f"deleting {slug}")
