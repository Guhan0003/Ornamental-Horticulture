"""
One-time codes: making them, sending them, limiting them, checking them.

A code is never stored, only an HMAC of it keyed with OTP_HASH_KEY, so a copy of
the database cannot be tried against six-digit guesses without the key as well.
The limits are counted from the otp_challenges rows themselves, for the same
reason login_guard counts in the database: the API runs as serverless functions,
and a counter in memory forgets.
"""

import hashlib
import hmac
import logging
import math
import secrets
from datetime import datetime, timedelta, timezone

from email_validator import EmailNotValidError, validate_email
from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.customer import OtpChallenge
from app.services.accounts.contact import normalize_email, normalize_indian_phone
from app.services.accounts.otp_email import build_code_email, build_no_account_email
from app.services.providers import get_email_sender, get_phone_otp_sender
from app.services.providers.errors import DeliveryFailed

logger = logging.getLogger("stomatalworld.otp")

# Codes per destination and per client address in any one hour. The first stops
# one inbox or phone being flooded; the second stops one client flooding many.
MAX_CODES_PER_DESTINATION_PER_HOUR = 5
MAX_CODES_PER_IP_PER_HOUR = 20
# The two above are per sender, and neither bounds the total: someone spreading
# requests over many addresses and many phones stays under both and still runs up
# the bill. So all codes together are capped too, by settings.OTP_MAX_PER_HOUR.
LIMIT_WINDOW = timedelta(hours=1)
# Rows older than this hold nothing back (the limits look one hour back and a
# code lives minutes), so they are cleared as new codes are sent.
KEEP_ROWS_FOR = timedelta(days=1)

SIGN_IN = "sign_in"
# Proving an email or phone before the account that will hold it exists.
SIGN_UP = "sign_up"
RESET_PASSWORD = "reset_password"
VERIFY_EMAIL = "verify_email"
VERIFY_PHONE = "verify_phone"
# Not a code: the email sent instead of one when a sign-in or reset code is asked
# for an email with no account. Its row is written so it counts against the same
# limits as a code, and its hash is of a random token nobody is ever sent, so it
# can never be answered (check_code also only ever looks at its own purpose).
NO_ACCOUNT = "no_account"

# One answer for a wrong, expired, used or exhausted code, so a guesser learns
# nothing about which.
WRONG_CODE = "That code isn't right, or it has expired. Ask for a new one."


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime) -> datetime:
    # SQLite forgets the offset, so a value read back in development is naive.
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def normalize_destination(channel: str, destination: str) -> str:
    """
    The lowercased email or E.164 phone, or a 422 with a sentence the shop can show.

    The email check is syntax only: whether the address really receives mail is
    what the code itself finds out.
    """
    if channel == "email":
        try:
            validate_email(destination.strip(), check_deliverability=False)
        except EmailNotValidError:
            raise _unprocessable("Enter a valid email address.") from None
        return normalize_email(destination)

    phone = normalize_indian_phone(destination)
    if phone is None:
        raise _unprocessable("Enter a 10-digit Indian mobile number.")
    return phone


def require_a_real_sender(channel: str) -> None:
    """
    In production, a 503 for a channel whose sender is still the console
    stand-in, which would print the customer's code into the server logs.

    Production may start with either sender still `console` (customers sign in
    with Google for now), so this is what keeps codes out of the logs. Asked
    before anything is counted or stored.
    """
    if not settings.is_production:
        return
    if channel == "email" and settings.EMAIL_PROVIDER == "console":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Sign-in codes by email aren't available yet.",
        )
    if channel == "phone" and settings.PHONE_OTP_PROVIDER == "console":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Sign-in codes by mobile aren't available yet.",
        )


def stored_channel(channel: str) -> str:
    """What carried the code: email, whatsapp or sms. The console stand-in counts as sms."""
    if channel == "email":
        return "email"
    return "whatsapp" if settings.PHONE_OTP_PROVIDER == "whatsapp" else "sms"


