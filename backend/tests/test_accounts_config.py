"""
Settings for customer accounts, cart and orders (ACCOUNTS_AND_ORDERS.md, M0).

The case that matters most is the first one below: with both switches off, the
live shop's production settings must start exactly as they did before any of
this existed. The rest check that switching accounts on in production cannot
be done half-way.

Every Settings here is built with _env_file=None, so the developer's .env
(which has accounts switched on for local testing) and CI's lack of one give the
same answers.
"""

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import Settings

STRONG_KEY = "x" * 43
OTP_KEY = "o" * 43

# What production runs with today: nothing about accounts at all.
TODAYS_PRODUCTION = {
    "ENVIRONMENT": "production",
    "SECRET_KEY": STRONG_KEY,
    "ADMIN_PASSWORD_HASH": "$2b$12$fake",
    "DATABASE_URL": "postgresql+psycopg://user:pw@pooler.supabase.com:6543/postgres",
    "SUPABASE_URL": "https://x.supabase.co",
    "SUPABASE_SERVICE_KEY": "sb_secret_example",
}

# Production with accounts on and every provider properly set up.
ACCOUNTS_READY = {
    **TODAYS_PRODUCTION,
    "ACCOUNTS_ENABLED": True,
    "OTP_HASH_KEY": OTP_KEY,
    "GOOGLE_CLIENT_ID": "1234-abc.apps.googleusercontent.com",
    "EMAIL_PROVIDER": "resend",
    "RESEND_API_KEY": "re_example",
    "PHONE_OTP_PROVIDER": "whatsapp",
    "WHATSAPP_PHONE_NUMBER_ID": "1098765",
    "WHATSAPP_ACCESS_TOKEN": "EAAG-example",
    "WHATSAPP_OTP_TEMPLATE": "stomatalworld_code",
}

RAZORPAY = {
    "PAYMENT_PROVIDER": "razorpay",
    "RAZORPAY_KEY_ID": "rzp_test_example",
    "RAZORPAY_KEY_SECRET": "secret_example",
    "RAZORPAY_WEBHOOK_SECRET": "whsec_example",
}

NEW_KEYS = [
    "ACCOUNTS_ENABLED", "CHECKOUT_ENABLED", "PUBLIC_SITE_URL",
    "CUSTOMER_ACCESS_TOKEN_MINUTES", "CUSTOMER_SESSION_DAYS", "GOOGLE_CLIENT_ID",
    "OTP_LENGTH", "OTP_TTL_MINUTES", "OTP_MAX_ATTEMPTS", "OTP_RESEND_SECONDS",
    "OTP_HASH_KEY", "EMAIL_PROVIDER", "EMAIL_FROM", "RESEND_API_KEY", "AWS_REGION",
    "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "PHONE_OTP_PROVIDER",
    "WHATSAPP_PHONE_NUMBER_ID", "WHATSAPP_ACCESS_TOKEN", "WHATSAPP_OTP_TEMPLATE",
    "WHATSAPP_OTP_LANGUAGE",
    "MSG91_AUTH_KEY", "MSG91_OTP_TEMPLATE_ID", "PAYMENT_PROVIDER",
    "RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET",
]


@pytest.fixture(autouse=True)
def no_accounts_keys_in_the_shell(monkeypatch):
    """A key exported in the developer's shell would outrank everything here."""
    for key in NEW_KEYS:
        monkeypatch.delenv(key, raising=False)


def build(base=None, **overrides):
    return Settings(_env_file=None, **{**(base or {}), **overrides})


# --- Off by default ---------------------------------------------------------


def test_both_switches_are_off_by_default():
    settings = build()
    assert settings.ACCOUNTS_ENABLED is False
    assert settings.CHECKOUT_ENABLED is False


def test_providers_default_to_the_free_stand_ins():
    settings = build()
    assert settings.EMAIL_PROVIDER == "console"
    assert settings.PHONE_OTP_PROVIDER == "console"
    assert settings.PAYMENT_PROVIDER == "none"


def test_defaults_match_env_example():
    """The example file is what a new developer copies; it must not drift."""
    example = Path(__file__).resolve().parents[1] / ".env.example"
    from_example = Settings(_env_file=example)
    defaults = build()

    for key in NEW_KEYS:
        assert getattr(from_example, key) == getattr(defaults, key), key


# --- Today's production must keep starting ----------------------------------


def test_production_with_both_switches_off_needs_nothing_new():
    settings = build(TODAYS_PRODUCTION)
    assert settings.is_production
    assert not settings.ACCOUNTS_ENABLED
    assert settings.OTP_HASH_KEY == ""
    assert settings.GOOGLE_CLIENT_ID == ""


def test_production_with_switches_off_tolerates_console_providers_explicitly():
    """Spelling out today's defaults in the hosting dashboard must not break it."""
    settings = build(
        TODAYS_PRODUCTION,
        ACCOUNTS_ENABLED=False,
        CHECKOUT_ENABLED=False,
        EMAIL_PROVIDER="console",
        PHONE_OTP_PROVIDER="console",
        PAYMENT_PROVIDER="none",
    )
    assert settings.is_production


def test_production_with_accounts_on_and_everything_set_starts():
    assert build(ACCOUNTS_READY).ACCOUNTS_ENABLED


def test_development_with_accounts_on_may_use_console_and_no_keys():
    """Local testing needs nothing signed up for (plan §2)."""
    settings = build(ACCOUNTS_ENABLED=True)
    assert settings.EMAIL_PROVIDER == "console"
    assert settings.OTP_HASH_KEY == ""


