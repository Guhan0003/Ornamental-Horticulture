"""
PayU and Razorpay: the hashes, the switch, and one cart payment recorded twice.

Nothing here reaches PayU or Razorpay. Razorpay's order call is httpx.MockTransport.
Settings that are built go through Settings(_env_file=None); the ones a request
reads are the app settings with the keys patched on, so a developer's .env is
not what gets signed.
"""

import hashlib
import hmac
import json
from types import SimpleNamespace
from urllib.parse import urlencode

import httpx
import pytest
from sqlalchemy import func, select

from app.core.config import settings
from app.db.session import get_db
from app.main import create_app
from app.models.customer import Address
from app.models.payment import Payment, PaymentEvent
from app.services.providers.payments import (
    PAYU_LIVE_URL,
    PAYU_TEST_URL,
    RAZORPAY_ORDERS_URL,
    PayUPaymentProvider,
    PaymentCustomer,
    PaymentRejected,
    RazorpayPaymentProvider,
    get_payment_provider,
    paise_to_rupees,
    payu_request_hash,
    payu_response_hash,
)
from tests.conftest import TEST_EMAIL, TEST_PASSWORD
from tests.test_variants import default_of, make_plant

KEY = "merchant-key"
SALT = "salt-value"
RAZORPAY_KEY = "rzp_test_example"
RAZORPAY_SECRET = "secret_example"
RAZORPAY_WEBHOOK = "whsec_example"
CUSTOMER = PaymentCustomer(first_name="Asha", email="asha@example.com", phone="9876543210")
RETURN_URL = "http://api.test/api/v1/account/payments/payu/return"

# The documented request string, written out so a drift in the joiner is visible.
# udf1–udf5 empty, then the five extra empty fields, then the salt.
REQUEST_STRING = (
    "merchant-key|txn1|100.00|StomatalWorld plants|Asha|asha@example.com"
    "|||||||||||salt-value"
)
RESPONSE_STRING = (
    "salt-value|success|||||||||||asha@example.com|Asha|StomatalWorld plants"
    "|100.00|txn1|merchant-key"
)


def _development(**overrides):
    from app.core.config import Settings

    return Settings(_env_file=None, ENVIRONMENT="development", **overrides)


def payu_config(**overrides):
    return _development(
        PAYMENT_PROVIDER="payu",
        PAYU_MERCHANT_KEY=KEY,
        PAYU_SALT=SALT,
        PAYU_MODE="test",
        **overrides,
    )


def razorpay_config():
    return _development(
        PAYMENT_PROVIDER="razorpay",
        RAZORPAY_KEY_ID=RAZORPAY_KEY,
        RAZORPAY_KEY_SECRET=RAZORPAY_SECRET,
        RAZORPAY_WEBHOOK_SECRET=RAZORPAY_WEBHOOK,
    )


class Recorder:
    """A MockTransport handler that keeps every request and answers as told."""

    def __init__(self, status=200, body=None):
        self.requests = []
        self.status = status
        self.body = {"id": "order_test", "amount": 10000, "currency": "INR"} if body is None else body

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return httpx.Response(self.status, json=self.body)

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self))

    @property
    def only(self) -> httpx.Request:
        [request] = self.requests
        return request


def _sha512(value: str) -> str:
    return hashlib.sha512(value.encode("utf-8")).hexdigest()


# --- hashes and the factory ---------------------------------------------------


def test_paise_become_a_two_decimal_rupee_string_without_floats():
    assert paise_to_rupees(10000) == "100.00"
    assert paise_to_rupees(100) == "1.00"
    assert paise_to_rupees(1) == "0.01"
    assert paise_to_rupees(10) == "0.10"
    assert paise_to_rupees(39900) == "399.00"


