from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from pydantic_core import PydanticCustomError

from app.schemas.common import Text
from app.services.accounts import contact, pincode

# Where a customer's plants can go. Every limit matches its column in
# app/models/customer.py (Address), so an over-long value is a readable 422 and
# never a database error.


def _phone(value: str) -> str:
    """
    Stored as +91XXXXXXXXXX, however it was typed. The courier rings this number,
    so it has to be a mobile that will answer.
    """
    normalized = contact.normalize_indian_phone(value)
    if normalized is None:
        raise PydanticCustomError("phone", "Enter a 10-digit Indian mobile number")
    return normalized


def _state(value: str) -> str:
    """One spelling per state, so the delivery window and any count by state agree."""
    canonical = pincode.canonical_state(value)
    if canonical is None:
        raise PydanticCustomError("state", "Choose a state or union territory of India")
    return canonical


def _pincode(value: str) -> str:
    # "600 001" is how some people write it; the digits are what matter.
    digits = value.replace(" ", "")
    if not pincode.is_pincode(digits):
        raise PydanticCustomError("pincode", "Enter a 6-digit pincode")
    return digits


Label = Literal["Home", "Work", "Other"]
RecipientPhone = Annotated[Text(30, required=True), AfterValidator(_phone)]
State = Annotated[Text(100, required=True), AfterValidator(_state)]
Pincode = Annotated[Text(10, required=True), AfterValidator(_pincode)]
Latitude = Annotated[float, Field(ge=-90, le=90)]
Longitude = Annotated[float, Field(ge=-180, le=180)]


class AddressCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: Label = "Home"
    recipient_name: Text(120, required=True)
    recipient_phone: RecipientPhone
    # Flat / house no., building
    line1: Text(200, required=True)
    # Street, area
    line2: Text(200) = ""
    landmark: Text(120) = ""
    city: Text(100, required=True)
    district: Text(100) = ""
    state: State
    pincode: Pincode
    # Empty for now; the climate check planned for V1.1 fills them.
    latitude: Latitude | None = None
    longitude: Longitude | None = None


class AddressUpdate(BaseModel):
    """
    Only what was sent changes. A required field can be changed but not emptied;
    latitude and longitude can be cleared with null.
    """

    model_config = ConfigDict(extra="forbid")

    label: Label | None = None
    recipient_name: Text(120, required=True) | None = None
    recipient_phone: RecipientPhone | None = None
    line1: Text(200, required=True) | None = None
    line2: Text(200) | None = None
    landmark: Text(120) | None = None
    city: Text(100, required=True) | None = None
    district: Text(100) | None = None
    state: State | None = None
    pincode: Pincode | None = None
    latitude: Latitude | None = None
    longitude: Longitude | None = None


class DeliveryEstimate(BaseModel):
    region: Literal["near", "far"]
    estimate: str


class AddressRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    label: str
    recipient_name: str
    recipient_phone: str
    line1: str
    line2: str
    landmark: str
    city: str
    district: str
    state: str
    pincode: str
    country: str
    latitude: float | None
    longitude: float | None
    is_default: bool
    created_at: datetime
    updated_at: datetime
    delivery: DeliveryEstimate


class PincodeLookup(BaseModel):
    pincode: str
    valid: bool
    likely_states: list[str]
    delivery: DeliveryEstimate | None
