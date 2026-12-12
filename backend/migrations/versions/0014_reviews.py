"""Reviews: what customers say about the plants they were sent

Three tables, shaped exactly like the models in app/models/review.py:

- `reviews`: the stars and the words, and whether the shop has published them.
  One per customer per plant. Every one starts `pending`, which nobody but the
  shop can see.
- `review_media`: the photos and video, and where each file is in the private
  store. Its foreign keys are SET NULL on purpose: a file must not lose its row
  before the file itself has been deleted.
- `review_reminders`: the email asking for a review, so each order is asked once.

And an index on `orders.delivered_at`, which the reminders look through every
minute for the orders that have just been delivered.

Nothing existing changes, so the migration is safe to run before the code that
uses it. Every constraint and index is named, so the downgrade finds them on
Postgres and SQLite alike. The downgrade drops the rows but cannot delete the
photos and videos from storage.

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-11
"""
from alembic import op
import sqlalchemy as sa

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "reviews",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("public_id", sa.String(length=32), nullable=False),
        sa.Column("source", sa.String(length=20), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("order_id", sa.Integer(), nullable=True),
        sa.Column("plant_id", sa.Integer(), nullable=True),
        sa.Column("plant_slug", sa.String(length=160), nullable=False),
        sa.Column("plant_name", sa.String(length=200), nullable=False),
        sa.Column("plant_image_url", sa.Text(), nullable=False),
        sa.Column("author_name", sa.String(length=120), nullable=False),
        sa.Column("author_city", sa.String(length=100), nullable=False),
        sa.Column("rating", sa.Integer(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_reviews_user_id", ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["order_id"], ["orders.id"], name="fk_reviews_order_id", ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["plant_id"], ["plants.id"], name="fk_reviews_plant_id", ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_reviews"),
        sa.UniqueConstraint("public_id", name="uq_reviews_public_id"),
        sa.UniqueConstraint("user_id", "plant_slug", name="uq_reviews_user_plant"),
        sa.CheckConstraint("rating BETWEEN 1 AND 5", name="ck_reviews_rating"),
        sa.CheckConstraint("revision > 0", name="ck_reviews_revision_positive"),
        sa.CheckConstraint(
            "status IN ('pending', 'published', 'hidden')", name="ck_reviews_status"
        ),
        sa.CheckConstraint("source IN ('order', 'whatsapp')", name="ck_reviews_source"),
    )
    op.create_index("ix_reviews_status_submitted_at", "reviews", ["status", "submitted_at"])
    op.create_index("ix_reviews_plant_slug_status", "reviews", ["plant_slug", "status"])
    op.create_index("ix_reviews_order_id", "reviews", ["order_id"])
    op.create_index("ix_reviews_plant_id", "reviews", ["plant_id"])

    op.create_table(
        "review_media",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("public_id", sa.String(length=32), nullable=False),
        sa.Column("review_id", sa.Integer(), nullable=True),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("plant_slug", sa.String(length=160), nullable=False),
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("storage_key", sa.String(length=200), nullable=False),
        sa.Column("content_type", sa.String(length=40), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("discarded_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["review_id"], ["reviews.id"], name="fk_review_media_review_id", ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_review_media_user_id", ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_review_media"),
        sa.UniqueConstraint("public_id", name="uq_review_media_public_id"),
        sa.UniqueConstraint("storage_key", name="uq_review_media_storage_key"),
        sa.CheckConstraint("kind IN ('photo', 'video')", name="ck_review_media_kind"),
        sa.CheckConstraint("status IN ('uploading', 'ready')", name="ck_review_media_status"),
        sa.CheckConstraint("size_bytes >= 0", name="ck_review_media_size_not_negative"),
    )
    op.create_index("ix_review_media_review_id", "review_media", ["review_id", "position"])
    op.create_index("ix_review_media_user_id", "review_media", ["user_id", "plant_slug"])
    op.create_index("ix_review_media_created_at", "review_media", ["created_at"])

    op.create_table(
        "review_reminders",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("order_id", sa.Integer(), nullable=False),
        sa.Column("channel", sa.String(length=10), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("run_after", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_error", sa.String(length=500), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["order_id"], ["orders.id"], name="fk_review_reminders_order_id", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_review_reminders"),
        sa.UniqueConstraint("order_id", "channel", name="uq_review_reminders_order_channel"),
        sa.CheckConstraint("channel IN ('email', 'whatsapp')", name="ck_review_reminders_channel"),
        sa.CheckConstraint(
            "status IN ('pending', 'sent', 'skipped', 'failed')", name="ck_review_reminders_status"
        ),
    )
    op.create_index(
        "ix_review_reminders_status_run_after", "review_reminders", ["status", "run_after"]
    )

    op.create_index("ix_orders_delivered_at", "orders", ["delivered_at"])


def downgrade() -> None:
    op.drop_index("ix_orders_delivered_at", table_name="orders")
    op.drop_index("ix_review_reminders_status_run_after", table_name="review_reminders")
    op.drop_table("review_reminders")
    op.drop_index("ix_review_media_created_at", table_name="review_media")
    op.drop_index("ix_review_media_user_id", table_name="review_media")
    op.drop_index("ix_review_media_review_id", table_name="review_media")
    op.drop_table("review_media")
    op.drop_index("ix_reviews_plant_id", table_name="reviews")
    op.drop_index("ix_reviews_order_id", table_name="reviews")
    op.drop_index("ix_reviews_plant_slug_status", table_name="reviews")
    op.drop_index("ix_reviews_status_submitted_at", table_name="reviews")
    op.drop_table("reviews")
