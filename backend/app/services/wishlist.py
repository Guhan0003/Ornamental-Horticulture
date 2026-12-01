"""
Plants a customer has saved for later: "tell me when it's back".

A plant, not a size, and shown with the plant's own price and availability, which
are its default size's. Saving and unsaving are idempotent, so a double tap on a
heart, or a retry on a poor connection, never errors. A plant taken off the site
leaves every wishlist it was in (ON DELETE CASCADE).
"""

from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.cart import WishlistItem
from app.models.customer import User
from app.models.plant import Plant

MAX_WISHLIST = 100

# What a card needs, without the profile and deep dive.
_CARD = (
    Plant.slug,
    Plant.common_name,
    Plant.image,
    Plant.price_minor,
    Plant.original_price_minor,
    Plant.currency,
    Plant.price_note,
    Plant.availability,
)


def _read(row) -> dict:
    image = row.image or {}
    return {
        "slug": row.slug,
        "common_name": row.common_name,
        "image": {
            "url": image.get("url", ""),
            "alt": image.get("alt", ""),
            "background": image.get("background", ""),
        },
        "price_minor": row.price_minor,
        "original_price_minor": row.original_price_minor,
        "currency": row.currency,
        "price_note": row.price_note,
        "availability": row.availability,
        "added_at": row.added_at,
    }


def _rows(user: User):
    return (
        select(*_CARD, WishlistItem.added_at)
        .join(Plant, Plant.id == WishlistItem.plant_id)
        .where(WishlistItem.user_id == user.id)
    )


def list_saved(db: Session, user: User) -> list[dict]:
    """Newest first."""
    rows = db.execute(
        _rows(user).order_by(WishlistItem.added_at.desc(), WishlistItem.id.desc())
    )
    return [_read(row) for row in rows]


def _plant_id_or_404(db: Session, slug: str) -> int:
    plant_id = db.scalar(select(Plant.id).where(Plant.slug == slug))
    if plant_id is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plant not found")
    return plant_id


def save(db: Session, user: User, slug: str) -> dict:
    """Save a plant. Already saved is fine: it keeps its place in the list."""
    plant_id = _plant_id_or_404(db, slug)
    mine = WishlistItem.user_id == user.id

    already = db.scalar(select(WishlistItem.id).where(mine, WishlistItem.plant_id == plant_id))
    if already is None:
        count = db.scalar(select(func.count()).select_from(WishlistItem).where(mine))
        if count >= MAX_WISHLIST:
            raise HTTPException(
                status_code=422,
                detail=f"You can save up to {MAX_WISHLIST} plants. Remove one to save another.",
            )
        db.add(WishlistItem(user_id=user.id, plant_id=plant_id))
        try:
            db.commit()
        except IntegrityError:
            # The same tap arrived twice at once; the other one saved it.
            db.rollback()

    row = db.execute(_rows(user).where(WishlistItem.plant_id == plant_id)).one()
    return _read(row)


def unsave(db: Session, user: User, slug: str) -> None:
    """Take a plant off the list. Not on it, or not a plant at all, is not an error."""
    plant_ids = select(Plant.id).where(Plant.slug == slug).scalar_subquery()
    db.execute(
        delete(WishlistItem).where(
            WishlistItem.user_id == user.id, WishlistItem.plant_id == plant_ids
        )
    )
    db.commit()


def _merge_once(db: Session, user: User, slugs: list[str]) -> list[dict]:
    """One attempt at the merge, committed. Returns what was left out."""
    wanted = list(dict.fromkeys(slugs))  # each plant once, first mention kept
    plant_ids = dict(db.execute(select(Plant.slug, Plant.id).where(Plant.slug.in_(wanted))).all())
    mine = WishlistItem.user_id == user.id
    already = set(db.scalars(select(WishlistItem.plant_id).where(mine)))
    room = MAX_WISHLIST - len(already)

    skipped = []
    adding = []
    for slug in wanted:
        plant_id = plant_ids.get(slug)
        if plant_id is None:
            skipped.append({"slug": slug, "reason": "not_found"})
        elif plant_id in already:
            continue
        elif len(adding) >= room:
            skipped.append({"slug": slug, "reason": "list_full"})
        else:
            adding.append(plant_id)
            already.add(plant_id)

    # The phone's list is newest first. Written oldest first with one shared
    # time, so the id breaks the tie and the newest on the phone is newest here.
    now = datetime.now(timezone.utc)
    for plant_id in reversed(adding):
        db.add(WishlistItem(user_id=user.id, plant_id=plant_id, added_at=now))
    db.commit()
    return skipped


def merge(db: Session, user: User, slugs: list[str]) -> dict:
    """
    Save the plants a phone saved before signing in: `slugs`, newest first.

    Unlike the cart's merge this is safe to repeat: a plant already saved keeps
    its place and is not saved twice. The phone still clears its own list once
    this succeeds, because from then on the account's list is the truth. A plant
    not in the shop, and anything past the limit, is left out and listed in
    `skipped`.
    """
    try:
        skipped = _merge_once(db, user, slugs)
    except IntegrityError:
        # The same plant saved from another device in the same instant. Nothing
        # was written; the second attempt sees it saved and skips it.
        db.rollback()
        skipped = _merge_once(db, user, slugs)
    return {"items": list_saved(db, user), "skipped": skipped}


def delete_for(db: Session, user: User) -> None:
    """Everything they saved, when the account is deleted. The caller commits."""
    db.execute(delete(WishlistItem).where(WishlistItem.user_id == user.id))
