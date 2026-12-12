"""
A review's photos and video: uploaded one at a time, before the review is
posted, and attached to it when it is.

    photo   the phone sends it here; it is shrunk to WebP, which drops where it
            was taken, and put in private storage
    video   the phone asks for a ticket (start_video), sends the file straight to
            storage with it, and says it has (finish_video); then it is checked

Either way the row is written before the file, so a file can never be in storage
with nothing pointing at it. `sweep` deletes the ones that ended up with no
review: the file first, and its row only once the file is really gone.

A video keeps whatever the phone wrote into it, which may include where it was
taken. That is why a video must be cleaned before it is ever shown publicly.
"""

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.customer import User
from app.models.review import Review, ReviewMedia
from app.services.images import UnsupportedImage, optimize
from app.services.reviews import eligibility, rules, storage
from app.services.storage import StorageError

logger = logging.getLogger("stomatalworld.reviews")

# How long an upload waits for its review to be posted.
KEEP_UNPOSTED = timedelta(hours=24)
# How many a customer may have waiting like that, so storage can't be filled.
MAX_UNPOSTED = 20
# Files deleted per round of the housekeeping, which runs every minute.
SWEEP_AT_MOST = 20


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------- uploading


def _begin(
    db: Session, user: User, slug: str, *, kind: str, content_type: str, extension: str, size: int
) -> ReviewMedia:
    """The row for a file about to arrive. Committed, so the file is never without one."""
    if not storage.media_available():
        raise rules.refuse(
            503, "media_unavailable", "Photos and videos can't be added right now."
        )
    _ensure_reviewable(db, user, slug)
    unposted = db.scalar(
        select(func.count())
        .select_from(ReviewMedia)
        .where(
            ReviewMedia.user_id == user.id,
            ReviewMedia.review_id.is_(None),
            ReviewMedia.discarded_at.is_(None),
        )
    )
    if unposted >= MAX_UNPOSTED:
        raise rules.refuse(
            409, "too_many_uploads", "That's a lot of uploads. Post your review, or try again tomorrow."
        )
    media = ReviewMedia(
        user_id=user.id,
        plant_slug=slug,
        kind=kind,
        status=rules.UPLOADING,
        storage_key=storage.new_key(kind, extension),
        content_type=content_type,
        size_bytes=size,
    )
    db.add(media)
    db.commit()
    return media


def _ensure_reviewable(db: Session, user: User, slug: str) -> None:
    """Only for a plant they have, or one they have already reviewed."""
    if eligibility.find(db, user, slug) is not None:
        return
    reviewed = db.scalar(
        select(Review.id).where(Review.user_id == user.id, Review.plant_slug == slug)
    )
    if reviewed is None:
        raise rules.refuse(
            409, "not_delivered", "You can review a plant once it has been delivered to you."
        )


def _unavailable(exc: StorageError):
    logger.error("A review's file could not be stored: %s", exc)
    return rules.refuse(502, "storage_failed", "We couldn't save that. Please try again.")


def add_photo(
    db: Session, user: User, slug: str, content: bytes, content_type: str | None
) -> ReviewMedia:
    if content_type not in rules.PHOTO_TYPES:
        raise rules.refuse(415, "not_a_photo", "Choose a JPG, PNG or WebP photo.")
    if len(content) > rules.MAX_PHOTO_BYTES:
        raise rules.refuse(413, "photo_too_large", "That photo is too large.")
    # Before the (slow) shrinking, so a stranger can't make the server do it.
    _ensure_reviewable(db, user, slug)
    try:
        image = optimize(content)
    except UnsupportedImage:
        raise rules.refuse(
            422, "not_a_photo", "We couldn't read that photo. Try another one."
        ) from None

    media = _begin(
        db,
        user,
        slug,
        kind=rules.PHOTO,
        content_type=image.content_type,
        extension=image.extension,
        size=len(image.data),
    )
    try:
        storage.get_media_store().save(media.storage_key, image.data, image.content_type)
    except StorageError as exc:
        raise _unavailable(exc) from exc
    media.status = rules.READY
    media.width, media.height = image.width, image.height
    db.commit()
    return media


def start_video(
    db: Session, user: User, slug: str, content_type: str, size: int
) -> tuple[ReviewMedia, storage.Ticket]:
    extension = rules.VIDEO_TYPES.get(content_type)
    if extension is None:
        raise rules.refuse(415, "not_a_video", "Choose an MP4, MOV or WebM video.")
    if size > rules.max_video_bytes():
        raise rules.refuse(
            413,
            "video_too_large",
            f"That video is too large. Choose one under {settings.REVIEW_MAX_VIDEO_MB} MB.",
        )
    media = _begin(
        db, user, slug, kind=rules.VIDEO, content_type=content_type, extension=extension, size=size
    )
    try:
        ticket = storage.get_media_store().ticket(
            media.storage_key, content_type, rules.max_video_bytes()
        )
    except StorageError as exc:
        raise _unavailable(exc) from exc
    return media, ticket


