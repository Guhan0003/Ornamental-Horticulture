"""
Holding back whoever keeps getting customer sign-in wrong.

Two things are counted, in the sign_in_failures table:

- Wrong passwords, per email or phone (so one account can't be guessed at from
  many addresses) and per client address (so one client can't spray guesses
  across many accounts). A locked email or phone is shut out of password sign-in
  only: its owner can still sign in with a code, or reset the password.
- Code requests that sent nothing, per client address: a phone with no account
  behind it, or a blocked account, when signing in, or an email or phone already
  taken when signing up. Each says something about who shops here, so how many a
  client may ask about is capped. (An email with no account is sent an email
  saying so, which counts against the code limits in otp like a code.)

Counts live in the database, as in login_guard, because the API runs as serverless
functions: a counter in memory resets whenever a new instance answers.
"""

import hashlib
import hmac
import math
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.customer import SignInFailure

# Wrong passwords for one email or phone before it is locked. Low, because a real
# customer who forgot their password has "forgot password" one tap away.
MAX_PASSWORD_FAILURES_PER_ACCOUNT = 5
# Wrong passwords from one client address. Higher than per account, because
# many customers can share one address (a mobile network, an office).
MAX_PASSWORD_FAILURES_PER_IP = 20
# Code requests that sent nothing, from one client address.
MAX_EMPTY_CODE_REQUESTS_PER_IP = 20
# A count goes quiet this long after its last failure, and a lock lasts this long.
WINDOW = timedelta(minutes=15)

TOO_MANY_PASSWORDS = "Too many failed sign-in attempts."
TOO_MANY_CODES = "Too many codes asked for."


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime) -> datetime:
    # SQLite forgets the offset, so a value read back in development is naive.
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


# ---------------------------------------------------------------- keys


def password_ip_key(ip: str) -> str:
    return f"pw-ip:{ip[:64]}"


def password_account_key(destination: str) -> str:
    """
    The key for one normalised email or E.164 phone.

    An HMAC rather than the value itself, so this table names nobody, and keyed
    rather than a bare sha256, because every Indian mobile number can be hashed
    and looked up in minutes.
    """
    digest = hmac.new(
        settings.OTP_HASH_KEY.encode(), f"sign-in:{destination}".encode(), hashlib.sha256
    ).hexdigest()
    return f"pw-id:{digest}"


def empty_code_key(ip: str) -> str:
    return f"code-ip:{ip[:64]}"


# ---------------------------------------------------------------- checks


def check_not_locked(db: Session, keys: list[str], message: str) -> None:
    """A 429 with Retry-After if any of these keys is locked right now."""
    now = _now()
    longest = timedelta(0)
    for key in keys:
        row = db.get(SignInFailure, key)
        if row is not None and row.locked_until is not None:
            longest = max(longest, _as_utc(row.locked_until) - now)

    if longest.total_seconds() > 0:
        seconds = math.ceil(longest.total_seconds())
        minutes = max(1, math.ceil(seconds / 60))
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"{message} Try again in {minutes} minute{'s' if minutes != 1 else ''}.",
            headers={"Retry-After": str(seconds)},
        )


def record_failure(db: Session, limits: dict[str, int]) -> None:
    """
    Count one failure against each key, locking any key whose allowance is gone.
    `limits` maps each key to its allowance. Committed here, because the caller
    is about to refuse the request and nothing else from it will be saved.
    """
    now = _now()
    for key, limit in limits.items():
        row = db.get(SignInFailure, key)
        if row is None:
            row = SignInFailure(key=key, failures=1, last_failure_at=now)
            db.add(row)
        else:
            lock_ran_out = row.locked_until is not None and _as_utc(row.locked_until) <= now
            went_quiet = _as_utc(row.last_failure_at) < now - WINDOW
            # A served lockout, or a long quiet spell, earns a fresh allowance.
            row.failures = 1 if (lock_ran_out or went_quiet) else row.failures + 1
            row.last_failure_at = now
            row.locked_until = None
        if row.failures >= limit:
            row.locked_until = now + WINDOW

    # Write these rows before pruning, so the prune can't delete a pre-update row
    # from under a pending change.
    db.flush()
    _forget_stale(db, now, keep=list(limits))
    db.commit()


def forget(db: Session, keys: list[str]) -> None:
    """Clear these keys' history. The caller commits."""
    for key in keys:
        row = db.get(SignInFailure, key)
        if row is not None:
            db.delete(row)


def _forget_stale(db: Session, now: datetime, *, keep: list[str]) -> None:
    """
    Anyone can make this table grow, so rows that hold nothing back are cleared as
    we go. A row quiet for longer than the window is a spent count or a served
    lock, never a live one: a lock always runs from its own last failure.
    """
    db.query(SignInFailure).filter(
        SignInFailure.last_failure_at < now - WINDOW,
        SignInFailure.key.not_in(keep),
    ).delete(synchronize_session=False)
