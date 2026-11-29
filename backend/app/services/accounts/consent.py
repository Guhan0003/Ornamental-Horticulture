"""
What a customer has agreed to.

The versions are the date the wording of /terms and /privacy last changed
(frontend/src/data/pages.js, UPDATED). Change them together: a new version means
every customer is asked to agree again at their next sign-in.
"""

from sqlalchemy.orm import Session

from app.models.customer import User, UserConsent

TERMS_VERSION = "2026-11-29"
PRIVACY_VERSION = "2026-11-29"

CURRENT = {"terms": TERMS_VERSION, "privacy": PRIVACY_VERSION}


def record_current_consent(db: Session, user: User, ip: str = "") -> None:
    """Record agreement to the current terms and privacy policy. The caller commits."""
    for document, version in CURRENT.items():
        db.add(UserConsent(user_id=user.id, document=document, version=version, ip=ip))
