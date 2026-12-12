"""
What the API says about a review: to the customer who wrote it, and to the shop.

Neither is told a row id or where a file is stored, only a link that shows it
for a while. The customer isn't told whether the shop published or hid it.
"""

import logging

from app.core.config import settings
from app.models.order import Order
from app.models.review import Review, ReviewMedia
from app.services.reviews import rules, storage
from app.services.reviews.eligibility import Delivered
from app.services.storage import StorageError

logger = logging.getLogger("stomatalworld.reviews")


def limits() -> dict:
    """What the form may be given."""
    available = storage.media_available()
    return {
        "max_body": rules.MAX_BODY,
        "max_photos": settings.REVIEW_MAX_PHOTOS if available else 0,
        "max_videos": rules.MAX_VIDEOS if available else 0,
        "max_video_bytes": rules.max_video_bytes(),
        "max_video_seconds": settings.REVIEW_MAX_VIDEO_SECONDS,
        "photo_types": sorted(rules.PHOTO_TYPES),
        "video_types": sorted(rules.VIDEO_TYPES),
    }


def _link(media: ReviewMedia) -> str:
    """A link that shows the file for a while; empty when storage can't give one."""
    try:
        return storage.get_media_store().view_url(media.storage_key, media.content_type)
    except StorageError:
        logger.warning("No link to %s", media.storage_key, exc_info=True)
        return ""


def media_view(media: ReviewMedia) -> dict:
    return {
        "id": media.public_id,
        "kind": media.kind,
        "url": _link(media),
        "content_type": media.content_type,
        "width": media.width,
        "height": media.height,
    }


def own_review(review: Review, files: list[ReviewMedia]) -> dict:
    """Their review, as the customer who wrote it sees it."""
    return {
        "rating": review.rating,
        "body": review.body,
        "submitted_at": review.submitted_at,
        "media": [media_view(media) for media in files],
    }


def plant_row(delivered: Delivered, review: Review | None) -> dict:
    """One plant they have, and whether they have reviewed it."""
    order, item = delivered
    return {
        "plant_slug": item.plant_slug,
        "plant_name": item.plant_name,
        "plant_image_url": item.image_url,
        "order_id": order.public_id,
        "order_number": order.number,
        "delivered_at": order.delivered_at,
        "rating": review.rating if review else None,
    }


def for_admin(review: Review, files: list[ReviewMedia], order: Order | None) -> dict:
    return {
        "id": review.public_id,
        "status": review.status,
        "revision": review.revision,
        "source": review.source,
        "plant_slug": review.plant_slug,
        "plant_name": review.plant_name,
        "plant_image_url": review.plant_image_url,
        "rating": review.rating,
        "body": review.body,
        "author_name": review.author_name,
        "author_city": review.author_city,
        "customer_name": order.contact_name if order else "",
        "order_id": order.public_id if order else None,
        "order_number": order.number if order else None,
        "submitted_at": review.submitted_at,
        "decided_at": review.decided_at,
        "media": [media_view(media) for media in files],
    }
