from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.schemas.common import Text

# What a customer sees and changes about themselves. Email and phone are not
# here on purpose: each is changed only by proving it with a code
# (/account/auth/verify/*), so a stolen session cannot quietly move an account
# to someone else's address.

# What a first order still needs: a name, a proved contact and an address. The
# contact is the mobile ("phone"), or for now a verified email ("email") while
# the live shop cannot send mobile codes (profile.order_contact says why).
Missing = Literal["name", "phone", "email", "address"]


class ProfileRead(BaseModel):
    public_id: str
    name: str
    email: str | None
    email_verified: bool
    phone: str | None
    phone_verified: bool
    avatar_url: str
    marketing_opt_in: bool
    created_at: datetime
    # True when the terms or the privacy policy changed since they last agreed.
    consent_required: bool
    # Everything a first order needs is in place; `missing` says what isn't.
    ready_to_order: bool
    missing: list[Missing]
    # The contact a customer proves to order: "phone", or "email" for now.
    order_contact: Literal["phone", "email"] = "phone"


class ProfileUpdate(BaseModel):
    # Anything else, email and phone included, is refused rather than ignored, so
    # a client that tries to change them finds out.
    model_config = ConfigDict(extra="forbid")

    name: Text(120, required=True) | None = None
    marketing_opt_in: bool | None = None


class ConsentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    document: str
    version: str
    accepted_at: datetime


class ConsentState(BaseModel):
    current: dict[str, str]
    consent_required: bool
    history: list[ConsentRead]


class ConsentAccept(BaseModel):
    accept: Literal[True]


class AccountDelete(BaseModel):
    """Typed out by the customer, so an account is never deleted by a stray click."""

    confirm: str = ""