def test_payu_request_hash_is_sha512_of_the_documented_string():
    parts = REQUEST_STRING.split("|")
    assert parts[0] == KEY
    assert parts[2] == "100.00"
    assert parts[5] == "asha@example.com"
    assert parts[6:16] == [""] * 10
    assert parts[-1] == SALT
    expected = _sha512(REQUEST_STRING)
    assert payu_request_hash(
        key=KEY,
        txnid="txn1",
        amount="100.00",
        productinfo="StomatalWorld plants",
        firstname="Asha",
        email="asha@example.com",
        salt=SALT,
    ) == expected
    assert expected == expected.lower()


def test_payu_response_hash_and_the_additional_charges_variant():
    parts = RESPONSE_STRING.split("|")
    assert parts[0] == SALT
    assert parts[1] == "success"
    assert parts[2:12] == [""] * 10
    assert parts[-1] == KEY
    plain = _sha512(RESPONSE_STRING)
    assert payu_response_hash(
        salt=SALT,
        status="success",
        email="asha@example.com",
        firstname="Asha",
        productinfo="StomatalWorld plants",
        amount="100.00",
        txnid="txn1",
        key=KEY,
    ) == plain
    charged = _sha512(f"10.00|{RESPONSE_STRING}")
    assert charged != plain
    assert payu_response_hash(
        salt=SALT,
        status="success",
        email="asha@example.com",
        firstname="Asha",
        productinfo="StomatalWorld plants",
        amount="100.00",
        txnid="txn1",
        key=KEY,
        additional_charges="10.00",
    ) == charged


def test_payu_form_posts_rupees_and_keeps_the_salt_off_it():
    started = PayUPaymentProvider(payu_config()).start(
        10000, "INR", "txn1", CUSTOMER, return_url=RETURN_URL
    )
    assert started.action == PAYU_TEST_URL
    assert started.fields["amount"] == "100.00"
    assert started.fields["hash"] == _sha512(REQUEST_STRING)
    assert SALT not in started.fields.values()
    assert started.fields["surl"] == RETURN_URL
    assert started.fields["furl"] == RETURN_URL


def test_payu_live_posts_to_the_live_gateway():
    from tests.test_accounts_config import PAYU_LIVE, PRODUCTION, build

    started = PayUPaymentProvider(build(PRODUCTION, **PAYU_LIVE)).start(
        10000, "INR", "txn1", CUSTOMER, return_url=RETURN_URL
    )
    assert started.action == PAYU_LIVE_URL


def _reply(**overrides):
    fields = {
        "status": "success",
        "email": "asha@example.com",
        "firstname": "Asha",
        "productinfo": "StomatalWorld plants",
        "amount": "100.00",
        "txnid": "txn1",
        "mihpayid": "mih-1",
        "mode": "UPI",
        "error": "",
        "udf1": "",
        "udf2": "",
        "udf3": "",
        "udf4": "",
        "udf5": "",
    }
    fields.update(overrides)
    additional = fields.pop("additionalCharges", "")
    fields["hash"] = payu_response_hash(
        salt=SALT,
        status=fields["status"],
        email=fields["email"],
        firstname=fields["firstname"],
        productinfo=fields["productinfo"],
        amount=fields["amount"],
        txnid=fields["txnid"],
        key=KEY,
        udf1=fields["udf1"],
        udf2=fields["udf2"],
        udf3=fields["udf3"],
        udf4=fields["udf4"],
        udf5=fields["udf5"],
        additional_charges=additional,
    )
    if additional:
        fields["additionalCharges"] = additional
    return fields


def test_a_tampered_payu_hash_is_rejected_and_a_matching_fee_is_not():
    provider = PayUPaymentProvider(payu_config())
    tampered = _reply()
    tampered["hash"] = tampered["hash"][:-1] + ("0" if tampered["hash"][-1] != "0" else "1")
    with pytest.raises(PaymentRejected, match="did not match"):
        provider.verify_return(tampered)
    missing = _reply()
    del missing["hash"]
    with pytest.raises(PaymentRejected, match="missing"):
        provider.verify_return(missing)

    # The fee variant is a different string. The plain hash must not pass for it,
    # and the hash that includes the fee must.
    charged = _reply(additionalCharges="10.00")
    plain_hash = _reply()["hash"]
    assert charged["hash"] != plain_hash
    accepted = provider.verify_return(charged)
    assert accepted.outcome == "captured"
    assert accepted.provider_payment_id == "mih-1"
    charged["hash"] = plain_hash
    with pytest.raises(PaymentRejected, match="did not match"):
        provider.verify_return(charged)


