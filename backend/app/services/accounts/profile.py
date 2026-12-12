"""
The customer's own view of their account: who they are, what they agreed to,
and everything the shop holds about them.

India's DPDP Act 2023 gives a customer the right to see their data and to know
what they consented to; the export and the consent history are those two rights.
Deleting the account lives in deletion.py.
"""

from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.customer import Address, User, UserConsent, UserIdentity, UserSession
from app.schemas.account_profile import ProfileUpdate
from app.services.accounts import addresses, consent
from app.services.orders import records as order_records
from app.services.reviews import records as review_records


def _now() -> datetime:
    return datetime.now(timezone.utc)


def order_contact() -> str:
    """
    The contact a customer proves to order: "phone", or "email" for now.

    The courier rings a mobile, so a mobile proved with a code is the rule. But
    while the live shop cannot send mobile codes (PHONE_OTP_PROVIDER is still
    `console` in production, until WhatsApp is set up), nobody could prove one,
    so nobody could order. Until then a verified email (or a verified mobile)
    is enough, and the order takes its phone from the delivery address, which
    always has one. Once a real mobile sender is set, this goes back to "phone"
    by itself: nothing else to change.
    """
    if settings.is_production and settings.PHONE_OTP_PROVIDER == "console":
        return "email"
    return "phone"


def has_order_contact(user: User) -> bool:
    """Whether the customer has proved the contact `order_contact` asks for."""
    phone = bool(user.phone_e164 and user.phone_verified_at)
    if order_contact() == "phone":
        return phone
    return phone or bool(user.email and user.email_verified_at)


def missing(db: Session, user: User) -> list[str]:
    """
    What still stands between this customer and a first order, in the order the
    account page asks for it: a name, a proved contact, and a delivery address.

    The contact is a mobile proved with a code ("phone"); for now, while the live
    shop cannot send mobile codes, a verified email will do instead ("email";
    see `order_contact`). Every address has a phone the courier can ring.
    """
    gaps = []
    if not user.name.strip():
        gaps.append("name")
    if not has_order_contact(user):
        gaps.append(order_contact())
    if addresses.count_live(db, user) == 0:
        gaps.append("address")
    return gaps


PHONE_REQUIRED = "phone_required"
EMAIL_REQUIRED = "email_required"
NOT_READY_TO_ORDER = "not_ready_to_order"


def ensure_can_order(db: Session, user: User) -> None:
    """
    Refuse an order from a customer who is missing anything `missing` lists: the
    same rule as the account page's "Before your first order" checklist, so the
    two can never disagree. A proved mobile comes first, because the courier
    rings it; it is a 409 with `phone_required` the shop can send them on from.
    A verified email is not needed: confirmations go to one when there is one,
    and the order is always on the account page.
    """
    gaps = missing(db, user)
    if not gaps:
        return
    if "phone" in gaps:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": PHONE_REQUIRED,
                "message": "Add and verify your mobile number to place an order.",
                "missing": gaps,
            },
        )
    if "email" in gaps:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": EMAIL_REQUIRED,
                "message": "Verify your email to place an order.",
                "missing": gaps,
            },
        )
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail={
            "code": NOT_READY_TO_ORDER,
            "message": "Finish the details under “Before your first order” to place an order.",
            "missing": gaps,
        },
    )


def _latest_versions(db: Session, user: User) -> dict[str, str]:
    """The version of each document this customer agreed to most recently."""
    rows = db.scalars(
        select(UserConsent)
        .where(UserConsent.user_id == user.id)
        .order_by(UserConsent.accepted_at, UserConsent.id)
    )
    # Later rows overwrite earlier ones, so what is left is the latest of each.
    return {row.document: row.version for row in rows}


def consent_required(db: Session, user: User) -> bool:
    """
    True when the customer has not agreed to the current wording of every
    document. A new version is a new question, not a quiet update.
    """
    latest = _latest_versions(db, user)
    return any(latest.get(document) != version for document, version in consent.CURRENT.items())


