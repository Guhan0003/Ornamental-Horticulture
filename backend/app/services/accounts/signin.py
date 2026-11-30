"""
Who a sign-in is: making an account, finding one by password, code or Google,
resetting a password, and adding a verified email or phone to an account already
signed in.

Three rules run through all of it. An email or phone is only ever attached to an
account once someone has proved they hold it, which is why signing up takes a
code to both. One email or phone is one account: a second way in (Google after a
password, say) joins the first account rather than starting another. And only
signing up makes an account: a code or a password only ever finds one.
"""

from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.customer import OtpChallenge, User, UserIdentity
from app.services.accounts import consent, otp, passwords, sessions, sign_in_guard
from app.services.accounts.google import GoogleProfile

TERMS_REQUIRED = "terms_required"
ACCOUNT_EXISTS = "account_exists"
WRONG_EMAIL_CODE = "wrong_email_code"
WRONG_PHONE_CODE = "wrong_phone_code"

MAX_NAME_LENGTH = 120
NAME_REQUIRED = "Enter your name."
BAD_IDENTIFIER = "Enter your email or 10-digit mobile number."
# One answer for a wrong password, an unknown account, an account with no password
# and a blocked one, so a guesser learns nothing about which.
NO_MATCH = "That email or mobile number and password don't match."


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------- codes


def request_code(db: Session, *, purpose: str, channel: str, destination: str, ip: str) -> int:
    """
    Send a sign-in, sign-up or reset code, and return the seconds before another
    may be asked for.

    A sign-in or reset code goes only to an email or phone with an account behind
    it, and the answer is the same when there is none, so these can't be used to
    find out who shops here. An email with no account is told so instead, by an
    email that counts against the same limits as a code; a phone with none is
    sent nothing. Signing up has to say "you already have an account", so what it
    can be asked about is capped per client instead.
    """
    # Before anything is looked up, so that a channel with no real sender yet
    # answers the same for every address, with an account or without.
    otp.require_a_real_sender(channel)
    destination = otp.normalize_destination(channel, destination)
    # Waited out by every request, for an address with an account or without, so
    # that the lock itself gives nothing away.
    sign_in_guard.check_not_locked(
        db, [sign_in_guard.empty_code_key(ip)], sign_in_guard.TOO_MANY_CODES
    )
    holder = _holder(db, channel, destination)

    if purpose == otp.SIGN_UP:
        if holder is not None:
            _count_empty_request(db, ip)
            raise _account_exists(channel)
    elif holder is None and channel == "email":
        # No account, or a deleted one (whose email went with it). Only the
        # inbox's owner reads the answer, so it can say so and point to signing
        # up, and the API's answer stays the same as for a code.
        return otp.send_no_account(db, purpose=purpose, destination=destination, ip=ip)
    elif holder is None or holder.status != "active":
        # A phone with no account, or a blocked account: the same limits as a
        # real send, then nothing, no message and no row. A text that isn't a
        # code would need its own approved template.
        otp.check_limits(db, destination, ip)
        _count_empty_request(db, ip)
        return settings.OTP_RESEND_SECONDS

    return otp.send_code(db, purpose=purpose, channel=channel, destination=destination, ip=ip)


def sign_up(
    db: Session,
    *,
    name: str,
    email: str,
    phone: str,
    password: str,
    email_code: str,
    phone_code: str,
    accept_terms: bool,
    ip: str,
) -> User:
    """
    Make a new account, once both its email and its phone are proved.

    Everything a customer can fix by retyping is checked before either code is
    used, and neither code is used up unless both pass, so a mistake never costs
    a fresh code.
    """
    name = name.strip()
    if not name or len(name) > MAX_NAME_LENGTH:
        raise _unprocessable(NAME_REQUIRED)
    email = otp.normalize_destination("email", email)
    phone = otp.normalize_destination("phone", phone)
    passwords.check_rule(password)
    _ensure_terms(accept_terms)

    email_challenge = _check_sign_up_code(db, email, email_code, WRONG_EMAIL_CODE)
    phone_challenge = _check_sign_up_code(db, phone, phone_code, WRONG_PHONE_CODE)

    # Someone may have taken either in the minutes since the codes were sent.
    for channel, destination in (("email", email), ("phone", phone)):
        if _holder(db, channel, destination) is not None:
            raise _account_exists(channel)

    user = User(name=name, password_hash=passwords.new_hash(password))
    _mark_verified(user, "email", email)
    _mark_verified(user, "phone", phone)
    try:
        _create(db, user, ip)
    except IntegrityError:
        # Taken in the instant between the check above and this write.
        db.rollback()
        taken = "email" if _holder(db, "email", email) is not None else "phone"
        raise _account_exists(taken) from None

    otp.consume(email_challenge)
    otp.consume(phone_challenge)
    return _signed_in(db, user)


