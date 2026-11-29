"""
The provider factories and their free stand-ins (ACCOUNTS_AND_ORDERS.md, M0).

Settings are built with _env_file=None so the developer's .env and CI agree.
"""

import logging

import pytest

from app.core.config import Settings
from app.services.providers import (
    get_email_sender,
    get_payment_provider,
    get_phone_otp_sender,
)
from app.services.providers.email import ConsoleEmailSender, EmailSender
from app.services.providers.payments import (
    NoPaymentProvider,
    PaymentProvider,
    PaymentsNotEnabled,
)
from app.services.providers.phone_otp import ConsolePhoneOtpSender, PhoneOtpSender

CONSOLE_LOGGER = "stomatalworld.console_sender"

PRODUCTION = {
    "ENVIRONMENT": "production",
    "SECRET_KEY": "x" * 43,
    "ADMIN_PASSWORD_HASH": "$2b$12$fake",
    "DATABASE_URL": "postgresql+psycopg://user:pw@pooler.supabase.com:6543/postgres",
    "SUPABASE_URL": "https://x.supabase.co",
    "SUPABASE_SERVICE_KEY": "sb_secret_example",
}


def development(**overrides):
    return Settings(_env_file=None, ENVIRONMENT="development", **overrides)


# --- Defaults ----------------------------------------------------------------


def test_defaults_give_the_free_stand_ins():
    config = development()
    assert isinstance(get_email_sender(config), ConsoleEmailSender)
    assert isinstance(get_phone_otp_sender(config), ConsolePhoneOtpSender)
    assert isinstance(get_payment_provider(config), NoPaymentProvider)


def test_stand_ins_honour_their_interfaces():
    assert issubclass(ConsoleEmailSender, EmailSender)
    assert issubclass(ConsolePhoneOtpSender, PhoneOtpSender)
    assert issubclass(NoPaymentProvider, PaymentProvider)


def test_factories_read_the_app_settings_when_given_none(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "console")
    monkeypatch.setattr(settings, "PHONE_OTP_PROVIDER", "console")
    monkeypatch.setattr(settings, "PAYMENT_PROVIDER", "none")

    assert isinstance(get_email_sender(), ConsoleEmailSender)
    assert isinstance(get_phone_otp_sender(), ConsolePhoneOtpSender)
    assert isinstance(get_payment_provider(), NoPaymentProvider)


# --- Not built yet -----------------------------------------------------------


@pytest.mark.parametrize("provider", ["resend", "ses"])
def test_unbuilt_email_providers_say_when_they_arrive(provider):
    with pytest.raises(NotImplementedError, match="M1"):
        get_email_sender(development(EMAIL_PROVIDER=provider))


@pytest.mark.parametrize("provider", ["whatsapp", "msg91"])
def test_unbuilt_phone_providers_say_when_they_arrive(provider):
    with pytest.raises(NotImplementedError, match="M1"):
        get_phone_otp_sender(development(PHONE_OTP_PROVIDER=provider))


def test_razorpay_says_when_it_arrives():
    config = development(
        PAYMENT_PROVIDER="razorpay",
        RAZORPAY_KEY_ID="rzp_test_example",
        RAZORPAY_KEY_SECRET="secret",
        RAZORPAY_WEBHOOK_SECRET="whsec",
    )
    with pytest.raises(NotImplementedError, match="M5"):
        get_payment_provider(config)


# --- Console senders print the code -----------------------------------------


def test_console_email_logs_the_message(caplog):
    with caplog.at_level(logging.WARNING, logger=CONSOLE_LOGGER):
        ConsoleEmailSender().send(
            "ama@example.com", "Your code", "Your code is 482913", html="<b>482913</b>"
        )

    [record] = [r for r in caplog.records if r.name == CONSOLE_LOGGER]
    assert record.levelno == logging.WARNING
    message = record.getMessage()
    assert "[console email]" in message
    assert "to=ama@example.com" in message
    assert "subject=Your code" in message
    assert "482913" in message


def test_console_phone_otp_logs_the_code(caplog):
    with caplog.at_level(logging.WARNING, logger=CONSOLE_LOGGER):
        ConsolePhoneOtpSender().send_code("+919876543210", "123456")

    [record] = [r for r in caplog.records if r.name == CONSOLE_LOGGER]
    assert record.levelno == logging.WARNING
    assert record.getMessage() == "[console OTP] +919876543210 code=123456"


# --- Never in production -----------------------------------------------------


def test_console_email_is_never_handed_out_in_production():
    """
    Settings already refuse console with accounts on; the factory refuses it
    in production even with accounts off, as a second lock.
    """
    config = Settings(_env_file=None, **PRODUCTION)
    with pytest.raises(RuntimeError, match="EMAIL_PROVIDER is 'console'"):
        get_email_sender(config)


def test_console_phone_otp_is_never_handed_out_in_production():
    config = Settings(_env_file=None, **PRODUCTION)
    with pytest.raises(RuntimeError, match="PHONE_OTP_PROVIDER is 'console'"):
        get_phone_otp_sender(config)


# --- No payments -------------------------------------------------------------


@pytest.mark.parametrize(
    "call",
    [
        lambda p: p.create_order(150000, "INR", "SW-0001"),
        lambda p: p.verify_payment_signature("order_x", "pay_x", "sig"),
        lambda p: p.verify_webhook_signature(b"{}", "sig"),
    ],
    ids=["create_order", "verify_payment_signature", "verify_webhook_signature"],
)
def test_no_payment_provider_refuses_everything(call):
    with pytest.raises(PaymentsNotEnabled, match="Payments are not switched on"):
        call(NoPaymentProvider())
