"""
Who a sign-in is: finding the account, or making one, and adding a verified
email or phone to an account already signed in.

Two rules run through all of it. An email or phone is only ever attached to an
account once someone has proved they hold it. And one email or phone is one
account: a second way in (Google after a code, say) joins the first account
rather than starting another.
"""

from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.customer import User, UserIdentity
from app.services.accounts import consent, otp
from app.services.accounts.google import GoogleProfile

TERMS_REQUIRED = "terms_required"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def sign_in_with_google(
    db: Session, profile: GoogleProfile, *, accept_terms: bool, ip: str
) -> tuple[User, bool]:
    """
    The account behind this Google sign-in, and whether it was made just now.

    Found by Google's own id first, because a person can change the email on
    their Google account without becoming someone else. Failing that, an
    account that already holds this email, verified, is joined to it.
    """
    identity = db.scalar(
        select(UserIdentity).where(
            UserIdentity.provider == "google",
            UserIdentity.provider_subject == profile.subject,
        )
    )
    if identity is not None:
        user = db.get(User, identity.user_id)
        _ensure_can_sign_in(user)
        return _signed_in(db, user), False

    user = db.scalar(select(User).where(User.email == profile.email))
    if user is not None:
        if user.email_verified_at is None:
            # Nobody has proved this email belongs to that account, so Google is
            # not allowed to walk into it either. A code sent to it settles it.
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This email is already on an account. Sign in with a code "
                "sent to it instead.",
            )
        _ensure_can_sign_in(user)
        _link_google(db, user, profile)
        return _signed_in(db, user), False

    _ensure_terms(accept_terms)
    user = User(
        name=profile.name,
        email=profile.email,
        email_verified_at=_now(),
        avatar_url=profile.picture,
    )
    _create(db, user, ip)
    _link_google(db, user, profile)
    return _signed_in(db, user), True


def sign_in_with_code(
    db: Session,
    *,
    channel: str,
    destination: str,
    code: str,
    accept_terms: bool,
    name: str,
    ip: str,
) -> tuple[User, bool]:
    """
    The account this code signs in to, made if there is none yet.

    The code is checked before anything else is said, so whether an account
    exists is only ever learned by someone who already holds the code.
    """
    destination = otp.normalize_destination(channel, destination)
    challenge = otp.check_code(db, purpose=otp.SIGN_IN, destination=destination, code=code)

    column = User.email if channel == "email" else User.phone_e164
    user = db.scalar(select(User).where(column == destination))
    is_new = user is None

    if user is None:
        # Asked before the code is used, so the shop can ask and send it again.
        _ensure_terms(accept_terms)
        user = User(name=name.strip()[:120])
        _mark_verified(user, channel, destination)
        _create(db, user, ip)
    else:
        _ensure_can_sign_in(user)
        # Signing in with a code to it proves the address, even if it was never
        # proved before.
        _mark_verified(user, channel, destination)

    otp.consume(challenge)
    return _signed_in(db, user), is_new


def send_verification(
    db: Session, user: User, *, channel: str, destination: str, ip: str
) -> int:
    """Send a code to an email or phone a signed-in customer wants to add."""
    destination = otp.normalize_destination(channel, destination)
    _ensure_not_taken(db, user, channel, destination)
    return otp.send_code(
        db,
        purpose=_verify_purpose(channel),
        channel=channel,
        destination=destination,
        ip=ip,
        user_id=user.id,
    )


def confirm_verification(
    db: Session, user: User, *, channel: str, destination: str, code: str
) -> User:
    """
    Put the proved email or phone on the account.

    Taken is checked again here, because someone else may have claimed it in
    the minutes between the code being sent and typed in.
    """
    destination = otp.normalize_destination(channel, destination)
    challenge = otp.check_code(
        db,
        purpose=_verify_purpose(channel),
        destination=destination,
        code=code,
        user_id=user.id,
    )
    _ensure_not_taken(db, user, channel, destination)
    _mark_verified(user, channel, destination)
    otp.consume(challenge)
    db.commit()
    return user


# ---------------------------------------------------------------- internals


def _create(db: Session, user: User, ip: str) -> None:
    """Add a new account and record that it agreed to the current terms."""
    db.add(user)
    # The consent rows need the account's id.
    db.flush()
    consent.record_current_consent(db, user, ip)


def _link_google(db: Session, user: User, profile: GoogleProfile) -> None:
    db.add(
        UserIdentity(
            user_id=user.id,
            provider="google",
            provider_subject=profile.subject,
            email_at_provider=profile.email,
        )
    )


def _signed_in(db: Session, user: User) -> User:
    user.last_login_at = _now()
    return user


def _mark_verified(user: User, channel: str, destination: str) -> None:
    now = _now()
    if channel == "email":
        user.email = destination
        user.email_verified_at = user.email_verified_at or now
    else:
        user.phone_e164 = destination
        user.phone_verified_at = user.phone_verified_at or now


def _ensure_can_sign_in(user: User | None) -> None:
    # Blocked and deleted get the same answer: neither is anyone else's business.
    if user is None or user.status != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="This account can't sign in"
        )


def _ensure_terms(accept_terms: bool) -> None:
    if not accept_terms:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": TERMS_REQUIRED,
                "message": "Please agree to the terms and privacy policy to create "
                "your account.",
            },
        )


def _ensure_not_taken(db: Session, user: User, channel: str, destination: str) -> None:
    column = User.email if channel == "email" else User.phone_e164
    holder = db.scalar(
        select(User).where(column == destination, User.id != user.id, User.status != "deleted")
    )
    if holder is not None:
        what = "email" if channel == "email" else "phone number"
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"That {what} is already on another account.",
        )


def _verify_purpose(channel: str) -> str:
    return otp.VERIFY_EMAIL if channel == "email" else otp.VERIFY_PHONE
