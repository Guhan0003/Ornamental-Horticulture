"""
Reviews: what a customer said about a plant they were sent, the photos and
video they added, and the emails that asked them for it.

A review starts `pending` and nobody but the shop can see it. The shop reads it
and publishes it or hides it; only `published` may ever be shown to the public
(app/services/reviews/moderation.py). Nothing on the site shows one yet.

Like an order, a review is a record: the plant's name and photo, and the name
and city it would be shown under, are copied in, so it still reads whole after
the plant is taken off the site.

The rules live in app/services/reviews/. The files themselves live in private
storage (app/services/reviews/storage.py); a row here holds only where.
"""

import secrets
from datetime import datetime, timezone

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

# The values each column may hold, beside the CHECK constraints that enforce
# them. services/reviews/rules.py names them for the code.
REVIEW_STATUSES = ("pending", "published", "hidden")
# Where a review came from. "whatsapp" is for the ones the shop will type in
# from a customer's message; the table has room for it from the start.
REVIEW_SOURCES = ("order", "whatsapp")
MEDIA_KINDS = ("photo", "video")
MEDIA_STATUSES = ("uploading", "ready")
REMINDER_CHANNELS = ("email", "whatsapp")
REMINDER_STATUSES = ("pending", "sent", "skipped", "failed")


def _one_of(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def new_public_id() -> str:
    """The id used in URLs. Random, so reviews and photos can't be counted or guessed."""
    return secrets.token_urlsafe(16)


class Review(Base):
    """
    One customer's review of one plant. Ordering the plant again doesn't make a
    second: the customer edits the one they have.
    """

    __tablename__ = "reviews"
    __table_args__ = (
        # The slug and not plant_id, because a plant's address is never given to
        # another plant, and it outlives the plant. A null user_id (a deleted
        # account, or a WhatsApp review) never clashes.
        UniqueConstraint("user_id", "plant_slug", name="uq_reviews_user_plant"),
        CheckConstraint("rating BETWEEN 1 AND 5", name="ck_reviews_rating"),
        CheckConstraint("revision > 0", name="ck_reviews_revision_positive"),
        CheckConstraint(_one_of("status", REVIEW_STATUSES), name="ck_reviews_status"),
        CheckConstraint(_one_of("source", REVIEW_SOURCES), name="ck_reviews_source"),
        # The dashboard's lists: one status, newest first.
        Index("ix_reviews_status_submitted_at", "status", "submitted_at"),
        # A plant page's published reviews, when it shows them.
        Index("ix_reviews_plant_slug_status", "plant_slug", "status"),
        Index("ix_reviews_order_id", "order_id"),
        Index("ix_reviews_plant_id", "plant_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(String(32), unique=True, default=new_public_id)
    source: Mapped[str] = mapped_column(String(20), default="order")

    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # The delivered order that let them review it.
    order_id: Mapped[int | None] = mapped_column(
        ForeignKey("orders.id", ondelete="SET NULL"), nullable=True
    )
    plant_id: Mapped[int | None] = mapped_column(
        ForeignKey("plants.id", ondelete="SET NULL"), nullable=True
    )
    plant_slug: Mapped[str] = mapped_column(String(160))
    plant_name: Mapped[str] = mapped_column(String(200))
    plant_image_url: Mapped[str] = mapped_column(Text, default="")

    # Who it is shown as: a first name and a city, never more.
    author_name: Mapped[str] = mapped_column(String(120), default="")
    author_city: Mapped[str] = mapped_column(String(100), default="")

    rating: Mapped[int] = mapped_column(Integer)
    body: Mapped[str] = mapped_column(Text, default="")

    # pending / published / hidden
    status: Mapped[str] = mapped_column(String(20), default="pending")
    # Goes up each time the customer changes it, so the shop can never publish
    # words it hasn't read (moderation.decide).
    revision: Mapped[int] = mapped_column(Integer, default=1)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    # When the customer last sent it in: first posted, or edited since.
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    # When the shop last published or hid it; null while it waits.
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )


class ReviewMedia(Base):
    """
    One photo or video a customer uploaded for a review.

    It is uploaded before the review is posted, so it starts with no review. One
    that never gets one, or is taken out later, is deleted by the housekeeping
    (media.sweep): its file first and then this row, so a file is never left in
    storage with nothing pointing at it. That is also why its foreign keys are
    SET NULL: deleting a review must not lose track of its files.
    """

    __tablename__ = "review_media"
    __table_args__ = (
        CheckConstraint(_one_of("kind", MEDIA_KINDS), name="ck_review_media_kind"),
        CheckConstraint(_one_of("status", MEDIA_STATUSES), name="ck_review_media_status"),
        CheckConstraint("size_bytes >= 0", name="ck_review_media_size_not_negative"),
        # A review's photos, in order.
        Index("ix_review_media_review_id", "review_id", "position"),
        # What a customer has uploaded and not posted yet.
        Index("ix_review_media_user_id", "user_id", "plant_slug"),
        # The housekeeping's question: which of these belong to no review.
        Index("ix_review_media_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(String(32), unique=True, default=new_public_id)
    review_id: Mapped[int | None] = mapped_column(
        ForeignKey("reviews.id", ondelete="SET NULL"), nullable=True
    )
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # The plant it was uploaded for, so it can only be posted with that review.
    plant_slug: Mapped[str] = mapped_column(String(160))

    # photo / video
    kind: Mapped[str] = mapped_column(String(10))
    # uploading: the phone was told where to send it. ready: it arrived, and was checked.
    status: Mapped[str] = mapped_column(String(10), default="uploading")
    # Where the file is in storage: "photos/2026/12/<32 hex>.webp".
    storage_key: Mapped[str] = mapped_column(String(200), unique=True)
    content_type: Mapped[str] = mapped_column(String(40))
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    # A photo's, in pixels. A video's are not known: nothing here opens it.
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # The order the customer put them in.
    position: Mapped[int] = mapped_column(Integer, default=0)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    # Taken out of its review, or its account deleted: the file is to go.
    discarded_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class ReviewReminder(Base):
    """
    "How are your new plants?": one message about one order, once.

    The unique pair is what makes it once. The row is written before the email
    goes, so two rounds of the housekeeping running together can't both send it,
    and an email that fails is tried again from here.
    """

    __tablename__ = "review_reminders"
    __table_args__ = (
        UniqueConstraint("order_id", "channel", name="uq_review_reminders_order_channel"),
        CheckConstraint(_one_of("channel", REMINDER_CHANNELS), name="ck_review_reminders_channel"),
        CheckConstraint(_one_of("status", REMINDER_STATUSES), name="ck_review_reminders_status"),
        Index("ix_review_reminders_status_run_after", "status", "run_after"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"))
    # email / whatsapp
    channel: Mapped[str] = mapped_column(String(10))
    # pending / sent / skipped (nothing to ask, or nowhere to send it) / failed
    status: Mapped[str] = mapped_column(String(10), default="pending")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    # Not before this moment: later after a failed try, and a short lease while
    # one round has it.
    run_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    last_error: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
