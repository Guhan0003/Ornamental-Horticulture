import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, DbSession
from app.core.config import settings
from app.core.security import authenticate, create_access_token
from app.models.admin_session import AdminSession
from app.schemas.auth import AdminIdentity, Token
from app.services import login_guard

router = APIRouter()

# Not the customer's sw_refresh, so the two kinds of sign-in can never be
# mistaken for one another, and a customer signing out cannot end the owner's.
COOKIE_NAME = "sw_admin"
# Sent only to the routes that read it. Every other request carries the bearer
# access token instead.
COOKIE_PATH = f"{settings.API_V1_PREFIX}/auth"

SIGN_IN_AGAIN = "Please sign in again"

AdminCookie = Annotated[str | None, Cookie(alias=COOKIE_NAME)]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime) -> datetime:
    # SQLite forgets the offset, so a value read back in development is naive.
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _lifetime() -> timedelta:
    return timedelta(days=settings.ADMIN_SESSION_DAYS)


def _start_session(db: Session, email: str, request: Request) -> str:
    """Open a session for this browser and return its refresh token. The caller commits."""
    token = secrets.token_urlsafe(32)
    db.add(
        AdminSession(
            email=email,
            token_hash=_hash(token),
            expires_at=_now() + _lifetime(),
            user_agent=request.headers.get("user-agent", "")[:300],
            ip=login_guard.client_key(request)[:64],
        )
    )
    return token


def _live_session(db: Session, token: str | None) -> AdminSession:
    session = (
        db.scalar(select(AdminSession).where(AdminSession.token_hash == _hash(token)))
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


def _rotate(db: Session, token: str | None) -> tuple[str, str]:
    """
    Swap a live refresh token for a new one; return the admin's email and the new token.

    The expiry is deliberately not pushed out, unlike a customer's. A customer
    who keeps coming back stays signed in; the owner signs in again once every
    ADMIN_SESSION_DAYS, so a stolen cookie that is kept refreshed still cannot
    outlive the week.
    """
    session = _live_session(db, token)
    if session.email.strip().lower() != settings.ADMIN_EMAIL.strip().lower():
        # ADMIN_EMAIL changed since this browser signed in: it is signed out for good.
        session.revoked_at = _now()
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=SIGN_IN_AGAIN)

    new_token = secrets.token_urlsafe(32)
    session.token_hash = _hash(new_token)
    session.last_used_at = _now()
    db.commit()
    return session.email, new_token


def _set_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=int(_lifetime().total_seconds()),
        path=COOKIE_PATH,
        httponly=True,
        # Lax still goes with a top-level visit back from a link, and not with a
        # form posted from someone else's site.
        samesite="lax",
        # Local development is plain http, where a Secure cookie is never sent.
        secure=settings.is_production,
    )


def _clear_cookie(response: Response) -> None:
    response.delete_cookie(
        COOKIE_NAME,
        path=COOKIE_PATH,
        httponly=True,
        samesite="lax",
        secure=settings.is_production,
    )


@router.post("/login", response_model=Token)
def login(
    request: Request,
    db: DbSession,
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
):
    client = login_guard.client_key(request)
    # A locked-out client is turned away before the password is looked at.
    login_guard.check_not_locked(db, client)

    if not authenticate(form.username, form.password):
        login_guard.record_failure(db, client)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    login_guard.record_success(db, client)
    email = form.username.strip().lower()
    refresh_token = _start_session(db, email, request)
    db.commit()

    answer = JSONResponse(Token(access_token=create_access_token(email)).model_dump())
    _set_cookie(answer, refresh_token)
    return answer


@router.post("/refresh", response_model=Token)
def refresh(db: DbSession, sw_admin: AdminCookie = None):
    try:
        email, token = _rotate(db, sw_admin)
    except HTTPException as refused:
        # A cookie that no longer works is cleared, so the browser stops sending it.
        failed = JSONResponse({"detail": refused.detail}, status_code=refused.status_code)
        _clear_cookie(failed)
        return failed

    answer = JSONResponse(Token(access_token=create_access_token(email)).model_dump())
    _set_cookie(answer, token)
    return answer


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(db: DbSession, sw_admin: AdminCookie = None):
    """Sign this browser out. A missing or unknown cookie is already signed out."""
    if sw_admin:
        session = db.scalar(
            select(AdminSession).where(AdminSession.token_hash == _hash(sw_admin))
        )
        if session is not None and session.revoked_at is None:
            session.revoked_at = _now()
            db.commit()
    answer = Response(status_code=status.HTTP_204_NO_CONTENT)
    _clear_cookie(answer)
    return answer


@router.post("/logout-all", status_code=status.HTTP_204_NO_CONTENT)
def logout_everywhere(email: CurrentUser, db: DbSession):
    """Sign out every browser. Access tokens already out run on for minutes at most."""
    db.execute(
        update(AdminSession)
        .where(AdminSession.email == email.strip().lower(), AdminSession.revoked_at.is_(None))
        .values(revoked_at=_now())
    )
    db.commit()
    answer = Response(status_code=status.HTTP_204_NO_CONTENT)
    _clear_cookie(answer)
    return answer


@router.get("/me", response_model=AdminIdentity)
def read_current_user(email: CurrentUser):
    return AdminIdentity(email=email)
