"""
The outside services accounts and orders lean on: email, phone codes, payments.

Each sits behind a small interface with a free stand-in for local testing
(`console` prints to the terminal, `none` refuses), and the real one is picked by
an env var. Moving from free to paid is then a config change, not a rewrite
(ACCOUNTS_AND_ORDERS.md §1, rule 4).

Nothing outside this package should construct a sender directly; ask the
factory, so the choice of provider is made in exactly one place.
"""

from app.services.providers.email import EmailSender, get_email_sender
from app.services.providers.payments import PaymentProvider, get_payment_provider
from app.services.providers.phone_otp import PhoneOtpSender, get_phone_otp_sender

__all__ = [
    "EmailSender",
    "PaymentProvider",
    "PhoneOtpSender",
    "get_email_sender",
    "get_payment_provider",
    "get_phone_otp_sender",
]
