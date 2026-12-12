"""
A customer's reviews and their own data: what the data export holds, and what
deleting the account takes away.

Deleting the account deletes their reviews, published or not, and the photos and
video with them: they are the customer's words and pictures, and nothing in the
shop's books needs them.
"""

from datetime import datetime

from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session

from app.models.customer import User
from app.models.review import Review, ReviewMedia
from app.services.reviews import media


def export_for(db: Session, user: User) -> list[dict]:
    """Every review they wrote, oldest first, for the customer's data download."""
    reviews = list(
        db.scalars(select(Review).where(Review.user_id == user.id).order_by(Review.id))
    )
    files = media.of(db, [review.id for review in reviews])
    return [
        {
            "plant_name": review.plant_name,
            "rating": review.rating,
            "body": review.body,
            "shown_as": {"name": review.author_name, "city": review.author_city},
            "photos_and_videos": [
                {"kind": file.kind, "size_bytes": file.size_bytes, "added_at": file.created_at}
                for file in files.get(review.id, [])
            ],
            "created_at": review.created_at,
            "submitted_at": review.submitted_at,
        }
        for review in reviews
    ]


def forget_customer(db: Session, user: User, now: datetime) -> None:
    """
    Delete their reviews and mark every file they uploaded to be deleted, which
    the housekeeping does within a minute (media.sweep). The caller commits.
    """
    mine = select(Review.id).where(Review.user_id == user.id)
    db.execute(
        update(ReviewMedia)
        .where(or_(ReviewMedia.user_id == user.id, ReviewMedia.review_id.in_(mine)))
        .values(discarded_at=now, review_id=None, user_id=None)
        .execution_options(synchronize_session=False)
    )
    db.execute(
        delete(Review).where(Review.user_id == user.id).execution_options(synchronize_session=False)
    )
