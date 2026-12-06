"""
Settings for customer accounts, cart and orders (ACCOUNTS_AND_ORDERS.md, M0).

Customer accounts are always on, and customers sign in with Google, so
production must not start without GOOGLE_CLIENT_ID and a long OTP_HASH_KEY. Real
email and phone senders are not needed to start (codes on a console channel are
refused at send time instead), but one that is chosen must have its keys.

Every Settings here is built with _env_file=None, so the developer's .env and
CI's lack of one give the same answers.
"""

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import Settings

STRONG_KEY = "x" * 43
OTP_KEY = "o" * 43

# Production with Google, and real senders for both kinds of code.
PRODUCTION = {
    "ENVIRONMENT": "production",
    "SECRET_KEY": STRONG_KEY,
    "ADMIN_PASSWORD_HASH": "$2b$12$fake",
    "DATABASE_URL": "postgresql+psycopg://user:pw@pooler.supabase.com:6543/postgres",
    "SUPABASE_URL": "https://x.supabase.co",
    "SUPABASE_SERVICE_KEY": "sb_secret_example",
    "GOOGLE_CLIENT_ID": "1234-abc.apps.googleusercontent.com",
    "OTP_HASH_KEY": OTP_KEY,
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

RAZORPAY_LIVE = {**RAZORPAY, "RAZORPAY_KEY_ID": "rzp_live_example"}

PAYU = {
    "PAYMENT_PROVIDER": "payu",
    "PAYU_MERCHANT_KEY": "merchant-key",
    "PAYU_SALT": "salt-value",
    "PAYU_MODE": "test",
}

PAYU_LIVE = {**PAYU, "PAYU_MODE": "live", "PUBLIC_API_URL": "https://api.stomatalworld.app"}

NEW_KEYS = [
    "PUBLIC_SITE_URL",
    "CUSTOMER_ACCESS_TOKEN_MINUTES", "CUSTOMER_SESSION_DAYS", "GOOGLE_CLIENT_ID",
    "OTP_LENGTH", "OTP_TTL_MINUTES", "OTP_MAX_ATTEMPTS", "OTP_RESEND_SECONDS",
    "OTP_HASH_KEY", "EMAIL_PROVIDER", "EMAIL_FROM", "RESEND_API_KEY", "AWS_REGION",
    "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "PHONE_OTP_PROVIDER",
    "WHATSAPP_PHONE_NUMBER_ID", "WHATSAPP_ACCESS_TOKEN", "WHATSAPP_OTP_TEMPLATE",
    "WHATSAPP_OTP_LANGUAGE",
    "MSG91_AUTH_KEY", "MSG91_OTP_TEMPLATE_ID", "PAYMENT_PROVIDER",
    "PAYU_MERCHANT_KEY", "PAYU_SALT", "PAYU_MODE",
    "RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET",
]


@pytest.fixture(autouse=True)
def no_accounts_keys_in_the_shell(monkeypatch):
    """A key exported in the developer's shell would outrank everything here."""
    for key in NEW_KEYS:
        monkeypatch.delenv(key, raising=False)


def build(base=None, **overrides):
    return Settings(_env_file=None, **{**(base or {}), **overrides})


# --- Defaults -----------------------------------------------------------------


def test_checkout_is_off_unless_switched_on():
    """Off, the shop takes orders on WhatsApp only; PAYMENT_PROVIDER says how site orders are paid."""
    settings = build()
    assert settings.CHECKOUT_ENABLED is False
    assert settings.PAYMENT_PROVIDER == "none"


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


def test_development_may_use_console_and_no_keys():
    """Local testing needs nothing signed up for (plan §2)."""
    settings = build()
    assert settings.EMAIL_PROVIDER == "console"
    assert settings.OTP_HASH_KEY == ""


def test_development_starts_without_google():
    """The shop hides the Google button when there is no client ID."""
    assert build().GOOGLE_CLIENT_ID == ""


# --- Production: Google and the OTP key --------------------------------------


def test_production_with_sign_in_set_up_starts():
    assert build(PRODUCTION).is_production


def test_production_refuses_a_missing_google_client_id():
    with pytest.raises(ValueError, match="GOOGLE_CLIENT_ID"):
        build(PRODUCTION, GOOGLE_CLIENT_ID="")


def test_orders_without_online_payment_are_allowed_in_production():
    """Paid on confirmation, as on WhatsApp today (decision D4)."""
    settings = build(PRODUCTION, PAYMENT_PROVIDER="none")
    assert settings.PAYMENT_PROVIDER == "none"


def test_simulated_payments_are_allowed_outside_production():
    assert build(PAYMENT_PROVIDER="simulated").PAYMENT_PROVIDER == "simulated"
    assert build(ENVIRONMENT="staging", PAYMENT_PROVIDER="simulated").PAYMENT_PROVIDER == "simulated"


def test_production_refuses_simulated_payments():
    """A simulated payment marks an order paid with no money moving."""
    with pytest.raises(ValueError, match="simulated"):
        build(PRODUCTION, PAYMENT_PROVIDER="simulated")


def test_production_refuses_a_missing_otp_key():
    with pytest.raises(ValueError, match="OTP_HASH_KEY"):
        build(PRODUCTION, OTP_HASH_KEY="")


def test_production_refuses_a_short_otp_key():
    with pytest.raises(ValueError, match="OTP_HASH_KEY"):
        build(PRODUCTION, OTP_HASH_KEY="short")


def test_production_starts_with_console_senders():
    """
    Codes by email or mobile are not needed to sign in with Google, so production
    starts without real senders; otp.require_a_real_sender refuses those codes.
    """
    settings = build(
        PRODUCTION,
        EMAIL_PROVIDER="console",
        RESEND_API_KEY="",
        PHONE_OTP_PROVIDER="console",
        WHATSAPP_PHONE_NUMBER_ID="",
        WHATSAPP_ACCESS_TOKEN="",
        WHATSAPP_OTP_TEMPLATE="",
    )
    assert settings.EMAIL_PROVIDER == "console"
    assert settings.PHONE_OTP_PROVIDER == "console"


def test_production_refuses_the_bare_defaults():
    """What production ran with before accounts no longer starts."""
    bare = {k: v for k, v in PRODUCTION.items() if k in (
        "ENVIRONMENT", "SECRET_KEY", "ADMIN_PASSWORD_HASH", "DATABASE_URL",
        "SUPABASE_URL", "SUPABASE_SERVICE_KEY",
    )}
    with pytest.raises(ValueError, match="GOOGLE_CLIENT_ID"):
        build(bare)
    with pytest.raises(ValueError, match="OTP_HASH_KEY"):
        build(bare, GOOGLE_CLIENT_ID="1234-abc.apps.googleusercontent.com")


def test_production_resend_needs_its_api_key():
    with pytest.raises(ValueError, match="RESEND_API_KEY"):
        build(PRODUCTION, RESEND_API_KEY="")


def test_production_ses_needs_both_aws_keys():
    with pytest.raises(ValueError, match="AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY"):
        build(PRODUCTION, EMAIL_PROVIDER="ses")

    settings = build(
        PRODUCTION,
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
        build(PRODUCTION, **{missing: ""})


def test_production_msg91_needs_both_keys():
    with pytest.raises(ValueError, match="MSG91_AUTH_KEY, MSG91_OTP_TEMPLATE_ID"):
        build(PRODUCTION, PHONE_OTP_PROVIDER="msg91")

    settings = build(
        PRODUCTION,
        PHONE_OTP_PROVIDER="msg91",
        MSG91_AUTH_KEY="auth",
        MSG91_OTP_TEMPLATE_ID="tmpl",
    )
    assert settings.PHONE_OTP_PROVIDER == "msg91"


# --- Razorpay needs its keys wherever it is chosen ---------------------------


@pytest.mark.parametrize("base", [{}, PRODUCTION], ids=["development", "production"])
@pytest.mark.parametrize("missing", ["RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET"])
def test_razorpay_needs_all_three_keys(base, missing):
    with pytest.raises(ValueError, match=missing):
        build(base, **{**RAZORPAY, missing: ""})


def test_production_checkout_with_razorpay_and_its_keys_starts():
    settings = build(PRODUCTION, CHECKOUT_ENABLED=True, **RAZORPAY_LIVE)
    assert settings.PAYMENT_PROVIDER == "razorpay"
    assert settings.PAYU_MERCHANT_KEY == ""


def test_development_checkout_with_payu_and_its_keys_starts():
    """PayU does not need Razorpay's secrets."""
    settings = build(CHECKOUT_ENABLED=True, **PAYU)
    assert settings.PAYMENT_PROVIDER == "payu"
    assert settings.PAYU_MODE == "test"
    assert settings.RAZORPAY_KEY_ID == ""


def test_production_payu_live_does_not_need_razorpay():
    settings = build(PRODUCTION, CHECKOUT_ENABLED=True, **PAYU_LIVE)
    assert settings.PAYMENT_PROVIDER == "payu"
    assert settings.PAYU_MODE == "live"
    assert settings.RAZORPAY_KEY_SECRET == ""


@pytest.mark.parametrize("address", ["", "http://api.stomatalworld.app"])
def test_production_payu_needs_the_api_s_https_address(address):
    # PayU posts the customer back to it; guessed from the request it can be wrong.
    with pytest.raises(ValidationError, match="PUBLIC_API_URL"):
        build(PRODUCTION, **{**PAYU_LIVE, "PUBLIC_API_URL": address})


def test_razorpay_does_not_need_payu():
    settings = build(**RAZORPAY)
    assert settings.PAYU_MERCHANT_KEY == ""
    assert settings.PAYU_SALT == ""


@pytest.mark.parametrize("base", [{}, PRODUCTION], ids=["development", "production"])
@pytest.mark.parametrize("missing", ["PAYU_MERCHANT_KEY", "PAYU_SALT"])
def test_payu_needs_its_key_and_salt(base, missing):
    mode = "live" if base else "test"
    with pytest.raises(ValueError, match=missing):
        build(base, **{**PAYU, "PAYU_MODE": mode, missing: ""})


def test_production_refuses_payu_test_mode():
    with pytest.raises(ValueError, match="PAYU_MODE=test"):
        build(PRODUCTION, **PAYU)


def test_development_refuses_payu_live_mode():
    with pytest.raises(ValueError, match="PAYU_MODE=live"):
        build(**PAYU_LIVE)


def test_development_refuses_a_live_razorpay_key():
    with pytest.raises(ValueError, match="rzp_test_"):
        build(**{**RAZORPAY, "RAZORPAY_KEY_ID": "rzp_live_example"})


def test_production_refuses_a_test_razorpay_key():
    with pytest.raises(ValueError, match="rzp_live_"):
        build(PRODUCTION, **RAZORPAY)


def test_none_needs_no_payment_keys():
    settings = build(PRODUCTION, CHECKOUT_ENABLED=True)
    assert settings.PAYMENT_PROVIDER == "none"
    assert settings.PAYU_MERCHANT_KEY == ""
    assert settings.RAZORPAY_KEY_ID == ""


# --- Names and numbers -------------------------------------------------------


@pytest.mark.parametrize(
    "key, value",
    [
        ("EMAIL_PROVIDER", "mailchimp"),
        ("PHONE_OTP_PROVIDER", "twilio"),
        ("PAYMENT_PROVIDER", "stripe"),
        ("PAYU_MODE", "sandbox"),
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
