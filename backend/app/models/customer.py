"""
Customers: who they are, how they sign in, where their plants go.

Everything here exists only for the accounts module (ACCOUNTS_AND_ORDERS.md §4).
The admin login has nothing to do with these tables and never will: it stays the
single login set on the server.
"""

import secrets
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


def new_public_id() -> str:
    """
    The id a customer is known by outside the database: in tokens, in URLs. Random,
    so it says nothing about how many customers there are or who came first.
    """
    return secrets.token_urlsafe(16)


class User(Base):
    """
    One customer.

    Email and phone are both optional here because a person arrives with one of
    them first (or with Google, which gives an email). Both are unique when set,
    and both are required, verified, before a first order. Emails are stored
    lowercased; phones in E.164 form, `+919876543210`.

    Deleting an account does not delete this row, because orders will point at it.
    It is anonymised instead: status `deleted`, personal fields cleared.
    """

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(32), unique=True, index=True, default=new_public_id
    )

    name: Mapped[str] = mapped_column(String(120), default="")
    email: Mapped[str | None] = mapped_column(String(254), unique=True, nullable=True)
    email_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    phone_e164: Mapped[str | None] = mapped_column(String(16), unique=True, nullable=True)
    phone_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    avatar_url: Mapped[str] = mapped_column(String(500), default="")

    # active / blocked / deleted. Only `active` may sign in.
    status: Mapped[str] = mapped_column(String(20), default="active")
    marketing_opt_in: Mapped[bool] = mapped_column(Boolean, default=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )
    last_login_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # A bcrypt hash (app.core.security), never the password. Empty for accounts
    # that came in with Google or a code before passwords existed: they sign in
    # those ways, or set one with "forgot password".
    password_hash: Mapped[str | None] = mapped_column(String(100), nullable=True)


class UserIdentity(Base):
    """
    A way of signing in that belongs to someone else: Google today, maybe Apple later.

    Keyed on the provider's own stable id (Google's `sub`), never on the email,
    which a person can change at Google without becoming a different person.
    """

    __tablename__ = "user_identities"
    __table_args__ = (UniqueConstraint("provider", "provider_subject"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    provider: Mapped[str] = mapped_column(String(20))
    provider_subject: Mapped[str] = mapped_column(String(255))
    email_at_provider: Mapped[str] = mapped_column(String(254), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class UserSession(Base):
    """
    One signed-in device: the long-lived refresh session behind short access tokens.

    Only a hash of the refresh token is kept, so a copy of the database signs nobody
    in. Revoking a row signs that device out; revoking them all is "sign out
    everywhere".
    """

    __tablename__ = "user_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    last_used_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    user_agent: Mapped[str] = mapped_column(String(300), default="")
    ip: Mapped[str] = mapped_column(String(64), default="")


class OtpChallenge(Base):
    """
    One code sent: to sign in, or to prove an email or phone belongs to someone.

    Only an HMAC of the code is kept (OTP_HASH_KEY). The rows are also what the
    sending limits count, kept in the database for the same reason login_attempts
    is: the API runs as serverless functions, and a counter in memory forgets.
    """

    __tablename__ = "otp_challenges"

    id: Mapped[int] = mapped_column(primary_key=True)
    # email / whatsapp / sms
    channel: Mapped[str] = mapped_column(String(10))
    # the lowercased email or the E.164 phone the code went to
    destination: Mapped[str] = mapped_column(String(254), index=True)
    # sign_in / sign_up / reset_password / verify_email / verify_phone
    purpose: Mapped[str] = mapped_column(String(20))
    code_hash: Mapped[str] = mapped_column(String(64))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    ip: Mapped[str] = mapped_column(String(64), default="", index=True)
    # Set when a signed-in customer is verifying a new email or phone.
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, index=True
    )


class Address(Base):
    """
    Somewhere a customer's plants can be sent.

    Soft-deleted (deleted_at), never removed, because an order will remember which
    address it was placed against even though it keeps its own copy. Latitude and
    longitude are empty for now; they are here so the climate check planned for
    V1.1 ("will it thrive at your address?") needs no migration.
    """

    __tablename__ = "addresses"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    # Home / Work / Other
    label: Mapped[str] = mapped_column(String(20), default="Home")
    recipient_name: Mapped[str] = mapped_column(String(120))
    recipient_phone: Mapped[str] = mapped_column(String(16))
    # Door / flat number and building
    line1: Mapped[str] = mapped_column(String(200))
    # Street and area
    line2: Mapped[str] = mapped_column(String(200), default="")
    landmark: Mapped[str] = mapped_column(String(120), default="")
    city: Mapped[str] = mapped_column(String(100))
    district: Mapped[str] = mapped_column(String(100), default="")
    state: Mapped[str] = mapped_column(String(100))
    pincode: Mapped[str] = mapped_column(String(6))
    country: Mapped[str] = mapped_column(String(2), default="IN")
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class UserConsent(Base):
    """
    What a customer agreed to, which version, and when.

    India's DPDP Act 2023 asks for a record of consent. A new version of the terms
    is a new row; old rows are kept.
    """

    __tablename__ = "user_consents"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    # terms / privacy
    document: Mapped[str] = mapped_column(String(20))
    version: Mapped[str] = mapped_column(String(40))
    accepted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    ip: Mapped[str] = mapped_column(String(64), default="")


class SignInFailure(Base):
    """
    Refused customer sign-in attempts, counted per key, so passwords can't be
    worked through and the code routes can't be used to list who shops here.

    Kept in the database, like login_attempts and otp_challenges, because the API
    runs as serverless functions and a counter in memory forgets. The key says
    what is counted (app/services/accounts/sign_in_guard.py): one client address,
    or one email or phone, held only as an HMAC so this table names nobody.
    """

    __tablename__ = "sign_in_failures"

    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    failures: Mapped[int] = mapped_column(Integer, default=0)
    last_failure_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    # Set once the allowance runs out; null while this key may still try.
    locked_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
