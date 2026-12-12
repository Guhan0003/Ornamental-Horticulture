"""
The shop reads what customers wrote, and publishes or hides each review.

Hiding is for spam, abuse and private details. A fair review that isn't kind is
better published and put right.

Publishing records the decision; nothing on the site shows reviews yet. When
plant pages do, `decide` is where to ask the shop to rebuild (services/rebuild.py).
"""

import base64
import binascii
from datetime import datetime, timezone

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.models.order import Order
from app.models.review import Review
from app.services.reviews import media, rules, views

DEFAULT_LIMIT = 20
MAX_LIMIT = 100


def _now() -> datetime:
    return datetime.now(timezone.utc)


def summary(db: Session) -> dict:
    """How many wait to be read, are published, and are hidden."""
    counts = dict.fromkeys((rules.PENDING, rules.PUBLISHED, rules.HIDDEN), 0)
    for status, number in db.execute(select(Review.status, func.count()).group_by(Review.status)):
        counts[status] = number
    return counts


def _encode(review: Review) -> str:
    raw = f"{review.submitted_at.isoformat()}|{review.id}".encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _decode(cursor: str) -> tuple[datetime, int]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        when, review_id = base64.urlsafe_b64decode(padded.encode()).decode().split("|")
        return datetime.fromisoformat(when), int(review_id)
    except (ValueError, binascii.Error, UnicodeDecodeError):
        raise rules.refuse(
            422, "bad_cursor", "That page of reviews has expired. Start again from the top."
        ) from None


def list_all(
    db: Session, *, status: str | None = None, cursor: str | None = None, limit: int = DEFAULT_LIMIT
) -> dict:
    """Newest first, in one status or all. Pass `next_cursor` back as `cursor` for more."""
    limit = max(1, min(limit, MAX_LIMIT))
    query = select(Review, Order).outerjoin(Order, Order.id == Review.order_id)
    if status:
        query = query.where(Review.status == status)
    if cursor:
        when, review_id = _decode(cursor)
        query = query.where(
            or_(
                Review.submitted_at < when,
                and_(Review.submitted_at == when, Review.id < review_id),
            )
        )
    rows = db.execute(
        query.order_by(Review.submitted_at.desc(), Review.id.desc()).limit(limit + 1)
    ).all()
    more, rows = len(rows) > limit, rows[:limit]
    files = media.of(db, [review.id for review, _ in rows])
    return {
        "items": [views.for_admin(review, files.get(review.id, []), order) for review, order in rows],
        "next_cursor": _encode(rows[-1][0]) if more else None,
    }


def decide(db: Session, public_id: str, to: str, revision: int) -> dict:
    """
    Publish it or hide it. `revision` is the one the shop's screen showed: if the
    customer has changed the review since, nothing is done (409 review_changed),
    so the shop never publishes words it hasn't read.
    """
    review = db.scalar(
        select(Review)
        .where(Review.public_id == public_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if review is None:
        raise rules.refuse(404, "not_found", "That review isn't there any more.")
    if review.revision != revision:
        raise rules.refuse(
            409,
            "review_changed",
            "The customer has just changed this review. Read it again before you decide.",
        )
    now = _now()
    review.status = to
    review.decided_at = now
    review.updated_at = now
    db.commit()
    order = db.get(Order, review.order_id) if review.order_id else None
    return views.for_admin(review, media.of(db, [review.id]).get(review.id, []), order)
