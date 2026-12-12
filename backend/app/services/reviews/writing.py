"""
A customer posts a review of a plant they were sent, or changes the one they posted.

Every one goes to the shop first: it is `pending` from the moment it is posted,
and again from the moment it is changed, even if it had been published. So
nothing is ever public that the shop hasn't read.
"""

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.customer import User
from app.models.review import Review
from app.services.reviews import eligibility, media, rules


def _now() -> datetime:
    return datetime.now(timezone.utc)


def own(db: Session, user: User, slug: str, *, lock: bool = False) -> Review | None:
    """Their review of this plant, if they have written one."""
    query = select(Review).where(Review.user_id == user.id, Review.plant_slug == slug)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    return db.scalar(query)


def shown_name(user: User, order) -> str:
    """The first name it is shown under. Nobody's full name goes on the site."""
    full = (user.name or (order.contact_name if order else "") or "").strip()
    return full.split()[0] if full else ""


def submit(
    db: Session, user: User, slug: str, *, rating: int, body: str, media_ids: list[str]
) -> Review:
    """
    Post it, or save the changes to it. Sending the same thing again (a double
    tap, a retry on a poor connection) changes nothing.
    """
    review = own(db, user, slug, lock=True)
    if review is None:
        review = _post(db, user, slug, rating, body, media_ids)
        if review is not None:
            return review
        # Posted a moment ago by the other half of a double tap.
        review = own(db, user, slug, lock=True)
    return _change(db, user, review, rating, body, media_ids)


def _post(
    db: Session, user: User, slug: str, rating: int, body: str, media_ids: list[str]
) -> Review | None:
    delivered = eligibility.find(db, user, slug)
    if delivered is None:
        raise rules.refuse(
            409, "not_delivered", "You can review a plant once it has been delivered to you."
        )
    chosen = media.choose(db, user, slug, None, media_ids)
    order, item = delivered
    now = _now()
    review = Review(
        source=rules.FROM_ORDER,
        user_id=user.id,
        order_id=order.id,
        plant_id=item.plant_id,
        plant_slug=slug,
        plant_name=item.plant_name,
        plant_image_url=item.image_url,
        author_name=shown_name(user, order),
        author_city=order.city,
        rating=rating,
        body=body,
        status=rules.PENDING,
        created_at=now,
        submitted_at=now,
        updated_at=now,
    )
    try:
        with db.begin_nested():
            db.add(review)
    except IntegrityError:
        return None
    media.attach(db, review, chosen, now)
    db.commit()
    return review


def _change(
    db: Session, user: User, review: Review, rating: int, body: str, media_ids: list[str]
) -> Review:
    chosen = media.choose(db, user, review.plant_slug, review.id, media_ids)
    before = [m.id for m in media.of(db, [review.id]).get(review.id, [])]
    if (review.rating, review.body, before) == (rating, body, [m.id for m in chosen]):
        return review
    now = _now()
    review.rating = rating
    review.body = body
    review.revision += 1
    review.status = rules.PENDING
    review.decided_at = None
    review.submitted_at = now
    review.updated_at = now
    media.attach(db, review, chosen, now)
    db.commit()
    return review
