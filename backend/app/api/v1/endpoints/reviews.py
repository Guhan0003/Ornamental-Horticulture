"""
The shop's side of reviews, under /api/v1/reviews. Every route needs the admin login.

    GET  /reviews?status=&cursor=&limit=   newest first
    GET  /reviews/summary                  how many wait, are published, are hidden
    POST /reviews/{id}/decision            {to: "published" | "hidden", revision}

Answers are private (no-store): most of what they hold hasn't been published.
"""

from fastapi import APIRouter, Depends, Query

from app.api.deps import DbSession, get_current_admin
from app.api.v1.endpoints.account.private import PrivateRoute
from app.schemas.review import (
    AdminReview,
    AdminReviewList,
    ReviewCounts,
    ReviewDecision,
    ReviewStatus,
)
from app.services.reviews import moderation

router = APIRouter(route_class=PrivateRoute, dependencies=[Depends(get_current_admin)])


@router.get("", response_model=AdminReviewList)
def list_reviews(
    db: DbSession,
    status: ReviewStatus | None = None,
    cursor: str | None = None,
    limit: int = Query(default=moderation.DEFAULT_LIMIT, ge=1, le=moderation.MAX_LIMIT),
):
    """Pass `next_cursor` back as `cursor` for more."""
    return moderation.list_all(db, status=status, cursor=cursor, limit=limit)


@router.get("/summary", response_model=ReviewCounts)
def review_counts(db: DbSession):
    return moderation.summary(db)


@router.post("/{public_id}/decision", response_model=AdminReview)
def decide(public_id: str, data: ReviewDecision, db: DbSession):
    """
    Publish or hide it. 409 review_changed when the customer has changed it since
    `revision`, the one the screen showed.
    """
    return moderation.decide(db, public_id, data.to, data.revision)
