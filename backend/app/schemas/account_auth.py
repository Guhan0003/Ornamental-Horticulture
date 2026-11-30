"""
What the customer sign-in routes take and give back (/api/v1/account/auth).

Destinations arrive as plain strings and are cleaned up by the services, not
here: a mistyped number should come back as one plain sentence the shop can show,
not as pydantic's list of validation errors.
"""

from typing import Literal

from pydantic import BaseModel, Field

# What the customer chose to be reached on. Which service carries a phone code
# (WhatsApp or SMS) is the server's business, decided by PHONE_OTP_PROVIDER.
Channel = Literal["email", "phone"]


class GoogleSignIn(BaseModel):
    # The ID token Google Identity Services hands the browser.
    credential: str = Field(min_length=1, max_length=4096)
    accept_terms: bool = False


class CodeRequest(BaseModel):
    channel: Channel
    destination: str = Field(min_length=1, max_length=254)


class SignInCodeRequest(CodeRequest):
    # What the code is for. A sign-up code goes only where there is no account
    # yet; a sign-in or reset code only where there is one.
    purpose: Literal["sign_in", "sign_up", "reset_password"] = "sign_in"


class CodeSent(BaseModel):
    sent: bool = True
    # Seconds before another code may be asked for, so the shop can count down.
    resend_after: int


class CodeConfirm(CodeRequest):
    code: str = Field(min_length=1, max_length=12)


class CodeSignIn(CodeConfirm):
    """Sign in with a code. Anything else sent (the old name, accept_terms) is ignored."""


# The names, contacts and passwords below have no limits here: the services check
# them, so a customer who breaks a rule gets the one sentence the shop shows, not
# pydantic's list of errors.


class SignUp(BaseModel):
    # One contact, the customer's choice, proved by the sign-up code sent to it.
    # Anything else sent is ignored, so no unproved contact is ever stored.
    name: str
    channel: Channel
    destination: str = Field(min_length=1, max_length=254)
    password: str
    code: str = Field(min_length=1, max_length=12)
    accept_terms: bool = False


class PasswordSignIn(BaseModel):
    # An email, or an Indian mobile number in any of the forms customers type.
    identifier: str
    password: str


class PasswordReset(CodeConfirm):
    password: str


class AccountUser(BaseModel):
    public_id: str
    name: str
    email: str | None
    phone: str | None
    # True only on the sign-in that created the account, so the shop can say hello.
    is_new: bool = False


class SignedIn(BaseModel):
    access_token: str
    token_type: str = "bearer"
    # Seconds the access token lasts; renew it from /refresh before then.
    expires_in: int
    user: AccountUser
