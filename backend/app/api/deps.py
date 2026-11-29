from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer, OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import decode_access_token, decode_customer_access_token
from app.db.session import get_db
from app.models.customer import User

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")

DbSession = Annotated[Session, Depends(get_db)]


def _email_from_token(token: str) -> str | None:
    """The token subject, but only if it is still the configured admin."""
    try:
        payload = decode_access_token(token)
    except jwt.PyJWTError:
        return None

    # Admin tokens carry no "typ". Anything that does is a customer's token, and a
    # customer is never the admin, whatever its subject says.
    if payload.get("typ") is not None:
        return None

    email = payload.get("sub")
    if not email:
        return None

    # Changing ADMIN_EMAIL invalidates tokens issued for the old address.
    if email.strip().lower() != settings.ADMIN_EMAIL.strip().lower():
        return None

    return email


def get_current_admin(token: Annotated[str, Depends(oauth2_scheme)]) -> str:
    email = _email_from_token(token)
    if email is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return email


CurrentUser = Annotated[str, Depends(get_current_admin)]


# ---------------------------------------------------------------- customers

customer_scheme = HTTPBearer(auto_error=False)


def get_current_customer(
    db: DbSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(customer_scheme)],
) -> User:
    """
    The signed-in customer, from their access token.

    The account is looked up every time, so a blocked or deleted account stops
    working at once rather than when its token runs out.
    """
    public_id = decode_customer_access_token(credentials.credentials) if credentials else None
    user = (
        db.scalar(select(User).where(User.public_id == public_id)) if public_id else None
    )
    if user is None or user.status != "active":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Please sign in again",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


CurrentCustomer = Annotated[User, Depends(get_current_customer)]
