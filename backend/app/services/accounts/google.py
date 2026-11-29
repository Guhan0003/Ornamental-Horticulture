"""
Checking a "Continue with Google" sign-in.

The browser gets a signed ID token from Google Identity Services and posts it
here. Nothing in it is believed until Google's signature, our audience, Google's
issuer and the expiry all check out, and the email is used only if Google says
it has verified it.
"""

from dataclasses import dataclass

import jwt
from fastapi import HTTPException, status

from app.core.config import settings

GOOGLE_JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"
GOOGLE_ISSUERS = ("accounts.google.com", "https://accounts.google.com")
# A little slack for a phone whose clock runs a few seconds off Google's.
CLOCK_LEEWAY_SECONDS = 30

# Made once per process and kept, so Google's keys are fetched once and reused
# rather than on every sign-in. Tests put their own client here.
_jwks_client: jwt.PyJWKClient | None = None


@dataclass(frozen=True)
class GoogleProfile:
    subject: str
    email: str
    name: str
    picture: str


def jwks_client() -> jwt.PyJWKClient:
    global _jwks_client
    if _jwks_client is None:
        # A short timeout: a slow Google should fail one sign-in, not hold a
        # serverless function until the platform kills it.
        _jwks_client = jwt.PyJWKClient(GOOGLE_JWKS_URL, timeout=10)
    return _jwks_client


def verify_id_token(credential: str) -> GoogleProfile:
    """The person Google vouches for, or an HTTP error saying why not."""
    if not settings.GOOGLE_CLIENT_ID:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google sign-in is not set up",
        )

    try:
        signing_key = jwks_client().get_signing_key_from_jwt(credential)
        claims = jwt.decode(
            credential,
            signing_key.key,
            algorithms=["RS256"],
            audience=settings.GOOGLE_CLIENT_ID,
            issuer=GOOGLE_ISSUERS,
            leeway=CLOCK_LEEWAY_SECONDS,
            options={"require": ["exp", "iat", "iss", "aud", "sub"]},
        )
    except jwt.PyJWKClientConnectionError:
        # Our side could not reach Google, which is not the customer's fault.
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google sign-in isn't available just now. Please try again.",
        ) from None
    except jwt.PyJWTError:
        raise _not_verified() from None

    email = claims.get("email")
    if not isinstance(email, str) or not email.strip():
        raise _not_verified()

    # Google sends a boolean today, but has sent the string "true" in the past.
    if claims.get("email_verified") not in (True, "true"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Google hasn't verified this email address yet, so it can't be "
            "used to sign in. Try a code sent to it instead.",
        )

    return GoogleProfile(
        subject=str(claims["sub"]),
        email=email.strip().lower(),
        name=str(claims.get("name") or "")[:120],
        picture=str(claims.get("picture") or "")[:500],
    )


def _not_verified() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="We couldn't check that Google sign-in. Please try again.",
    )