def send_code(
    db: Session,
    *,
    purpose: str,
    channel: str,
    destination: str,
    ip: str,
    user_id: int | None = None,
) -> int:
    """
    Send a fresh code to an already-normalised destination, and return the
    seconds before another may be asked for.

    The row is written only once the provider has taken the message, so a
    failed send leaves no code behind that could be guessed at, and does not
    count against the customer's limits either.
    """
    require_a_real_sender(channel)
    now = _now()
    check_limits(db, destination, ip, now)

    code = _new_code()
    carrier = stored_channel(channel)
    try:
        _deliver(channel, destination, code, purpose)
    except DeliveryFailed:
        raise _send_failed() from None

    _record(db, purpose, carrier, destination, code, ip, now, user_id=user_id)
    return settings.OTP_RESEND_SECONDS


def send_no_account(db: Session, *, purpose: str, destination: str, ip: str) -> int:
    """
    Tell an already-normalised email that it has no account, in place of the
    sign-in or reset code asked for, and return the same seconds a code would.

    It goes through everything a code does: the same limits first, the same 503
    if the provider fails, and a row once it is sent. So an inbox can't be
    flooded with these any more than with codes, and the cooldown that follows
    is the same whether or not there is an account.
    """
    require_a_real_sender("email")
    now = _now()
    check_limits(db, destination, ip, now)

    email = build_no_account_email(
        purpose, settings.PUBLIC_SITE_URL, production=settings.is_production
    )
    try:
        get_email_sender().send(destination, email.subject, email.text, html=email.html)
    except DeliveryFailed:
        raise _send_failed() from None

    _record(db, NO_ACCOUNT, "email", destination, secrets.token_hex(32), ip, now)
    return settings.OTP_RESEND_SECONDS


def check_code(
    db: Session,
    *,
    purpose: str,
    destination: str,
    code: str,
    user_id: int | None = None,
) -> OtpChallenge:
    """
    The challenge this code answers, or a 400.

    It is not consumed here: the caller does that in the same commit as whatever
    the code unlocks, so a request that stops halfway (a new account without the
    terms agreed, say) leaves the code usable for the retry.

    Only the newest live code counts. Each wrong guess is written down at once,
    and at OTP_MAX_ATTEMPTS the code is dead.
    """
    challenge = _newest_live(db, purpose, destination, user_id)
    if challenge is None or challenge.attempts >= settings.OTP_MAX_ATTEMPTS:
        raise wrong_code()

    expected = _hash(purpose, challenge.channel, destination, code.strip())
    if not hmac.compare_digest(expected, challenge.code_hash):
        challenge.attempts += 1
        db.commit()
        raise wrong_code()

    return challenge


def consume(challenge: OtpChallenge) -> None:
    """Mark a code used. The caller commits."""
    challenge.consumed_at = _now()


# ---------------------------------------------------------------- internals


def _record(
    db: Session,
    purpose: str,
    carrier: str,
    destination: str,
    code: str,
    ip: str,
    now: datetime,
    *,
    user_id: int | None = None,
) -> None:
    """Write down what was just sent, clear out old rows, and commit."""
    db.add(
        OtpChallenge(
            channel=carrier,
            destination=destination,
            purpose=purpose,
            code_hash=_hash(purpose, carrier, destination, code),
            expires_at=now + timedelta(minutes=settings.OTP_TTL_MINUTES),
            ip=ip[:64],
            user_id=user_id,
            created_at=now,
        )
    )
    _forget_stale(db, now)
    db.commit()


def _new_code() -> str:
    return str(secrets.randbelow(10**settings.OTP_LENGTH)).zfill(settings.OTP_LENGTH)


def _hash(purpose: str, channel: str, destination: str, code: str) -> str:
    # Purpose and destination are in the message so a code sent to sign in can't
    # be replayed to verify, or a hash copied from one row match another.
    message = f"{purpose}:{channel}:{destination}:{code}".encode()
    return hmac.new(settings.OTP_HASH_KEY.encode(), message, hashlib.sha256).hexdigest()


def _newest_live(
    db: Session, purpose: str, destination: str, user_id: int | None
) -> OtpChallenge | None:
    query = select(OtpChallenge).where(
        OtpChallenge.destination == destination,
        OtpChallenge.purpose == purpose,
        OtpChallenge.consumed_at.is_(None),
        OtpChallenge.expires_at > _now(),
    )
    if user_id is not None:
        query = query.where(OtpChallenge.user_id == user_id)
    return db.scalar(query.order_by(OtpChallenge.created_at.desc(), OtpChallenge.id.desc()))