def finish_video(db: Session, user: User, public_id: str) -> ReviewMedia:
    """The phone says it has sent the video: see that it is there, and is one."""
    media = _own(db, user, public_id)
    if media.status == rules.READY:
        return media
    store = storage.get_media_store()
    try:
        size = store.size(media.storage_key)
        head = store.head(media.storage_key, 16) if size else b""
    except StorageError as exc:
        raise _unavailable(exc) from exc
    if not size:
        raise rules.refuse(409, "not_uploaded", "The video didn't arrive. Please try again.")
    if size > rules.max_video_bytes() or not rules.looks_like_video(head):
        media.discarded_at = _now()
        db.commit()
        raise rules.refuse(422, "not_a_video", "We couldn't read that video. Try another one.")
    media.status = rules.READY
    media.size_bytes = size
    db.commit()
    return media


def _own(db: Session, user: User, public_id: str) -> ReviewMedia:
    media = db.scalar(
        select(ReviewMedia).where(
            ReviewMedia.public_id == public_id,
            ReviewMedia.user_id == user.id,
            ReviewMedia.discarded_at.is_(None),
        )
    )
    if media is None:
        raise rules.refuse(404, "not_found", "That photo or video isn't there any more.")
    return media


def discard_unposted(db: Session, user: User, public_id: str) -> None:
    """
    Taken out before it was posted. One already in a review is only taken out by
    saving the review without it, so leaving the page half way changes nothing.
    """
    media = _own(db, user, public_id)
    if media.review_id is not None:
        raise rules.refuse(409, "already_posted", "Save your review to take this out.")
    media.discarded_at = _now()
    db.commit()


# ---------------------------------------------------------------- attaching


def of(db: Session, review_ids: list[int]) -> dict[int, list[ReviewMedia]]:
    """Each review's photos and video, in order. One query."""
    found: dict[int, list[ReviewMedia]] = {}
    if review_ids:
        rows = db.scalars(
            select(ReviewMedia)
            .where(ReviewMedia.review_id.in_(review_ids), ReviewMedia.discarded_at.is_(None))
            .order_by(ReviewMedia.review_id, ReviewMedia.position, ReviewMedia.id)
        )
        for media in rows:
            found.setdefault(media.review_id, []).append(media)
    return found


def choose(db: Session, user: User, slug: str, review_id: int | None, ids: list[str]) -> list[ReviewMedia]:
    """
    The files named by `ids`, in that order, if they may all be posted together
    with this review: the customer's own, uploaded for this plant, and no more
    than a review holds.
    """
    ids = list(dict.fromkeys(ids))
    rows = {
        media.public_id: media
        for media in db.scalars(
            select(ReviewMedia).where(
                ReviewMedia.public_id.in_(ids),
                ReviewMedia.user_id == user.id,
                ReviewMedia.plant_slug == slug,
                ReviewMedia.status == rules.READY,
                ReviewMedia.discarded_at.is_(None),
                or_(ReviewMedia.review_id.is_(None), ReviewMedia.review_id == review_id),
            )
        )
    } if ids else {}
    if len(rows) != len(ids):
        raise rules.refuse(
            409, "media_missing", "One of your photos or videos didn't upload. Remove it and try again."
        )
    chosen = [rows[public_id] for public_id in ids]
    photos = sum(media.kind == rules.PHOTO for media in chosen)
    if photos > settings.REVIEW_MAX_PHOTOS:
        raise rules.refuse(
            422, "too_many_photos", f"Add up to {settings.REVIEW_MAX_PHOTOS} photos."
        )
    if len(chosen) - photos > rules.MAX_VIDEOS:
        raise rules.refuse(422, "too_many_videos", "Add one video.")
    return chosen


def attach(db: Session, review: Review, chosen: list[ReviewMedia], now: datetime) -> None:
    """Make these the review's files; any it had before and doesn't now are let go."""
    keep = {media.id for media in chosen}
    for media in of(db, [review.id]).get(review.id, []):
        if media.id not in keep:
            media.discarded_at = now
    for position, media in enumerate(chosen):
        media.review_id = review.id
        media.position = position


# ---------------------------------------------------------------- cleaning up


def sweep(db: Session, now: datetime | None = None) -> int:
    """
    Delete the files no review wants: taken out, left by a deleted account, or
    uploaded and never posted. Returns how many. A file storage won't delete is
    logged, and tried again next time.
    """
    now = now or _now()
    unwanted = list(
        db.scalars(
            select(ReviewMedia)
            .where(
                or_(
                    ReviewMedia.discarded_at.is_not(None),
                    (ReviewMedia.review_id.is_(None))
                    & (ReviewMedia.created_at < now - KEEP_UNPOSTED),
                )
            )
            .order_by(ReviewMedia.created_at)
            .limit(SWEEP_AT_MOST)
        )
    )
    if not unwanted:
        return 0
    store = storage.get_media_store()
    gone = 0
    for media in unwanted:
        try:
            store.delete(media.storage_key)
        except (StorageError, OSError):
            logger.warning("Could not delete %s", media.storage_key, exc_info=True)
            continue
        db.delete(media)
        db.commit()
        gone += 1
    return gone