# --- Checkout needs accounts, everywhere -------------------------------------


@pytest.mark.parametrize("environment", ["development", "production"])
def test_checkout_without_accounts_is_refused(environment):
    base = TODAYS_PRODUCTION if environment == "production" else {}
    with pytest.raises(ValueError, match="CHECKOUT_ENABLED needs ACCOUNTS_ENABLED"):
        build(base, ENVIRONMENT=environment, CHECKOUT_ENABLED=True)


def test_checkout_without_payments_is_allowed():
    """Orders handed to WhatsApp before payments exist (decision D4)."""
    settings = build(ACCOUNTS_READY, CHECKOUT_ENABLED=True, PAYMENT_PROVIDER="none")
    assert settings.CHECKOUT_ENABLED


# --- Production with accounts on: no half-measures --------------------------


def test_production_accounts_refuse_a_missing_otp_key():
    with pytest.raises(ValueError, match="OTP_HASH_KEY"):
        build(ACCOUNTS_READY, OTP_HASH_KEY="")


def test_production_accounts_refuse_a_short_otp_key():
    with pytest.raises(ValueError, match="OTP_HASH_KEY"):
        build(ACCOUNTS_READY, OTP_HASH_KEY="short")


def test_production_accounts_refuse_a_missing_google_client_id():
    with pytest.raises(ValueError, match="GOOGLE_CLIENT_ID"):
        build(ACCOUNTS_READY, GOOGLE_CLIENT_ID="")


def test_production_accounts_refuse_console_email():
    with pytest.raises(ValueError, match="EMAIL_PROVIDER is 'console'"):
        build(ACCOUNTS_READY, EMAIL_PROVIDER="console")


def test_production_accounts_refuse_console_phone_codes():
    with pytest.raises(ValueError, match="PHONE_OTP_PROVIDER is 'console'"):
        build(ACCOUNTS_READY, PHONE_OTP_PROVIDER="console")


def test_production_resend_needs_its_api_key():
    with pytest.raises(ValueError, match="RESEND_API_KEY"):
        build(ACCOUNTS_READY, RESEND_API_KEY="")


def test_production_ses_needs_both_aws_keys():
    with pytest.raises(ValueError, match="AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY"):
        build(ACCOUNTS_READY, EMAIL_PROVIDER="ses")

    settings = build(
        ACCOUNTS_READY,
        EMAIL_PROVIDER="ses",
        AWS_ACCESS_KEY_ID="AKIAEXAMPLE",
        AWS_SECRET_ACCESS_KEY="secret",
    )
    assert settings.EMAIL_PROVIDER == "ses"


@pytest.mark.parametrize(
    "missing", ["WHATSAPP_PHONE_NUMBER_ID", "WHATSAPP_ACCESS_TOKEN", "WHATSAPP_OTP_TEMPLATE"]
)
def test_production_whatsapp_needs_all_three_keys(missing):
    with pytest.raises(ValueError, match=missing):
        build(ACCOUNTS_READY, **{missing: ""})


def test_production_msg91_needs_both_keys():
    with pytest.raises(ValueError, match="MSG91_AUTH_KEY, MSG91_OTP_TEMPLATE_ID"):
        build(ACCOUNTS_READY, PHONE_OTP_PROVIDER="msg91")

    settings = build(
        ACCOUNTS_READY,
        PHONE_OTP_PROVIDER="msg91",
        MSG91_AUTH_KEY="auth",
        MSG91_OTP_TEMPLATE_ID="tmpl",
    )
    assert settings.PHONE_OTP_PROVIDER == "msg91"


# --- Razorpay needs its keys wherever it is chosen ---------------------------


@pytest.mark.parametrize("base", [{}, ACCOUNTS_READY], ids=["development", "production"])
@pytest.mark.parametrize("missing", ["RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET"])
def test_razorpay_needs_all_three_keys(base, missing):
    with pytest.raises(ValueError, match=missing):
        build(base, **{**RAZORPAY, missing: ""})


def test_production_checkout_with_razorpay_and_its_keys_starts():
    settings = build(ACCOUNTS_READY, CHECKOUT_ENABLED=True, **RAZORPAY)
    assert settings.PAYMENT_PROVIDER == "razorpay"


# --- Names and numbers -------------------------------------------------------


@pytest.mark.parametrize(
    "key, value",
    [
        ("EMAIL_PROVIDER", "mailchimp"),
        ("PHONE_OTP_PROVIDER", "twilio"),
        ("PAYMENT_PROVIDER", "stripe"),
    ],
)
def test_unknown_provider_names_are_refused(key, value):
    with pytest.raises(ValidationError, match=key):
        build(**{key: value})


@pytest.mark.parametrize(
    "key, value",
    [
        ("OTP_LENGTH", 3),
        ("OTP_LENGTH", 9),
        ("OTP_TTL_MINUTES", 0),
        ("OTP_MAX_ATTEMPTS", 0),
        ("OTP_RESEND_SECONDS", -1),
        ("CUSTOMER_ACCESS_TOKEN_MINUTES", 0),
        ("CUSTOMER_SESSION_DAYS", 0),
    ],
)
def test_numbers_out_of_bounds_are_refused(key, value):
    with pytest.raises(ValidationError, match=key):
        build(**{key: value})