def check_limits(db: Session, destination: str, ip: str, now: datetime | None = None) -> None:
    """
    Refuse with a 429 before a code is made, if this one would be one too many.
    Also run when no code is going out at all, so that answer comes the same way.
    """
    now = now or _now()
    latest = db.scalar(
        select(func.max(OtpChallenge.created_at)).where(
            OtpChallenge.destination == destination
        )
    )
    if latest is not None:
        ready_at = _as_utc(latest) + timedelta(seconds=settings.OTP_RESEND_SECONDS)
        if ready_at > now:
            raise _too_many(ready_at - now)

    _check_hourly(
        db, OtpChallenge.destination == destination, MAX_CODES_PER_DESTINATION_PER_HOUR, now
    )
    _check_hourly(db, OtpChallenge.ip == ip[:64], MAX_CODES_PER_IP_PER_HOUR, now)
    # Last, on purpose. The cooldown and the two per-sender limits are the
    # ordinary refusals, each one a single customer's or client's doing, and they
    # should win so that a person who has simply asked too often is told so
    # without the shop's alarm going off. This count is also the widest query of
    # the four, so the cheaper ones get to turn a request away before it runs.
    _check_global(db, now)


def _check_hourly(db: Session, condition, limit: int, now: datetime) -> None:
    count, oldest = db.execute(
        select(func.count(), func.min(OtpChallenge.created_at)).where(
            condition, OtpChallenge.created_at > now - LIMIT_WINDOW
        )
    ).one()
    if count >= limit:
        # The allowance comes back when the oldest code in the window ages out.
        raise _too_many(_as_utc(oldest) + LIMIT_WINDOW - now)


def _check_global(db: Session, now: datetime) -> None:
    """
    Refuse once every code sent to anyone in the last hour reaches the ceiling.

    Each code by WhatsApp or SMS costs the shop money, and the per-sender limits
    do not add up to a bound. Unlike them, hitting this is never ordinary: an
    ordinary day stays far under it, so it means either someone is spreading
    requests across many addresses and phones to run up the bill, or something
    is asking for codes in a loop. Hence the ERROR, which lands in the systemd
    journal where the owner will see it. It repeats for every refused request,
    which is what shows the attack is still going.
    """
    limit = settings.OTP_MAX_PER_HOUR
    count, oldest = db.execute(
        select(func.count(), func.min(OtpChallenge.created_at)).where(
            OtpChallenge.created_at > now - LIMIT_WINDOW
        )
    ).one()
    if count >= limit:
        wait = _as_utc(oldest) + LIMIT_WINDOW - now
        logger.error(
            "One-time code ceiling reached: %d codes in the last hour, limit %d "
            "(OTP_MAX_PER_HOUR). Refusing all new codes for up to %d more seconds. "
            "Either someone is spreading requests across many IPs and numbers, or "
            "something is looping; look at the recent otp_challenges rows.",
            count,
            limit,
            max(1, math.ceil(wait.total_seconds())),
        )
        raise _too_many(wait)


def _deliver(channel: str, destination: str, code: str, purpose: str) -> None:
    if channel == "phone":
        get_phone_otp_sender().send_code(destination, code)
        return

    email = build_code_email(
        code,
        purpose,
        settings.OTP_TTL_MINUTES,
        settings.PUBLIC_SITE_URL,
        production=settings.is_production,
    )
    get_email_sender().send(destination, email.subject, email.text, html=email.html)


def _forget_stale(db: Session, now: datetime) -> None:
    """
    Anyone can make this table grow by asking for codes, so rows that can no
    longer be used or counted are cleared out as we go.
    """
    db.query(OtpChallenge).filter(
        OtpChallenge.created_at < now - KEEP_ROWS_FOR
    ).delete(synchronize_session=False)


def wrong_code() -> HTTPException:
    # Also raised by signin for a code that checks out but leads to no account,
    # so that case reads exactly like a bad guess.
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=WRONG_CODE)


def _send_failed() -> HTTPException:
    # The same for a code and for the no-account email, so a failure gives
    # nothing away either.
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="We couldn't send the code just now. Please try again.",
    )


def _unprocessable(message: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=message)


def _too_many(wait: timedelta) -> HTTPException:
    seconds = max(1, math.ceil(wait.total_seconds()))
    minutes = max(1, math.ceil(seconds / 60))
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=f"Too many codes asked for. Try again in {minutes} "
        f"minute{'s' if minutes != 1 else ''}.",
        headers={"Retry-After": str(seconds)},
    )
