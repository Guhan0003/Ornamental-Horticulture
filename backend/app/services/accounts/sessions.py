"""
Signed-in devices: the long refresh session behind each short access token.

The refresh token lives in an HttpOnly cookie, out of reach of the page's own
scripts, and only its sha256 is stored, so a copy of the database signs nobody
in. Every refresh swaps the token for a new one, so a token copied off a device
works at most until that device next refreshes.
"""

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Request, Response, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import create_customer_access_token
from app.models.customer import User, UserSession
from app.services.login_guard import client_key

COOKIE_NAME = "sw_refresh"
# Sent only to the sign-in routes, which are the only ones that read it. Every
# other request carries the bearer access token instead.
COOKIE_PATH = f"{settings.API_V1_PREFIX}/account/auth"

SIGN_IN_AGAIN = "Please sign in again"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime) -> datetime:
    # SQLite forgets the offset, so a value read back in development is naive.
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _lifetime() -> timedelta:
    return timedelta(days=settings.CUSTOMER_SESSION_DAYS)


def start(db: Session, user: User, request: Request) -> str:
    """Open a session for this device and return its refresh token. The caller commits."""
    token = secrets.token_urlsafe(32)
    db.add(
        UserSession(
            user_id=user.id,
            token_hash=_hash(token),
            expires_at=_now() + _lifetime(),
            user_agent=request.headers.get("user-agent", "")[:300],
            ip=client_key(request)[:64],
        )
    )
    return token


def rotate(db: Session, token: str | None) -> tuple[User, str]:
    """
    Swap a live refresh token for a new one and return its customer.

    Each use pushes the expiry out again, so a customer who keeps coming back
    stays signed in, and one who goes quiet for CUSTOMER_SESSION_DAYS does not.
    """
    session = _live_session(db, token)
    user = db.get(User, session.user_id)
    if user is None or user.status != "active":
        # The device is signed out for good, not just turned away this once.
        session.revoked_at = _now()
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="This account can't sign in"
        )

    new_token = secrets.token_urlsafe(32)
    now = _now()
    session.token_hash = _hash(new_token)
    session.last_used_at = now
    session.expires_at = now + _lifetime()
    db.commit()
    return user, new_token


def revoke(db: Session, token: str | None) -> None:
    """Sign this device out. A missing or unknown token is already signed out."""
    if not token:
        return
    session = db.scalar(select(UserSession).where(UserSession.token_hash == _hash(token)))
    if session is not None and session.revoked_at is None:
        session.revoked_at = _now()
        db.commit()


def revoke_all(db: Session, user: User) -> None:
    """Sign out every device. Access tokens already out run on for minutes at most."""
    end_all(db, user)
    db.commit()


def end_all(db: Session, user: User) -> None:
    """
    revoke_all without the commit, for a caller that signs every device out as
    one part of a bigger change (a new password) and commits it all at once.
    """
    db.execute(
        update(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=_now())
    )


def access_token_for(user: User) -> tuple[str, int]:
    """A fresh access token and the seconds it lasts."""
    return (
        create_customer_access_token(user.public_id),
        settings.CUSTOMER_ACCESS_TOKEN_MINUTES * 60,
    )


def set_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=int(_lifetime().total_seconds()),
        path=COOKIE_PATH,
        httponly=True,
        # Lax still goes with a top-level visit back from Google or a link in an
        # email, and not with a form posted from someone else's site.
        samesite="lax",
        # Local development is plain http, where a Secure cookie is never sent.
        secure=settings.is_production,
    )


def clear_cookie(response: Response) -> None:
    response.delete_cookie(
        COOKIE_NAME,
        path=COOKIE_PATH,
        httponly=True,
        samesite="lax",
        secure=settings.is_production,
    )


def _live_session(db: Session, token: str | None) -> UserSession:
    session = (
        db.scalar(select(UserSession).where(UserSession.token_hash == _hash(token)))
        if token
        else None
    )
    if (
        session is None
        or session.revoked_at is not None
        or _as_utc(session.expires_at) <= _now()
    ):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=SIGN_IN_AGAIN)
    return session