def sign_in_with_code(
    db: Session, *, channel: str, destination: str, code: str
) -> User:
    """
    The account this code signs in to.

    A code never makes an account. The code is checked before anything else is
    said, and a good code with no account behind it gets the same answer as a
    bad one.
    """
    destination = otp.normalize_destination(channel, destination)
    challenge = otp.check_code(db, purpose=otp.SIGN_IN, destination=destination, code=code)

    user = _holder(db, channel, destination, include_deleted=True)
    if user is None:
        raise otp.wrong_code()
    _ensure_can_sign_in(user)
    # Signing in with a code to it proves the address, even if it was never
    # proved before.
    _mark_verified(user, channel, destination)
    otp.consume(challenge)
    return _signed_in(db, user)


# ---------------------------------------------------------------- passwords


def sign_in_with_password(db: Session, *, identifier: str, password: str, ip: str) -> User:
    """
    The account this email or mobile number and password sign in to.

    Wrong guesses are counted per client and per email or phone, whether or not
    an account is behind it, so a lockout says nothing about who shops here.
    """
    channel, destination = _parse_identifier(identifier)
    ip_key = sign_in_guard.password_ip_key(ip)
    account_key = sign_in_guard.password_account_key(destination)
    sign_in_guard.check_not_locked(db, [ip_key, account_key], sign_in_guard.TOO_MANY_PASSWORDS)

    user = _holder(db, channel, destination)
    usable = user is not None and user.status == "active"
    if not passwords.matches(password, user.password_hash if usable else None):
        sign_in_guard.record_failure(
            db,
            {
                ip_key: sign_in_guard.MAX_PASSWORD_FAILURES_PER_IP,
                account_key: sign_in_guard.MAX_PASSWORD_FAILURES_PER_ACCOUNT,
            },
        )
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=NO_MATCH)

    sign_in_guard.forget(db, [account_key])
    return _signed_in(db, user)


def reset_password(
    db: Session, *, channel: str, destination: str, code: str, password: str
) -> User:
    """
    Set a new password with a code sent to the account's email or phone, and sign
    every other device out: whoever knew the old password is shut out with it.
    """
    passwords.check_rule(password)
    destination = otp.normalize_destination(channel, destination)
    challenge = otp.check_code(
        db, purpose=otp.RESET_PASSWORD, destination=destination, code=code
    )

    user = _holder(db, channel, destination, include_deleted=True)
    if user is None:
        raise otp.wrong_code()
    _ensure_can_sign_in(user)

    user.password_hash = passwords.new_hash(password)
    _mark_verified(user, channel, destination)
    otp.consume(challenge)
    sessions.end_all(db, user)
    # Proving the address is enough to be let back in: lift any password lockout.
    sign_in_guard.forget(
        db,
        [
            sign_in_guard.password_account_key(value)
            for value in (user.email, user.phone_e164)
            if value
        ],
    )
    return _signed_in(db, user)


# ---------------------------------------------------------------- Google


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


# ---------------------------------------------------------------- adding an email or phone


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


def _holder(
    db: Session, channel: str, destination: str, *, include_deleted: bool = False
) -> User | None:
    """The account holding this normalised email or phone, if any."""
    column = User.email if channel == "email" else User.phone_e164
    query = select(User).where(column == destination)
    if not include_deleted:
        query = query.where(User.status != "deleted")
    return db.scalar(query)


def _parse_identifier(identifier: str) -> tuple[str, str]:
    """An email if it has an @ in it, otherwise an Indian mobile number."""
    channel = "email" if "@" in identifier else "phone"
    try:
        return channel, otp.normalize_destination(channel, identifier)
    except HTTPException:
        raise _unprocessable(BAD_IDENTIFIER) from None


def _check_sign_up_code(
    db: Session, destination: str, code: str, wrong: str
) -> OtpChallenge:
    """The sign-up code for this destination, or a 400 naming which box was wrong."""
    try:
        return otp.check_code(db, purpose=otp.SIGN_UP, destination=destination, code=code)
    except HTTPException as refused:
        raise HTTPException(
            status_code=refused.status_code,
            detail={"code": wrong, "message": otp.WRONG_CODE},
        ) from None


def _count_empty_request(db: Session, ip: str) -> None:
    sign_in_guard.record_failure(
        db, {sign_in_guard.empty_code_key(ip): sign_in_guard.MAX_EMPTY_CODE_REQUESTS_PER_IP}
    )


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


def _account_exists(channel: str) -> HTTPException:
    what = "email" if channel == "email" else "mobile number"
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail={
            "code": ACCOUNT_EXISTS,
            "message": f"There's already an account with this {what}. Sign in instead.",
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


def _unprocessable(message: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=message)


def _verify_purpose(channel: str) -> str:
    return otp.VERIFY_EMAIL if channel == "email" else otp.VERIFY_PHONE
