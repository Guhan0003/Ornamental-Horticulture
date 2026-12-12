"""
What a customer's own pages ask about reviews: the plants they may review, and
the form for one of them.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.customer import User
from app.models.order import Order
from app.models.review import Review
from app.services.reviews import eligibility, media, rules, views, writing


def plants(db: Session, user: User) -> list[dict]:
    """The plants that have been delivered to them, each with the stars they gave it."""
    delivered = eligibility.delivered_plants(db, user)
    if not delivered:
        return []
    reviews = {
        review.plant_slug: review
        for review in db.scalars(select(Review).where(Review.user_id == user.id))
    }
    return [views.plant_row(plant, reviews.get(plant.item.plant_slug)) for plant in delivered]


def form(db: Session, user: User, slug: str) -> dict:
    """The page they write one on, with what they wrote before."""
    review = writing.own(db, user, slug)
    delivered = eligibility.find(db, user, slug)
    if review is None and delivered is None:
        raise rules.refuse(404, "not_found", "You can review a plant once it has been delivered.")

    order: Order | None = delivered.order if delivered else None
    files = media.of(db, [review.id]).get(review.id, []) if review else []
    return {
        "plant_slug": slug,
        "plant_name": review.plant_name if review else delivered.item.plant_name,
        "plant_image_url": review.plant_image_url if review else delivered.item.image_url,
        "author_name": review.author_name if review else writing.shown_name(user, order),
        "author_city": review.author_city if review else order.city,
        "review": views.own_review(review, files) if review else None,
        "limits": views.limits(),
    }
