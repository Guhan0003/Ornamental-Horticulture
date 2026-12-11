"""The shop owner's refresh sessions, so a dashboard sign-in can be revoked

One table, shaped exactly like app/models/admin_session.py:

- `admin_sessions`: one browser signed in to the dashboard. Until now the admin
  login handed out a single bearer token and kept no record of it, so a leaked
  token could not be cancelled before it ran out. It is now a short access token
  plus a refresh session kept here, which is what can be revoked.

Only the sha256 of the refresh token is stored, so a copy of the database signs
nobody in, and `token_hash` is unique because a refresh names exactly one row.
The owner's email is stored on each row rather than pointing at `users`, because
the admin is not a customer account: it is the single login set on the server.
Rows are never deleted by the app; revoking sets `revoked_at`.

Purely additive: nothing existing reads this table, and the old admin tokens
keep working until they expire (30 minutes now). Every index is named, so the
downgrade can find them on Postgres and SQLite alike. No server defaults, as in
0008: rows are written through the model.

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-11
"""
from alembic import op
import sqlalchemy as sa

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def _timestamp(name: str, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "admin_sessions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        _timestamp("created_at"),
        _timestamp("last_used_at"),
        _timestamp("expires_at"),
        _timestamp("revoked_at", nullable=True),
        sa.Column("user_agent", sa.String(length=300), nullable=False),
        sa.Column("ip", sa.String(length=64), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_admin_sessions"),
    )
    op.create_index("ix_admin_sessions_email", "admin_sessions", ["email"])
    op.create_index(
        "ix_admin_sessions_token_hash", "admin_sessions", ["token_hash"], unique=True
    )


def downgrade() -> None:
    op.drop_index("ix_admin_sessions_token_hash", table_name="admin_sessions")
    op.drop_index("ix_admin_sessions_email", table_name="admin_sessions")
    op.drop_table("admin_sessions")
