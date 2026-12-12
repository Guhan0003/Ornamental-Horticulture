"""
Deleting a customer's account, as India's DPDP Act 2023 lets them ask.

The users row stays, because orders will point at it and the shop's books have
to keep adding up. Everything that says who the person was goes: name, email,
phone, photo, password, the Google link, every saved address's door and phone
number, every code ever sent to them and every failed password counted against
them, their cart and saved plants, and their reviews with any photos and video.
Every signed-in device is signed out.

Three things are kept on purpose. Consent records, because they are the shop's
legal proof of what was agreed to and when. Each address's city, state and
pincode, which on their own name nobody and still tell the shop where its
plants go. And their orders, which are the shop's books: each keeps its number,
plants, totals, the name, city, state and pincode, and loses the phone, email,
door, landmark, map pin and note, and its link to the account
(orders/records.py). An order still on its way stops the deletion, because its
plants could not be delivered without the address; one still unpaid is cancelled.
"""

from datetime import datetime, timezone

from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session

from app.models.customer import Address, OtpChallenge, User, UserIdentity, UserSession
from app.services import cart, wishlist
from app.services.accounts import sign_in_guard
from app.services.orders import records as order_records
from app.services.reviews import records as review_records


def _now() -> datetime:
    return datetime.now(timezone.utc)


def delete_account(db: Session, user: User) -> None:
    # Before anything is touched: 409 orders_in_progress while plants are on their way.
    order_records.ensure_can_delete(db, user)
    now = _now()

    # Codes first, while the email and phone they were sent to are still known.
    destinations = [value for value in (user.email, user.phone_e164) if value]
    mine = OtpChallenge.user_id == user.id
    if destinations:
        mine = or_(mine, OtpChallenge.destination.in_(destinations))
    # Used codes too: each row names the email or phone it went to, and nothing
    # needs them once the account is gone. (A deleted account's codes no longer
    # count towards anyone's sending limits, which is right: the address is free.)
    db.execute(delete(OtpChallenge).where(mine))
    # Likewise any failed passwords counted against them, keyed by the same two.
    sign_in_guard.forget(
        db, [sign_in_guard.password_account_key(value) for value in destinations]
    )

    db.execute(delete(UserIdentity).where(UserIdentity.user_id == user.id))

    db.execute(
        update(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )

    for address in db.scalars(select(Address).where(Address.user_id == user.id)):
        address.recipient_name = ""
        address.recipient_phone = ""
        address.line1 = ""
        address.line2 = ""
        address.landmark = ""
        # A map pin is as precise as a door number.
        address.latitude = None
        address.longitude = None
        address.is_default = False
        if address.deleted_at is None:
            address.deleted_at = now

    order_records.forget_customer(db, user, now)
    review_records.forget_customer(db, user, now)

    # What they were about to buy and what they saved: nothing needs it now.
    cart.delete_for(db, user)
    wishlist.delete_for(db, user)

    user.status = "deleted"
    user.name = ""
    user.email = None
    user.email_verified_at = None
    user.phone_e164 = None
    user.phone_verified_at = None
    user.avatar_url = ""
    user.marketing_opt_in = False
    user.password_hash = None

    db.commit()
