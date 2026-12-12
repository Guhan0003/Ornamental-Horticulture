"""Reviews, as the API takes and returns them (app/services/reviews/)."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import Text
from app.services.reviews.rules import MAX_BODY

ReviewStatus = Literal["pending", "published", "hidden"]
MediaKind = Literal["photo", "video"]
Rating = Annotated[int, Field(ge=1, le=5)]
MediaId = Annotated[str, Field(min_length=1, max_length=32)]


class MediaRead(BaseModel):
    id: str
    kind: MediaKind
    # A link that shows it for an hour. Empty when storage could not give one.
    url: str
    content_type: str
    width: int | None
    height: int | None


# ---------------------------------------------------------------- the customer


class ReviewablePlant(BaseModel):
    """A plant that has been delivered to them."""

    plant_slug: str
    plant_name: str
    plant_image_url: str
    # The order's public id and number.
    order_id: str
    order_number: str
    delivered_at: datetime | None
    # The stars they gave it; null while they haven't reviewed it.
    rating: int | None


class OwnReview(BaseModel):
    rating: int
    body: str
    submitted_at: datetime
    media: list[MediaRead]


class ReviewLimits(BaseModel):
    max_body: int
    max_photos: int
    max_videos: int
    max_video_bytes: int
    max_video_seconds: int
    photo_types: list[str]
    video_types: list[str]


class ReviewForm(BaseModel):
    """Everything the "Rate this plant" page needs."""

    plant_slug: str
    plant_name: str
    plant_image_url: str
    # Who the review would be shown as, if the shop publishes it.
    author_name: str
    author_city: str
    review: OwnReview | None
    limits: ReviewLimits


class ReviewSubmit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rating: Rating
    body: Text(MAX_BODY) = ""
    # The photos and video to have, in order: all of them, every time.
    media: list[MediaId] = Field(default_factory=list, max_length=20)


class VideoStart(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content_type: str = Field(max_length=100)
    size_bytes: int = Field(gt=0)


class VideoTicket(BaseModel):
    """Where to send the video: POST `fields`, then the file as "file", to `url`."""

    id: str
    url: str
    fields: dict[str, str]


# ---------------------------------------------------------------- the dashboard


class AdminReview(BaseModel):
    id: str
    status: ReviewStatus
    # Sent back with a decision, so the shop never publishes words it hasn't read.
    revision: int
    source: str
    plant_slug: str
    plant_name: str
    plant_image_url: str
    rating: int
    body: str
    # As it would be shown, and who they really are.
    author_name: str
    author_city: str
    customer_name: str
    order_id: str | None
    order_number: str | None
    submitted_at: datetime
    decided_at: datetime | None
    media: list[MediaRead]


class AdminReviewList(BaseModel):
    items: list[AdminReview]
    next_cursor: str | None


class ReviewCounts(BaseModel):
    pending: int
    published: int
    hidden: int


class ReviewDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    to: Literal["published", "hidden"]
    revision: int
