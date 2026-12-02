"""
The provider factories, their free stand-ins (ACCOUNTS_AND_ORDERS.md, M0), and
the real senders (M1), which are tested against httpx.MockTransport so nothing
here ever reaches Resend, Meta or MSG91.

Settings are built with _env_file=None so the developer's .env and CI agree.
"""

import json
import logging

import httpx
import pytest

from app.core.config import Settings
from app.services.providers import (
    get_email_sender,
    get_payment_provider,
    get_phone_otp_sender,
)
from app.services.providers.email import (
    ConsoleEmailSender,
    EmailSender,
    ResendEmailSender,
)
from app.services.providers.errors import DeliveryFailed
from app.services.providers.payments import (
    NoPaymentProvider,
    PayUPaymentProvider,
    PaymentCustomer,
    PaymentProvider,
    PaymentsNotEnabled,
    RazorpayPaymentProvider,
)
from app.services.providers.phone_otp import (
    WHATSAPP_API_VERSION,
    ConsolePhoneOtpSender,
    Msg91OtpSender,
    PhoneOtpSender,
    WhatsAppOtpSender,
)

CONSOLE_LOGGER = "stomatalworld.console_sender"

PRODUCTION = {
    "ENVIRONMENT": "production",
    "SECRET_KEY": "x" * 43,
    "ADMIN_PASSWORD_HASH": "$2b$12$fake",
    "DATABASE_URL": "postgresql+psycopg://user:pw@pooler.supabase.com:6543/postgres",
    "SUPABASE_URL": "https://x.supabase.co",
    "SUPABASE_SERVICE_KEY": "sb_secret_example",
    "GOOGLE_CLIENT_ID": "1234-abc.apps.googleusercontent.com",
    "OTP_HASH_KEY": "o" * 43,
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
    assert issubclass(PayUPaymentProvider, PaymentProvider)
    assert issubclass(RazorpayPaymentProvider, PaymentProvider)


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


def test_ses_says_what_it_is_waiting_for():
    with pytest.raises(NotImplementedError, match="boto3"):
        get_email_sender(development(EMAIL_PROVIDER="ses"))


def test_payu_and_razorpay_are_handed_out_when_configured():
    """Switching provider is the factory's job. Neither call leaves the machine."""
    payu = development(
        PAYMENT_PROVIDER="payu",
        PAYU_MERCHANT_KEY="merchant-key",
        PAYU_SALT="salt-value",
        PAYU_MODE="test",
    )
    razorpay = development(
        PAYMENT_PROVIDER="razorpay",
        RAZORPAY_KEY_ID="rzp_test_example",
        RAZORPAY_KEY_SECRET="secret_example",
        RAZORPAY_WEBHOOK_SECRET="whsec_example",
    )
    assert isinstance(get_payment_provider(payu), PayUPaymentProvider)
    assert isinstance(get_payment_provider(razorpay), RazorpayPaymentProvider)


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
    Production may start with console senders (otp.require_a_real_sender answers
    503 before a code is made); the factory refuses them too, as a second lock.
    """
    config = Settings(_env_file=None, **PRODUCTION)
    assert config.is_production and config.EMAIL_PROVIDER == "console"
    with pytest.raises(RuntimeError, match="EMAIL_PROVIDER is 'console'"):
        get_email_sender(config)


def test_console_phone_otp_is_never_handed_out_in_production():
    config = Settings(_env_file=None, **PRODUCTION)
    assert config.is_production and config.PHONE_OTP_PROVIDER == "console"
    with pytest.raises(RuntimeError, match="PHONE_OTP_PROVIDER is 'console'"):
        get_phone_otp_sender(config)


# --- No payments -------------------------------------------------------------


CUSTOMER = PaymentCustomer(first_name="Asha", email="asha@example.com", phone="9876543210")


@pytest.mark.parametrize(
    "call",
    [
        lambda p: p.start(150000, "INR", "SW-0001", CUSTOMER),
        lambda p: p.verify_return({}),
        lambda p: p.verify_webhook(b"{}", "sig"),
    ],
    ids=["start", "verify_return", "verify_webhook"],
)
def test_no_payment_provider_refuses_everything(call):
    with pytest.raises(PaymentsNotEnabled, match="Payments are not switched on") as caught:
        call(NoPaymentProvider())
    message = str(caught.value)
    assert "payu" in message
    assert "razorpay" in message


# --- The real senders --------------------------------------------------------

CODE = "482913"
RESEND_KEY = "re_secret_resend_key"
WHATSAPP_TOKEN = "EAAG_secret_whatsapp_token"
MSG91_KEY = "secret_msg91_authkey"
PROVIDER_LOGGER = "stomatalworld.providers"


class Recorder:
    """A MockTransport handler that keeps every request and answers as told."""

    def __init__(self, status=200, body=None, error=None):
        self.requests: list[httpx.Request] = []
        self.status = status
        self.body = {"id": "ok"} if body is None else body
        self.error = error

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.error is not None:
            raise self.error
        return httpx.Response(self.status, json=self.body)

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self))

    @property
    def only(self) -> httpx.Request:
        [request] = self.requests
        return request


def resend(recorder):
    return ResendEmailSender(
        RESEND_KEY, "StomatalWorld <hello@stomatalworld.app>", recorder.client()
    )


def whatsapp(recorder):
    return WhatsAppOtpSender("1234567890", WHATSAPP_TOKEN, "sw_sign_in", recorder.client())


def msg91(recorder):
    return Msg91OtpSender(MSG91_KEY, "tmpl_123", recorder.client())


SENDS = {
    "resend": lambda r: resend(r).send("ama@example.com", "Your code", f"Your code is {CODE}"),
    "whatsapp": lambda r: whatsapp(r).send_code("+919876543210", CODE),
    "msg91": lambda r: msg91(r).send_code("+919876543210", CODE),
}
SECRETS = {"resend": RESEND_KEY, "whatsapp": WHATSAPP_TOKEN, "msg91": MSG91_KEY}


def test_resend_gets_exactly_what_its_api_asks_for():
    recorder = Recorder()

    resend(recorder).send(
        "ama@example.com", "Your code", f"Your code is {CODE}", html="<b>482913</b>"
    )

    request = recorder.only
    assert request.method == "POST"
    assert str(request.url) == "https://api.resend.com/emails"
    assert request.headers["authorization"] == f"Bearer {RESEND_KEY}"
    assert request.headers["content-type"] == "application/json"
    assert json.loads(request.content) == {
        "from": "StomatalWorld <hello@stomatalworld.app>",
        "to": ["ama@example.com"],
        "subject": "Your code",
        "text": f"Your code is {CODE}",
        "html": "<b>482913</b>",
    }


def test_resend_leaves_html_out_when_there_is_none():
    recorder = Recorder()

    resend(recorder).send("ama@example.com", "Your code", "text only")

    assert "html" not in json.loads(recorder.only.content)


def test_whatsapp_sends_an_authentication_template():
    recorder = Recorder(body={"messages": [{"id": "wamid.x"}]})

    WhatsAppOtpSender(
        "1234567890", WHATSAPP_TOKEN, "sw_sign_in", recorder.client(), language="en_US"
    ).send_code("+919876543210", CODE)

    request = recorder.only
    assert request.method == "POST"
    assert str(request.url) == (
        f"https://graph.facebook.com/{WHATSAPP_API_VERSION}/1234567890/messages"
    )
    assert WHATSAPP_API_VERSION == "v25.0"
    assert request.headers["authorization"] == f"Bearer {WHATSAPP_TOKEN}"
    assert json.loads(request.content) == {
        "messaging_product": "whatsapp",
        "to": "919876543210",
        "type": "template",
        "template": {
            "name": "sw_sign_in",
            "language": {"code": "en_US"},
            "components": [
                {"type": "body", "parameters": [{"type": "text", "text": CODE}]},
                {
                    "type": "button",
                    "sub_type": "url",
                    "index": "0",
                    "parameters": [{"type": "text", "text": CODE}],
                },
            ],
        },
    }


def test_msg91_sends_the_code_to_its_otp_api():
    recorder = Recorder(body={"type": "success", "request_id": "abc"})

    msg91(recorder).send_code("+919876543210", CODE)

    request = recorder.only
    assert request.method == "POST"
    assert str(request.url.copy_with(query=None)) == "https://control.msg91.com/api/v5/otp"
    assert dict(request.url.params) == {
        "template_id": "tmpl_123",
        "mobile": "919876543210",
        "otp": CODE,
    }
    assert request.headers["authkey"] == MSG91_KEY


def test_msg91_answering_200_with_an_error_is_a_failure():
    recorder = Recorder(body={"type": "error", "message": f"could not send {CODE}"})

    with pytest.raises(DeliveryFailed, match="MSG91") as caught:
        msg91(recorder).send_code("+919876543210", CODE)

    assert CODE not in str(caught.value)


@pytest.mark.parametrize("status", [400, 401, 429, 500, 503])
@pytest.mark.parametrize("provider", SENDS)
def test_a_refusal_is_a_delivery_failure_with_the_status(provider, status):
    # The body quotes the request back, as providers' error answers sometimes
    # do, to show none of it reaches the exception.
    recorder = Recorder(
        status=status, body={"error": f"rejected {CODE} sent with {SECRETS[provider]}"}
    )

    with pytest.raises(DeliveryFailed) as caught:
        SENDS[provider](recorder)

    message = str(caught.value)
    assert str(status) in message
    assert CODE not in message
    assert SECRETS[provider] not in message
    assert "rejected" not in message


@pytest.mark.parametrize(
    "error",
    [httpx.ReadTimeout("timed out"), httpx.ConnectTimeout("timed out")],
    ids=["read", "connect"],
)
@pytest.mark.parametrize("provider", SENDS)
def test_a_timeout_is_a_delivery_failure(provider, error):
    with pytest.raises(DeliveryFailed, match="no answer within 10 seconds") as caught:
        SENDS[provider](Recorder(error=error))

    assert CODE not in str(caught.value)
    # The httpx error carries the request, and MSG91's carries the code in its
    # URL, so it is not chained on.
    assert caught.value.__cause__ is None
    assert caught.value.__suppress_context__


@pytest.mark.parametrize("provider", SENDS)
def test_an_unreachable_provider_is_a_delivery_failure(provider):
    with pytest.raises(DeliveryFailed, match="could not be reached"):
        SENDS[provider](Recorder(error=httpx.ConnectError("no route to host")))


@pytest.mark.parametrize("provider", SENDS)
def test_failures_are_logged_at_error_without_secrets(provider, caplog):
    recorder = Recorder(status=500, body={"echo": f"{CODE} {SECRETS[provider]}"})

    with caplog.at_level(logging.ERROR, logger=PROVIDER_LOGGER):
        with pytest.raises(DeliveryFailed):
            SENDS[provider](recorder)

    [record] = [r for r in caplog.records if r.name == PROVIDER_LOGGER]
    assert record.levelno == logging.ERROR
    assert "500" in record.getMessage()
    assert CODE not in caplog.text
    assert SECRETS[provider] not in caplog.text


def test_without_a_client_of_its_own_a_sender_uses_a_short_timeout(monkeypatch):
    seen = {}

    def fake_post(url, **kwargs):
        seen.update(kwargs)
        return httpx.Response(200, json={"id": "ok"}, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", fake_post)
    ResendEmailSender(RESEND_KEY, "hello@stomatalworld.app").send("ama@example.com", "s", "t")

    assert seen["timeout"] == 10


# --- The factories hand out the real senders ----------------------------------


def test_resend_is_chosen_by_email_provider():
    config = development(EMAIL_PROVIDER="resend", RESEND_API_KEY=RESEND_KEY)
    assert isinstance(get_email_sender(config), ResendEmailSender)


def test_whatsapp_is_chosen_by_phone_otp_provider():
    config = development(
        PHONE_OTP_PROVIDER="whatsapp",
        WHATSAPP_PHONE_NUMBER_ID="1234567890",
        WHATSAPP_ACCESS_TOKEN=WHATSAPP_TOKEN,
        WHATSAPP_OTP_TEMPLATE="sw_sign_in",
    )
    assert isinstance(get_phone_otp_sender(config), WhatsAppOtpSender)


def test_msg91_is_chosen_by_phone_otp_provider():
    config = development(
        PHONE_OTP_PROVIDER="msg91", MSG91_AUTH_KEY=MSG91_KEY, MSG91_OTP_TEMPLATE_ID="tmpl_123"
    )
    assert isinstance(get_phone_otp_sender(config), Msg91OtpSender)


def test_real_senders_honour_their_interfaces():
    assert issubclass(ResendEmailSender, EmailSender)
    assert issubclass(WhatsAppOtpSender, PhoneOtpSender)
    assert issubclass(Msg91OtpSender, PhoneOtpSender)


def test_a_real_sender_without_its_keys_says_which_are_missing():
    """Settings insist on the keys only in production; the factories do everywhere."""
    with pytest.raises(RuntimeError, match="RESEND_API_KEY"):
        get_email_sender(development(EMAIL_PROVIDER="resend"))
    with pytest.raises(RuntimeError, match="WHATSAPP_ACCESS_TOKEN, WHATSAPP_OTP_TEMPLATE"):
        get_phone_otp_sender(
            development(PHONE_OTP_PROVIDER="whatsapp", WHATSAPP_PHONE_NUMBER_ID="1")
        )
    with pytest.raises(RuntimeError, match="MSG91_AUTH_KEY, MSG91_OTP_TEMPLATE_ID"):
        get_phone_otp_sender(development(PHONE_OTP_PROVIDER="msg91"))


def test_real_senders_are_handed_out_in_production():
    """The production lock is on the console stand-ins only."""
    config = Settings(
        _env_file=None,
        **PRODUCTION,
        EMAIL_PROVIDER="resend",
        RESEND_API_KEY=RESEND_KEY,
        PHONE_OTP_PROVIDER="msg91",
        MSG91_AUTH_KEY=MSG91_KEY,
        MSG91_OTP_TEMPLATE_ID="tmpl_123",
    )
    assert isinstance(get_email_sender(config), ResendEmailSender)
    assert isinstance(get_phone_otp_sender(config), Msg91OtpSender)


# --- Simulated payments ------------------------------------------------------


def test_simulated_is_built_outside_production():
    from app.services.providers.payments import SimulatedPaymentProvider

    assert isinstance(
        get_payment_provider(development(PAYMENT_PROVIDER="simulated")), SimulatedPaymentProvider
    )


def test_simulated_opens_an_attempt_and_believes_only_its_own_signature():
    from app.services.providers.payments import (
        PaymentCustomer,
        PaymentRejected,
        SimulatedPaymentProvider,
    )

    provider = SimulatedPaymentProvider("k" * 40)
    customer = PaymentCustomer(first_name="Asha", email="a@example.com", phone="9876543210")
    started = provider.start(39900, "INR", "sw0123456789abcdef0123", customer)
    assert (started.provider, started.order_id, started.amount_minor) == (
        "simulated",
        "sw0123456789abcdef0123",
        39900,
    )

    payment_id = provider.new_payment_id()
    fields = {
        "receipt": "sw0123456789abcdef0123",
        "payment_id": payment_id,
        "status": "success",
        "signature": provider.sign("sw0123456789abcdef0123", payment_id, "success"),
    }
    verified = provider.verify_return(fields)
    assert (verified.outcome, verified.receipt, verified.provider_payment_id) == (
        "captured",
        "sw0123456789abcdef0123",
        payment_id,
    )

    # A success signature does not sign a failure, or another payment, or
    # another key's success.
    for forged in (
        {**fields, "signature": "forged"},
        {**fields, "status": "failure"},
        {**fields, "payment_id": "sim_pay_other"},
    ):
        with pytest.raises(PaymentRejected):
            provider.verify_return(forged)
    with pytest.raises(PaymentRejected):
        SimulatedPaymentProvider("j" * 40).verify_return(fields)
    with pytest.raises(PaymentRejected):
        provider.verify_webhook(b"{}", "anything")


def test_simulated_refuses_a_payment_of_nothing():
    from app.services.providers.payments import SimulatedPaymentProvider

    from app.services.providers.payments import PaymentCustomer, PaymentProviderError

    customer = PaymentCustomer(first_name="Asha", email="a@example.com", phone="9876543210")
    with pytest.raises(PaymentProviderError):
        SimulatedPaymentProvider("k" * 40).start(0, "INR", "sw0123456789abcdef0123", customer)
