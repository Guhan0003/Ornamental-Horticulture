"""
The signed-in customer's reviews, under /api/v1/account/reviews.

    GET    /reviews                             the plants they may review, and the stars given
    GET    /reviews/plants/{slug}               the form: the plant, their review, the limits
    PUT    /reviews/plants/{slug}               post the review, or change it
    POST   /reviews/plants/{slug}/photos        upload a photo
    POST   /reviews/plants/{slug}/videos        start a video: where to send it
    POST   /reviews/uploads/{id}/done           the video has been sent
    DELETE /reviews/uploads/{id}                take out one not posted yet

The rules are in app/services/reviews/.
"""

from fastapi import APIRouter, File, Response, UploadFile, status

from app.api.deps import CurrentCustomer, DbSession
from app.api.v1.endpoints.account.private import PrivateRoute
from app.schemas.review import (
    MediaRead,
    ReviewablePlant,
    ReviewForm,
    ReviewSubmit,
    VideoStart,
    VideoTicket,
)
from app.services.reviews import customer, media, rules, views, writing

router = APIRouter(route_class=PrivateRoute)


@router.get("", response_model=list[ReviewablePlant])
def list_reviewable(db: DbSession, user: CurrentCustomer):
    """The plants that have been delivered to them, newest first."""
    return customer.plants(db, user)


@router.get("/plants/{slug}", response_model=ReviewForm)
def read_form(slug: str, db: DbSession, user: CurrentCustomer):
    """404 not_found for a plant they don't have."""
    return customer.form(db, user, slug)


@router.put("/plants/{slug}", response_model=ReviewForm)
def submit_review(slug: str, data: ReviewSubmit, db: DbSession, user: CurrentCustomer):
    """
    Post it, or change it. It goes to the shop to read, and is shown to nobody
    else until they publish it. 409 not_delivered, or media_missing when a photo
    or video in the list didn't finish uploading.
    """
    writing.submit(
        db, user, slug, rating=data.rating, body=data.body, media_ids=data.media
    )
    return customer.form(db, user, slug)


@router.post(
    "/plants/{slug}/photos", response_model=MediaRead, status_code=status.HTTP_201_CREATED
)
def upload_photo(slug: str, db: DbSession, user: CurrentCustomer, file: UploadFile = File(...)):
    """Shrunk and stripped of where it was taken, like a plant's own photos."""
    # One byte past the limit is enough to know it is over.
    content = file.file.read(rules.MAX_PHOTO_BYTES + 1)
    return views.media_view(media.add_photo(db, user, slug, content, file.content_type))


@router.post(
    "/plants/{slug}/videos", response_model=VideoTicket, status_code=status.HTTP_201_CREATED
)
def start_video(slug: str, data: VideoStart, db: DbSession, user: CurrentCustomer):
    """The video itself doesn't come here: the answer says where to send it."""
    video, ticket = media.start_video(db, user, slug, data.content_type, data.size_bytes)
    return VideoTicket(id=video.public_id, url=ticket.url, fields=ticket.fields)


@router.post("/uploads/{media_id}/done", response_model=MediaRead)
def finish_video(media_id: str, db: DbSession, user: CurrentCustomer):
    """It has been sent: check it. 409 not_uploaded, or 422 not_a_video."""
    return views.media_view(media.finish_video(db, user, media_id))


@router.delete("/uploads/{media_id}", status_code=status.HTTP_204_NO_CONTENT)
def discard_upload(media_id: str, db: DbSession, user: CurrentCustomer):
    media.discard_unposted(db, user, media_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
