"""
The shop owner's signed-in browsers: the long refresh session behind each
short admin access token.

Built the way UserSession is for customers, and kept in its own table because
the admin is not a row in `users`: there is one admin, named by ADMIN_EMAIL on
the server. The email is stored on each session so that changing ADMIN_EMAIL
ends every session opened for the old address.
"""

from datetime import datetime, timezone

from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


class AdminSession(Base):
    """
    One browser signed in to the dashboard.

    Only a hash of the refresh token is kept, so a copy of the database signs
    nobody in. Setting revoked_at signs that browser out; setting it on every
    live row is "sign out everywhere".
    """

    __tablename__ = "admin_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    last_used_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    user_agent: Mapped[str] = mapped_column(String(300), default="")
    ip: Mapped[str] = mapped_column(String(64), default="")