def test_payu_trusts_success_only_after_the_hash_matches():
    provider = PayUPaymentProvider(payu_config())
    assert provider.verify_return(_reply(status="success")).outcome == "captured"
    assert provider.verify_return(_reply(status="failure", error="E501")).outcome == "failed"
    assert provider.verify_return(_reply(status="pending")).outcome == "pending"


def test_factory_returns_the_provider_that_was_named():
    assert isinstance(get_payment_provider(_development()), type(get_payment_provider(_development())))
    none = get_payment_provider(_development(PAYMENT_PROVIDER="none"))
    payu = get_payment_provider(payu_config())
    razorpay = get_payment_provider(razorpay_config())
    assert type(none).__name__ == "NoPaymentProvider"
    assert isinstance(payu, PayUPaymentProvider)
    assert isinstance(razorpay, RazorpayPaymentProvider)


def _razorpay_signature(order_id, payment_id, secret=RAZORPAY_SECRET):
    return hmac.new(
        secret.encode(), f"{order_id}|{payment_id}".encode(), hashlib.sha256
    ).hexdigest()


def test_razorpay_opens_an_order_for_paise():
    recorder = Recorder(body={"id": "order_abc", "amount": 39900, "currency": "INR"})
    started = RazorpayPaymentProvider(razorpay_config(), recorder.client()).start(
        39900, "INR", "sw" + "ab" * 10, CUSTOMER
    )
    assert started.key_id == RAZORPAY_KEY
    assert started.order_id == "order_abc"
    assert started.amount_minor == 39900
    request = recorder.only
    assert request.method == "POST"
    assert str(request.url) == RAZORPAY_ORDERS_URL
    assert json.loads(request.content) == {
        "amount": 39900,
        "currency": "INR",
        "receipt": "sw" + "ab" * 10,
        "notes": {"receipt": "sw" + "ab" * 10},
    }
    scheme, token = request.headers["authorization"].split(" ", 1)
    import base64

    assert scheme == "Basic"
    assert base64.b64decode(token).decode() == f"{RAZORPAY_KEY}:{RAZORPAY_SECRET}"
    assert RAZORPAY_SECRET not in json.loads(request.content).values()


def test_razorpay_reuses_an_order_id_without_calling_again():
    recorder = Recorder()
    provider = RazorpayPaymentProvider(razorpay_config(), recorder.client())
    started = provider.start(10000, "INR", "sw" + "cd" * 10, CUSTOMER, order_id="order_existing")
    assert started.order_id == "order_existing"
    assert recorder.requests == []


def test_razorpay_browser_signature_and_webhook():
    provider = RazorpayPaymentProvider(razorpay_config())
    signature = _razorpay_signature("order_abc", "pay_abc")
    verified = provider.verify_return(
        {
            "razorpay_order_id": "order_abc",
            "razorpay_payment_id": "pay_abc",
            "razorpay_signature": signature,
        }
    )
    assert verified.outcome == "captured"
    assert verified.provider_payment_id == "pay_abc"
    bad = signature[:-1] + ("0" if signature[-1] != "0" else "1")
    with pytest.raises(PaymentRejected):
        provider.verify_return(
            {
                "razorpay_order_id": "order_abc",
                "razorpay_payment_id": "pay_abc",
                "razorpay_signature": bad,
            }
        )

    body = json.dumps(
        {
            "event": "payment.captured",
            "payload": {
                "payment": {
                    "entity": {
                        "id": "pay_abc",
                        "order_id": "order_abc",
                        "amount": 39900,
                        "status": "captured",
                        "method": "upi",
                        "notes": {"receipt": "sw" + "ab" * 10},
                    }
                }
            },
        }
    ).encode()
    webhook_sig = hmac.new(RAZORPAY_WEBHOOK.encode(), body, hashlib.sha256).hexdigest()
    notice = provider.verify_webhook(body, webhook_sig)
    assert notice.payment is not None
    assert notice.payment.outcome == "captured"
    assert notice.payment.amount_minor == 39900
    with pytest.raises(PaymentRejected):
        provider.verify_webhook(body + b" ", webhook_sig)
    with pytest.raises(PaymentRejected):
        provider.verify_webhook(body, webhook_sig[:-1] + "0")


