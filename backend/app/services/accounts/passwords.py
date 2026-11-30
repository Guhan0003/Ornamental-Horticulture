"""
The customer password rule, and checking a password without giving anything away.

The rule is length only: 8 characters at least, and no more than bcrypt's 72
bytes, counted in UTF-8 so a password in Tamil or with emoji is measured as
bcrypt will see it. Anything longer would be cut short silently, so it is refused.
"""

import secrets
from functools import lru_cache

from fastapi import HTTPException, status

from app.core.security import MAX_PASSWORD_BYTES, hash_password, verify_password

MIN_PASSWORD_CHARACTERS = 8
PASSWORD_RULE = "Use 8 to 72 characters for your password."


def check_rule(password: str) -> None:
    """A 422 with the rule, if this password breaks it."""
    if (
        len(password) < MIN_PASSWORD_CHARACTERS
        or len(password.encode("utf-8")) > MAX_PASSWORD_BYTES
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=PASSWORD_RULE
        )


def new_hash(password: str) -> str:
    check_rule(password)
    return hash_password(password)


def matches(password: str, stored_hash: str | None) -> bool:
    """
    True only if this password is the one behind `stored_hash`.

    Always spends one bcrypt check, even with no hash to check against or a
    password too long to be anyone's, so how long the answer takes says nothing
    about whether the account exists or has a password.
    """
    usable = len(password.encode("utf-8")) <= MAX_PASSWORD_BYTES
    if stored_hash is None or not usable:
        verify_password("not-a-password", _stand_in_hash())
        return False
    return verify_password(password, stored_hash)


@lru_cache(maxsize=1)
def _stand_in_hash() -> str:
    # Made once per process, with bcrypt's usual cost, so it takes as long to
    # check as a real customer's hash does.
    return hash_password(secrets.token_urlsafe(16))