def read(db: Session, user: User) -> dict:
    gaps = missing(db, user)
    return {
        "public_id": user.public_id,
        "name": user.name,
        "email": user.email,
        "email_verified": bool(user.email and user.email_verified_at),
        "phone": user.phone_e164,
        "phone_verified": bool(user.phone_e164 and user.phone_verified_at),
        "avatar_url": user.avatar_url,
        "marketing_opt_in": user.marketing_opt_in,
        "created_at": user.created_at,
        "consent_required": consent_required(db, user),
        "ready_to_order": not gaps,
        "missing": gaps,
        "order_contact": order_contact(),
    }


def update(db: Session, user: User, data: ProfileUpdate) -> dict:
    # A null is "leave it alone": neither field can be emptied.
    for field, value in data.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(user, field, value)
    db.commit()
    db.refresh(user)
    return read(db, user)


def consent_history(db: Session, user: User) -> list[UserConsent]:
    return list(
        db.scalars(
            select(UserConsent)
            .where(UserConsent.user_id == user.id)
            .order_by(UserConsent.accepted_at.desc(), UserConsent.id.desc())
        )
    )


def consent_state(db: Session, user: User) -> dict:
    return {
        "current": dict(consent.CURRENT),
        "consent_required": consent_required(db, user),
        "history": consent_history(db, user),
    }


def accept_consent(db: Session, user: User, ip: str) -> dict:
    """Record agreement to the current versions. The IP is part of the legal record."""
    consent.record_current_consent(db, user, ip=ip)
    db.commit()
    return consent_state(db, user)


def export(db: Session, user: User) -> dict:
    """
    Everything held about this customer, for them to keep.

    Built field by field rather than by dumping rows, so nothing that would let
    someone sign in as them ends up in a file they might email around: no token
    hashes, no Google subject ids, no internal row ids.
    """
    identities = db.scalars(
        select(UserIdentity).where(UserIdentity.user_id == user.id).order_by(UserIdentity.id)
    )
    every_address = db.scalars(
        select(Address).where(Address.user_id == user.id).order_by(Address.id)
    )
    sessions = db.scalars(
        select(UserSession).where(UserSession.user_id == user.id).order_by(UserSession.id)
    )

    return {
        "exported_at": _now(),
        "profile": {
            "name": user.name,
            "email": user.email,
            "email_verified_at": user.email_verified_at,
            "phone": user.phone_e164,
            "phone_verified_at": user.phone_verified_at,
            "avatar_url": user.avatar_url,
            "marketing_opt_in": user.marketing_opt_in,
            "status": user.status,
            "created_at": user.created_at,
            "updated_at": user.updated_at,
            "last_login_at": user.last_login_at,
        },
        "sign_in_methods": [
            {
                "provider": identity.provider,
                "email": identity.email_at_provider,
                "linked_at": identity.created_at,
            }
            for identity in identities
        ],
        "addresses": [
            {
                "label": address.label,
                "recipient_name": address.recipient_name,
                "recipient_phone": address.recipient_phone,
                "line1": address.line1,
                "line2": address.line2,
                "landmark": address.landmark,
                "city": address.city,
                "district": address.district,
                "state": address.state,
                "pincode": address.pincode,
                "country": address.country,
                "latitude": address.latitude,
                "longitude": address.longitude,
                "is_default": address.is_default,
                "created_at": address.created_at,
                "updated_at": address.updated_at,
                "deleted_at": address.deleted_at,
            }
            for address in every_address
        ],
        "consents": [
            {
                "document": row.document,
                "version": row.version,
                "accepted_at": row.accepted_at,
                "ip": row.ip,
            }
            for row in consent_history(db, user)
        ],
        "sessions": [
            {
                "device": session.user_agent,
                "ip": session.ip,
                "created_at": session.created_at,
                "last_used_at": session.last_used_at,
            }
            for session in sessions
        ],
        "orders": order_records.export_for(db, user),
        "reviews": review_records.export_for(db, user),
    }