def test_a_razorpay_refusal_does_not_quote_the_secret():
    def fail(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": f"rejected {RAZORPAY_SECRET}"})

    provider = RazorpayPaymentProvider(
        razorpay_config(), httpx.Client(transport=httpx.MockTransport(fail))
    )
    with pytest.raises(Exception, match="refused") as caught:
        provider.start(10000, "INR", "sw" + "ab" * 10, CUSTOMER)
    assert RAZORPAY_SECRET not in str(caught.value)


# --- the cart's payment -------------------------------------------------------


def _ready(db_session, make_customer, *, phone="+919876543210"):
    user, headers = make_customer(
        name="Asha Rao", email="asha@example.com", phone_e164=phone
    )
    db_session.add(
        Address(
            user_id=user.id,
            recipient_name="Asha Rao",
            recipient_phone=phone,
            line1="12 Lake Road",
            city="Chennai",
            state="Tamil Nadu",
            pincode="600001",
        )
    )
    db_session.commit()
    return user, headers


@pytest.fixture
def payu_client(db_session, monkeypatch):
    monkeypatch.setattr(settings, "CHECKOUT_ENABLED", True)
    monkeypatch.setattr(settings, "PAYMENT_PROVIDER", "payu")
    monkeypatch.setattr(settings, "PAYU_MERCHANT_KEY", KEY)
    monkeypatch.setattr(settings, "PAYU_SALT", SALT)
    monkeypatch.setattr(settings, "PAYU_MODE", "test")
    monkeypatch.setattr(settings, "PUBLIC_SITE_URL", "http://shop.test")
    application = create_app()
    application.dependency_overrides[get_db] = lambda: db_session
    with TestClient(application) as client:
        yield client


def TestClient(application):
    from fastapi.testclient import TestClient as Client

    return Client(application)


@pytest.fixture
def shop(payu_client, db_session, make_customer):
    login = payu_client.post(
        "/api/v1/auth/login", data={"username": TEST_EMAIL, "password": TEST_PASSWORD}
    )
    assert login.status_code == 200, login.text
    admin = {"Authorization": f"Bearer {login.json()['access_token']}"}
    make_plant(payu_client, admin, slug="peace-lily", price_minor=39900)
    user, headers = _ready(db_session, make_customer)
    added = payu_client.put(
        f"/api/v1/account/cart/items/{default_of(db_session).id}",
        headers=headers,
        json={"quantity": 1},
    )
    assert added.status_code == 200, added.text
    assert added.json()["checkout_ready"] is True
    return SimpleNamespace(client=payu_client, headers=headers, user=user, db=db_session)


def _start(shop):
    response = shop.client.post("/api/v1/account/payments", headers=shop.headers)
    assert response.status_code == 200, response.text
    assert SALT not in response.text
    return response.json()


def _stored(db_session, receipt):
    db_session.expire_all()
    return db_session.scalar(select(Payment).where(Payment.receipt == receipt))


def test_starting_twice_for_the_same_cart_is_one_payment(shop):
    first = _start(shop)
    second = _start(shop)
    assert first["receipt"] == second["receipt"]
    assert first["amount_minor"] == 39900
    assert first["fields"]["amount"] == "399.00"
    assert first["fields"]["txnid"] == first["receipt"]
    assert first["action"] == PAYU_TEST_URL
    assert shop.db.scalar(select(func.count()).select_from(Payment)) == 1


def test_a_tampered_return_does_not_capture(shop):
    started = _start(shop)
    reply = _reply(
        txnid=started["receipt"],
        amount=started["fields"]["amount"],
        email=started["fields"]["email"],
        firstname=started["fields"]["firstname"],
        productinfo=started["fields"]["productinfo"],
    )
    reply["hash"] = "0" * len(reply["hash"])
    response = shop.client.post(
        "/api/v1/account/payments/payu/return", data=reply, follow_redirects=False
    )
    assert response.status_code == 303
    assert response.headers["location"] == f"http://shop.test/payment/{started['receipt']}"
    assert _stored(shop.db, started["receipt"]).status == "created"


def test_a_captured_payment_confirmed_twice_stays_captured(shop):
    started = _start(shop)
    first = _reply(
        txnid=started["receipt"],
        amount=started["fields"]["amount"],
        email=started["fields"]["email"],
        firstname=started["fields"]["firstname"],
        productinfo=started["fields"]["productinfo"],
        mihpayid="mih-first",
    )
    second = _reply(
        txnid=started["receipt"],
        amount=started["fields"]["amount"],
        email=started["fields"]["email"],
        firstname=started["fields"]["firstname"],
        productinfo=started["fields"]["productinfo"],
        mihpayid="mih-second",
    )
    for reply in (first, second):
        response = shop.client.post(
            "/api/v1/account/payments/payu/return", data=reply, follow_redirects=False
        )
        assert response.status_code == 303
    payment = _stored(shop.db, started["receipt"])
    assert payment.status == "captured"
    assert payment.provider_payment_id == "mih-first"
    assert shop.db.scalar(select(func.count()).select_from(Payment)) == 1


def test_a_payu_webhook_is_processed_once_and_the_other_provider_is_rejected(shop):
    started = _start(shop)
    reply = _reply(
        txnid=started["receipt"],
        amount=started["fields"]["amount"],
        email=started["fields"]["email"],
        firstname=started["fields"]["firstname"],
        productinfo=started["fields"]["productinfo"],
        mihpayid="mih-hook",
    )
    body = urlencode(reply).encode()
    for _ in range(2):
        response = shop.client.post(
            "/api/v1/account/payments/payu/webhook",
            content=body,
            headers={"content-type": "application/x-www-form-urlencoded"},
        )
        assert response.status_code == 200, response.text
    shop.db.expire_all()
    assert _stored(shop.db, started["receipt"]).status == "captured"
    assert shop.db.scalar(select(func.count()).select_from(PaymentEvent)) == 1
    rejected = shop.client.post("/api/v1/account/payments/razorpay/webhook", content=b"{}")
    assert rejected.status_code == 404


def test_a_customer_who_cannot_order_is_refused(payu_client, make_customer):
    _, headers = make_customer(name="Asha", email="asha@example.com")
    response = payu_client.post("/api/v1/account/payments", headers=headers)
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "phone_required"


def test_an_empty_cart_cannot_be_paid(payu_client, db_session, make_customer):
    _, headers = _ready(db_session, make_customer)
    response = payu_client.post("/api/v1/account/payments", headers=headers)
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "cart_not_ready"


def test_none_keeps_the_cart_on_whatsapp(shop, monkeypatch):
    monkeypatch.setattr(settings, "PAYMENT_PROVIDER", "none")
    response = shop.client.post("/api/v1/account/payments", headers=shop.headers)
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["code"] == "payments_not_enabled"
    assert "payu" in detail["message"]
    assert "razorpay" in detail["message"]


def test_checkout_off_does_not_register_the_payment_routes(monkeypatch):
    monkeypatch.setattr(settings, "CHECKOUT_ENABLED", False)
    monkeypatch.setattr(settings, "PAYMENT_PROVIDER", "none")
    application = create_app()
    paths = [getattr(route, "path", "") for route in application.routes]
    assert not any("/account/payments" in path for path in paths)
    with TestClient(application) as client:
        response = client.get("/api/v1/payments/config")
    assert response.status_code == 200
    assert response.json() == {"checkout_enabled": False, "provider": "none"}


def test_admin_payments_are_a_read_only_list(client, admin_headers):
    assert client.get("/api/v1/admin/payments").status_code == 401
    response = client.get("/api/v1/admin/payments", headers=admin_headers)
    assert response.status_code == 200
    assert response.json() == []


@pytest.fixture
def razorpay_client(db_session, monkeypatch):
    monkeypatch.setattr(settings, "CHECKOUT_ENABLED", True)
    monkeypatch.setattr(settings, "PAYMENT_PROVIDER", "razorpay")
    monkeypatch.setattr(settings, "RAZORPAY_KEY_ID", RAZORPAY_KEY)
    monkeypatch.setattr(settings, "RAZORPAY_KEY_SECRET", RAZORPAY_SECRET)
    monkeypatch.setattr(settings, "RAZORPAY_WEBHOOK_SECRET", RAZORPAY_WEBHOOK)
    application = create_app()
    application.dependency_overrides[get_db] = lambda: db_session
    with TestClient(application) as client:
        yield client


def test_a_razorpay_payment_confirmed_twice_stays_captured(razorpay_client, db_session, make_customer):
    user, headers = _ready(db_session, make_customer)
    receipt = "sw" + "ef" * 10
    db_session.add(
        Payment(
            user_id=user.id,
            provider="razorpay",
            receipt=receipt,
            amount_minor=39900,
            currency="INR",
            status="created",
            provider_order_id="order_abc",
            provider_payment_id="",
            method="",
            error_code="",
        )
    )
    db_session.commit()

    def confirm(payment_id):
        return razorpay_client.post(
            "/api/v1/account/payments/razorpay/confirm",
            headers=headers,
            json={
                "razorpay_order_id": "order_abc",
                "razorpay_payment_id": payment_id,
                "razorpay_signature": _razorpay_signature("order_abc", payment_id),
            },
        )

    assert confirm("pay_abc").status_code == 200
    again = confirm("pay_other")
    assert again.status_code == 200
    assert again.json()["status"] == "captured"
    payment = _stored(db_session, receipt)
    assert payment.status == "captured"
    assert payment.provider_payment_id == "pay_abc"

    body = json.dumps(
        {
            "event": "payment.captured",
            "payload": {
                "payment": {
                    "entity": {
                        "id": "pay_hook",
                        "order_id": "order_abc",
                        "amount": 39900,
                        "status": "captured",
                        "method": "card",
                    }
                }
            },
        }
    ).encode()
    signature = hmac.new(RAZORPAY_WEBHOOK.encode(), body, hashlib.sha256).hexdigest()
    headers_hook = {
        "content-type": "application/json",
        "x-razorpay-signature": signature,
        "x-razorpay-event-id": "evt_1",
    }
    assert razorpay_client.post(
        "/api/v1/account/payments/razorpay/webhook", content=body, headers=headers_hook
    ).status_code == 200
    mutated = razorpay_client.post(
        "/api/v1/account/payments/razorpay/webhook",
        content=body + b" ",
        headers=headers_hook,
    )
    assert mutated.status_code == 400
    assert razorpay_client.post(
        "/api/v1/account/payments/razorpay/webhook", content=body, headers=headers_hook
    ).status_code == 200
    db_session.expire_all()
    assert _stored(db_session, receipt).provider_payment_id == "pay_abc"
    assert db_session.scalar(select(func.count()).select_from(PaymentEvent)) == 1
    wrong = razorpay_client.post("/api/v1/account/payments/payu/webhook", content=b"status=success")
    assert wrong.status_code == 404
