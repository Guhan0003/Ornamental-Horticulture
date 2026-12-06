"""
PayU and Razorpay: the hashes and the factory, then paying for an order with
PayU end to end: the signed form, the browser coming back, the webhook, a
failure and a retry, a payment that arrives after the order expired, and the
CHECKOUT_ENABLED switch.

Nothing here reaches PayU or Razorpay. Razorpay's order call is httpx.MockTransport.
Settings that are built go through Settings(_env_file=None); the ones a request
reads are the app settings with the keys patched on, so a developer's .env is
not what gets signed.
"""

import hashlib
import hmac
import json
import re
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import urlencode

import httpx
import pytest
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.order import Order, OrderEvent, Payment, PaymentEvent, PaymentRecord
from app.services.orders import payments as order_payments
from app.services.providers.payments import (
    PAYU_SIGNED_FIELDS,
    PAYU_LIVE_URL,
    PAYU_LIVE_VERIFY_URL,
    PAYU_TEST_URL,
    PAYU_TEST_VERIFY_URL,
    PaymentProviderError,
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
from tests.test_orders import (  # noqa: F401  (fixtures, used by name)
    ORDERS,
    PREVIEW,
    customer,
    outbox,
    pay_on_confirmation,
    placed,
    shop,
)

KEY = "merchant-key"
SALT = "salt-value"
RAZORPAY_KEY = "rzp_test_example"
RAZORPAY_SECRET = "secret_example"
RAZORPAY_WEBHOOK = "whsec_example"
CUSTOMER = PaymentCustomer(first_name="Asha", email="asha@example.com", phone="9876543210")
RETURN_URL = "http://api.test/api/v1/payments/payu/return"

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
        **{
            "PAYMENT_PROVIDER": "payu",
            "PAYU_MERCHANT_KEY": KEY,
            "PAYU_SALT": SALT,
            "PAYU_MODE": "test",
            **overrides,
        }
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




# --- paying for an order with PayU -------------------------------------------

RETURN = "/api/v1/payments/payu/return"
WEBHOOK = "/api/v1/payments/payu/webhook"
SHOP_URL = "http://shop.test"
TXNID = re.compile(r"^sw[0-9a-f]{20}$")
FORM = {"content-type": "application/x-www-form-urlencoded"}


class FakePayU:
    """
    PayU's verify API as the provider reaches it (httpx.post), with a ledger of
    how each txnid ended. A txnid not in it is "Not Found", as for a customer
    who never paid. A request not signed with our key and salt is refused, as
    PayU refuses it.
    """

    def __init__(self):
        self.ledger: dict[str, dict] = {}
        self.asked: list[str] = []
        self.calls = 0
        self.down = False

    def says(self, txnid, status="success", amount="399.00", mihpayid="mih-v", mode="CC"):
        self.ledger[txnid] = {
            "txnid": txnid,
            "status": status,
            "amt": amount,
            "mihpayid": mihpayid,
            "mode": mode,
            "error_code": "E000" if status == "success" else "E308",
        }

    def knows(self, reply):
        """
        PayU's own record of a reply it sent, as its verify API tells it: the same
        payment, with the fields its hash doesn't cover. Returns the reply.
        """
        detail = {key: value for key, value in reply.items() if key not in PAYU_SIGNED_FIELDS + ("hash",)}
        detail.update(txnid=reply["txnid"], status=reply["status"], amt=reply["amount"])
        self.ledger[reply["txnid"]] = detail
        return reply

    def __call__(self, url, data=None, timeout=None, **_):
        self.calls += 1
        if self.down:
            raise httpx.ConnectError("PayU is down")
        txnid = data["var1"]
        self.asked.append(txnid)
        if data["key"] != KEY or data["hash"] != _sha512(f"{KEY}|verify_payment|{txnid}|{SALT}"):
            return httpx.Response(200, json={"status": 0, "msg": "Invalid Hash."})
        known = txnid in self.ledger
        detail = self.ledger.get(txnid, {"mihpayid": "Not Found", "status": "Not Found"})
        return httpx.Response(
            200,
            json={
                "status": int(known),
                "msg": f"{int(known)} out of 1 Transactions Fetched Successfully",
                "transaction_details": {txnid: detail},
            },
        )


@pytest.fixture
def payu(monkeypatch):
    monkeypatch.setattr(settings, "PAYMENT_PROVIDER", "payu")
    monkeypatch.setattr(settings, "PAYU_MERCHANT_KEY", KEY)
    monkeypatch.setattr(settings, "PAYU_SALT", SALT)
    monkeypatch.setattr(settings, "PAYU_MODE", "test")
    monkeypatch.setattr(settings, "PUBLIC_SITE_URL", SHOP_URL)
    monkeypatch.setattr(settings, "PUBLIC_API_URL", "")
    # Asking PayU how a payment ended goes to this fake, never to PayU, and
    # starts each test with nothing remembered.
    api = FakePayU()
    monkeypatch.setattr(httpx, "post", api)
    monkeypatch.setattr(order_payments, "_checked", {})
    monkeypatch.setattr(order_payments, "_down_until", None)
    return api


def start(shop, headers, order):
    response = shop.client.post(f"{ORDERS}/{order['public_id']}/pay", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def reply_to(started, **overrides):
    """What PayU posts back for the form we gave it, signed with our salt."""
    form = started["fields"]
    fields = {
        "txnid": form["txnid"],
        "amount": form["amount"],
        "email": form["email"],
        "firstname": form["firstname"],
        **overrides,
    }
    return _reply(**fields)


def come_back(shop, fields):
    return shop.client.post(RETURN, data=fields, follow_redirects=False)


def read(shop, headers, order):
    response = shop.client.get(f"{ORDERS}/{order['public_id']}", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_payu_gets_a_signed_form_for_the_orders_total(shop, customer, payu, db_session):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    assert order["payment_provider"] == "payu"
    assert (order["status"], order["payment_status"]) == ("awaiting_payment", "pending")

    started = start(shop, headers, order)
    form = started["fields"]
    assert (started["mode"], started["action"]) == ("payu", PAYU_TEST_URL)
    assert TXNID.fullmatch(form["txnid"]) and form["txnid"] == started["payment_id"]
    assert form["amount"] == "399.00"
    assert form["surl"] == form["furl"] == f"http://testserver{RETURN}"
    assert (form["firstname"], form["email"], form["phone"]) == ("Asha", "asha@example.com", "9876543210")
    assert form["hash"] == payu_request_hash(
        key=KEY,
        txnid=form["txnid"],
        amount="399.00",
        productinfo=form["productinfo"],
        firstname="Asha",
        email="asha@example.com",
        salt=SALT,
    )
    assert SALT not in json.dumps(started)

    # PayU refuses a txnid it has seen, so opening the page again is a new attempt.
    again = start(shop, headers, order)
    assert again["fields"]["txnid"] != form["txnid"]
    assert db_session.scalar(select(func.count()).select_from(Payment)) == 2


def test_payu_returns_to_the_public_api_address_when_one_is_set(shop, customer, payu, monkeypatch):
    monkeypatch.setattr(settings, "PUBLIC_API_URL", "https://api.example.app/")
    asha, headers = customer()
    form = start(shop, headers, placed(shop, asha, headers))["fields"]
    assert form["surl"] == "https://api.example.app/api/v1/payments/payu/return"


def test_a_payu_success_places_and_pays_the_order_once(shop, customer, payu, db_session, outbox):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    started = start(shop, headers, order)

    back = come_back(shop, payu.knows(reply_to(started)))
    assert back.status_code == 303
    assert back.headers["location"] == f"{SHOP_URL}/orders/{order['public_id']}?from=payment"

    paid = read(shop, headers, order)
    assert (paid["status"], paid["payment_status"], paid["can_pay"]) == ("placed", "paid", False)
    db_session.expire_all()
    [row] = db_session.scalars(select(Payment)).all()
    assert (row.status, row.provider, row.provider_payment_id, row.method) == (
        "succeeded",
        "payu",
        "mih-1",
        "UPI",
    )
    assert [email["subject"] for email in outbox.emails] == [f"Order received: {order['number']}"]

    # PayU posting the same reply again changes nothing, and sends no second email.
    assert come_back(shop, reply_to(started)).status_code == 303
    assert len(outbox.emails) == 1
    assert read(shop, headers, order)["payment_status"] == "paid"


def test_a_tampered_payu_return_changes_nothing(shop, customer, payu, outbox):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    started = start(shop, headers, order)

    # A failure, re-labelled "success" after it was signed.
    forged = {**reply_to(started, status="failure"), "status": "success"}
    back = come_back(shop, forged)
    # Still sent to their order, which says it is not paid.
    assert back.headers["location"] == f"{SHOP_URL}/orders/{order['public_id']}?from=payment"
    unpaid = read(shop, headers, order)
    assert (unpaid["status"], unpaid["payment_status"]) == ("awaiting_payment", "pending")
    assert outbox.emails == []


def test_a_return_for_an_unknown_payment_goes_to_their_orders(shop, payu):
    back = come_back(shop, _reply(txnid="sw" + "0" * 20, amount="399.00"))
    assert back.headers["location"] == f"{SHOP_URL}/orders"
    back = come_back(shop, {"txnid": "../../evil", "hash": "x"})
    assert back.headers["location"] == f"{SHOP_URL}/orders"


def test_a_payu_amount_that_differs_is_not_believed(shop, customer, payu):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    started = start(shop, headers, order)

    come_back(shop, reply_to(started, amount="1.00"))
    assert read(shop, headers, order)["payment_status"] == "pending"


def test_a_payu_failure_lets_the_customer_try_again(shop, customer, payu, db_session):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    first = start(shop, headers, order)

    come_back(shop, reply_to(first, status="failure", error="E308", mihpayid="mih-f"))
    failed = read(shop, headers, order)
    assert (failed["status"], failed["payment_status"], failed["can_pay"]) == (
        "awaiting_payment",
        "failed",
        True,
    )

    second = start(shop, headers, order)
    assert second["fields"]["txnid"] != first["fields"]["txnid"]
    assert read(shop, headers, order)["payment_status"] == "pending"

    come_back(shop, reply_to(second, mihpayid="mih-2"))
    assert read(shop, headers, order)["payment_status"] == "paid"
    db_session.expire_all()
    rows = {row.provider_order_id: row for row in db_session.scalars(select(Payment))}
    assert (rows[first["payment_id"]].status, rows[first["payment_id"]].failure_reason) == (
        "failed",
        "E308",
    )
    assert rows[second["payment_id"]].status == "succeeded"


def test_the_payu_webhook_counts_a_payment_once(shop, customer, payu, db_session, outbox):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    started = start(shop, headers, order)
    body = urlencode(reply_to(started))

    # The customer closed the tab on PayU's page; the webhook still pays the order.
    for _ in range(2):
        response = shop.client.post(WEBHOOK, content=body, headers=FORM)
        assert response.status_code == 200, response.text
    assert read(shop, headers, order)["status"] == "placed"
    assert db_session.scalar(select(func.count()).select_from(PaymentEvent)) == 1
    assert len(outbox.emails) == 1

    # And the browser coming back afterwards changes nothing.
    come_back(shop, reply_to(started))
    assert len(outbox.emails) == 1


def test_a_forged_payu_webhook_is_refused_and_not_kept(shop, customer, payu, db_session):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    forged = {**reply_to(start(shop, headers, order)), "hash": "0" * 128}
    response = shop.client.post(WEBHOOK, content=urlencode(forged), headers=FORM)
    assert response.status_code == 400
    assert db_session.scalar(select(func.count()).select_from(PaymentEvent)) == 0
    assert read(shop, headers, order)["payment_status"] == "pending"


def test_a_payment_after_the_order_expired_is_kept_for_a_refund(
    shop, customer, payu, db_session, outbox
):
    asha, headers = customer()
    shop.stock("peace-lily", 3)
    order = placed(shop, asha, headers)
    started = start(shop, headers, order)
    assert shop.stock_of("peace-lily") == 2

    # The customer sat on PayU's page past the 30 minutes: the order is
    # cancelled and its plant goes back on sale.
    make_stale(db_session, 31)
    assert read(shop, headers, order)["status"] == "cancelled"
    assert shop.stock_of("peace-lily") == 3

    # Then the money arrives anyway. It is recorded, never lost, and flagged for a refund.
    come_back(shop, reply_to(started))
    late = read(shop, headers, order)
    assert (late["status"], late["payment_status"]) == ("cancelled", "paid")
    assert shop.stock_of("peace-lily") == 3
    db_session.expire_all()
    notes = [event.note for event in db_session.scalars(select(OrderEvent).order_by(OrderEvent.id))]
    assert notes[-1] == order_payments.REFUND_AFTER_CANCEL
    [row] = db_session.scalars(select(Payment)).all()
    assert row.status == "succeeded"
    assert outbox.emails == []  # no "Order received" for an order that isn't coming


def test_payu_routes_answer_only_when_payu_is_the_provider(shop, monkeypatch):
    monkeypatch.setattr(settings, "PAYMENT_PROVIDER", "simulated")
    assert come_back(shop, _reply()).status_code == 404
    assert shop.client.post(WEBHOOK, content=b"x=1", headers=FORM).status_code == 404


def test_checkout_off_keeps_ordering_on_whatsapp(shop, customer, payu, monkeypatch):
    asha, headers = customer()
    order = placed(shop, asha, headers)

    monkeypatch.setattr(settings, "CHECKOUT_ENABLED", False)
    assert shop.client.get("/api/v1/payments/config").json() == {
        "checkout_enabled": False,
        "provider": "payu",
    }
    preview = shop.client.post(PREVIEW, headers=headers)
    assert preview.status_code == 503
    assert preview.json()["detail"]["code"] == "checkout_off"
    again = shop.client.post(
        ORDERS,
        headers=headers,
        json={
            "address_id": asha.address_id,
            "expected_total_minor": 39900,
            "idempotency_key": "6a2c1f0e-0000-4000-8000-000000000002",
        },
    )
    assert again.status_code == 503

    # An order already placed can still be read and paid.
    come_back(shop, reply_to(start(shop, headers, order)))
    assert read(shop, headers, order)["payment_status"] == "paid"


def test_the_dashboard_lists_payments_with_their_order(shop, customer, payu):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    started = start(shop, headers, order)
    come_back(shop, payu.knows(reply_to(started)))

    assert shop.client.get("/api/v1/admin/payments").status_code == 401
    response = shop.client.get("/api/v1/admin/payments", headers=shop.admin)
    assert response.status_code == 200, response.text
    [row] = response.json()
    assert (
        row["order_number"],
        row["receipt"],
        row["provider_payment_id"],
        row["status"],
        row["method"],
    ) == (order["number"], started["payment_id"], "mih-1", "succeeded", "UPI")


def test_payu_gets_a_placeholder_email_when_the_order_has_none():
    order = SimpleNamespace(
        contact_name="  Asha Raman ", contact_phone="+919876543210", contact_email=None
    )
    customer = order_payments.customer_for(order)
    assert (customer.first_name, customer.email, customer.phone) == (
        "Asha",
        "919876543210@orders.stomatalworld.app",
        "9876543210",
    )


# --- asking PayU how a payment ended --------------------------------------------


def test_payu_check_signs_its_question_and_reads_a_capture():
    recorder = Recorder(
        body={
            "status": 1,
            "msg": "1 out of 1 Transactions Fetched Successfully",
            "transaction_details": {
                "sw0123": {
                    "txnid": "sw0123",
                    "status": "success",
                    "amt": "449.00",
                    "mihpayid": "31543818901",
                    "mode": "CC",
                    "error_code": "E000",
                }
            },
        }
    )
    found = PayUPaymentProvider(payu_config(), client=recorder.client()).check("sw0123")

    request = recorder.only
    assert str(request.url) == PAYU_TEST_VERIFY_URL
    sent = dict(httpx.QueryParams(request.content.decode()))
    assert sent == {
        "key": KEY,
        "command": "verify_payment",
        "var1": "sw0123",
        "hash": _sha512(f"{KEY}|verify_payment|sw0123|{SALT}"),
    }
    assert (found.outcome, found.receipt, found.amount_minor, found.provider_payment_id, found.method) == (
        "captured",
        "sw0123",
        44900,
        "31543818901",
        "CC",
    )
    assert found.error_code == ""


def test_payu_live_asks_the_live_verify_api():
    from tests.test_accounts_config import PAYU_LIVE, PRODUCTION, build

    recorder = Recorder(body={"status": 0, "transaction_details": {"t": {"status": "Not Found"}}})
    PayUPaymentProvider(build(PRODUCTION, **PAYU_LIVE), client=recorder.client()).check("t")
    assert str(recorder.only.url) == PAYU_LIVE_VERIFY_URL


@pytest.mark.parametrize(
    ("detail", "outcome"),
    [
        ({"status": "Not Found", "mihpayid": "Not Found"}, None),
        ({"status": "failure", "amt": "399.00", "error_code": "E308"}, "failed"),
        ({"status": "pending", "amt": "399.00"}, "pending"),
        ({"status": "in progress", "amt": "399.00"}, "pending"),
        ({"status": "success", "amt": "399.0"}, "captured"),
    ],
)
def test_payu_check_tells_paid_failed_pending_and_never_paid_apart(detail, outcome):
    body = {"status": 1, "transaction_details": {"t": detail}}
    found = PayUPaymentProvider(payu_config(), client=Recorder(body=body).client()).check("t")
    assert (found.outcome if found else None) == outcome
    if outcome == "captured":
        assert found.amount_minor == 39900


@pytest.mark.parametrize(
    "body",
    [
        {"status": 0, "msg": "Invalid Hash."},
        {"status": 1, "transaction_details": {"t": {"txnid": "other", "status": "success", "amt": "1.00"}}},
        {"status": 1, "transaction_details": {"t": {"status": "success", "amt": "lots"}}},
    ],
)
def test_payu_check_says_it_cannot_tell_rather_than_guess(body):
    provider = PayUPaymentProvider(payu_config(), client=Recorder(body=body).client())
    with pytest.raises(PaymentProviderError):
        provider.check("t")


def test_payu_check_unreachable_or_refusing_is_an_error_not_an_answer():
    def down(request):
        raise httpx.ConnectError("no route")

    for client in (
        httpx.Client(transport=httpx.MockTransport(down)),
        Recorder(status=500, body={}).client(),
    ):
        with pytest.raises(PaymentProviderError) as raised:
            PayUPaymentProvider(payu_config(), client=client).check("t")
        assert SALT not in str(raised.value)


def make_stale(db_session, minutes):
    """Every order placed, and every payment started, this many minutes ago."""
    then = datetime.now(timezone.utc) - timedelta(minutes=minutes)
    db_session.execute(update(Order).values(placed_at=then))
    db_session.execute(update(Payment).values(created_at=then))
    db_session.commit()


def notes_of(db_session):
    db_session.expire_all()
    return [event.note for event in db_session.scalars(select(OrderEvent).order_by(OrderEvent.id))]


def test_paid_on_payu_but_never_sent_back_the_order_page_finds_it_paid(
    shop, customer, payu, db_session, outbox
):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    started = start(shop, headers, order)
    txnid = started["fields"]["txnid"]

    # They paid on PayU's page, then closed it: no return, no webhook.
    payu.says(txnid, amount=started["fields"]["amount"], mihpayid="31543818901")
    order_payments._checked.clear()

    paid = read(shop, headers, order)
    assert (paid["status"], paid["payment_status"]) == ("placed", "paid")
    db_session.expire_all()
    [row] = db_session.scalars(select(Payment)).all()
    assert (row.status, row.provider_payment_id, row.method) == ("succeeded", "31543818901", "CC")
    assert [email["subject"] for email in outbox.emails] == [f"Order received: {order['number']}"]

    # The return turning up late after all changes nothing, and emails nobody twice.
    come_back(shop, reply_to(started, mihpayid="31543818901"))
    assert read(shop, headers, order)["payment_status"] == "paid"
    assert len(outbox.emails) == 1


def test_refreshing_the_order_page_asks_payu_once_in_a_while_not_every_time(
    shop, customer, payu
):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    txnid = start(shop, headers, order)["fields"]["txnid"]
    read(shop, headers, order)
    asked = len(payu.asked)

    for _ in range(4):
        assert read(shop, headers, order)["payment_status"] == "pending"
    assert payu.asked[asked:] == []  # remembered for a while

    order_payments._checked.clear()
    read(shop, headers, order)
    assert payu.asked[asked:] == [txnid]


def test_pressing_pay_again_after_paying_on_payu_opens_no_second_payment(
    shop, customer, payu, db_session
):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    started = start(shop, headers, order)
    payu.says(started["fields"]["txnid"], amount=started["fields"]["amount"])
    order_payments._checked.clear()

    again = shop.client.post(f"{ORDERS}/{order['public_id']}/pay", headers=headers)
    assert again.status_code == 409
    assert again.json()["detail"]["code"] == "nothing_to_pay"
    db_session.expire_all()
    assert db_session.scalar(select(func.count()).select_from(Payment)) == 1


def test_a_failure_payu_reports_lets_them_try_again(shop, customer, payu):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    started = start(shop, headers, order)
    payu.says(started["fields"]["txnid"], status="failure", amount=started["fields"]["amount"])
    order_payments._checked.clear()

    failed = read(shop, headers, order)
    assert (failed["status"], failed["payment_status"], failed["can_pay"]) == (
        "awaiting_payment",
        "failed",
        True,
    )


def test_an_older_attempts_failure_does_not_unsettle_a_newer_one(shop, customer, payu, db_session):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    first = start(shop, headers, order)
    second = start(shop, headers, order)
    payu.says(first["fields"]["txnid"], status="failure", amount=first["fields"]["amount"])
    order_payments._checked.clear()

    # They are paying on the newer one right now; the order must not say "failed".
    assert read(shop, headers, order)["payment_status"] == "pending"
    db_session.expire_all()
    rows = {row.provider_order_id: row.status for row in db_session.scalars(select(Payment))}
    assert rows == {first["payment_id"]: "created", second["payment_id"]: "created"}


def test_a_payu_capture_for_another_amount_is_not_believed(shop, customer, payu):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    started = start(shop, headers, order)
    payu.says(started["fields"]["txnid"], amount="1.00")
    order_payments._checked.clear()

    assert read(shop, headers, order)["payment_status"] == "pending"


def test_an_order_paid_on_payu_is_placed_not_cancelled_when_its_time_runs_out(
    shop, customer, payu, db_session, outbox
):
    asha, headers = customer()
    shop.stock("peace-lily", 3)
    order = placed(shop, asha, headers)
    started = start(shop, headers, order)
    payu.says(started["fields"]["txnid"], amount=started["fields"]["amount"])
    order_payments._checked.clear()
    make_stale(db_session, 31)

    # Read through the order list, which only runs the expiry sweep.
    listed = shop.client.get(ORDERS, headers=headers).json()["items"]
    assert [(row["status"], row["payment_status"]) for row in listed] == [("placed", "paid")]
    assert shop.stock_of("peace-lily") == 2  # the plant stays sold
    assert len(outbox.emails) == 1


def test_an_order_waits_while_payu_cannot_say_then_is_cancelled(shop, customer, payu, db_session):
    asha, headers = customer()
    shop.stock("peace-lily", 3)
    order = placed(shop, asha, headers)
    start(shop, headers, order)
    order_payments._checked.clear()
    payu.down = True

    make_stale(db_session, 31)
    assert shop.client.get(ORDERS, headers=headers).json()["items"][0]["status"] == "awaiting_payment"
    assert shop.stock_of("peace-lily") == 2

    # Past the grace too: cancelled anyway, so the plant goes back on sale.
    make_stale(db_session, 61)
    order_payments._checked.clear()
    assert shop.client.get(ORDERS, headers=headers).json()["items"][0]["status"] == "cancelled"
    assert shop.stock_of("peace-lily") == 3


def test_an_order_waits_while_its_payment_is_still_going_through(shop, customer, payu, db_session):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    started = start(shop, headers, order)
    payu.says(started["fields"]["txnid"], status="pending", amount=started["fields"]["amount"])
    order_payments._checked.clear()

    make_stale(db_session, 31)
    assert read(shop, headers, order)["status"] == "awaiting_payment"

    payu.says(started["fields"]["txnid"], amount=started["fields"]["amount"])
    order_payments._checked.clear()
    assert read(shop, headers, order)["payment_status"] == "paid"
    assert order_payments.REFUND_AFTER_CANCEL not in notes_of(db_session)


def test_an_order_payu_never_heard_of_is_cancelled_on_time(shop, customer, payu, db_session):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    start(shop, headers, order)
    order_payments._checked.clear()

    make_stale(db_session, 31)
    assert read(shop, headers, order)["status"] == "cancelled"


def test_a_late_failure_for_an_older_attempt_does_not_say_failed(shop, customer, payu, db_session):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    first = start(shop, headers, order)
    second = start(shop, headers, order)

    # PayU's webhook for the first attempt's failure lands while they pay on the second.
    body = urlencode(reply_to(first, status="failure", error="E308", mihpayid="mih-old"))
    assert shop.client.post(WEBHOOK, content=body, headers=FORM).status_code == 200

    assert read(shop, headers, order)["payment_status"] == "pending"
    come_back(shop, reply_to(second, mihpayid="mih-new"))
    assert read(shop, headers, order)["payment_status"] == "paid"


def test_a_return_and_webhook_at_once_count_one_payment(shop, customer, payu, db_session, outbox):
    """
    The one that waited for the lock read the attempt before the other saved it.
    It must read it again under the lock, not take one payment for two.
    """
    asha, headers = customer()
    order = placed(shop, asha, headers)
    started = start(shop, headers, order)
    verified = order_payments.get_payment_provider().verify_return(reply_to(started))
    # The return's own session, which read the attempt before the webhook saved it.
    other = Session(bind=db_session.get_bind())
    stale = other.scalar(select(Payment).where(Payment.provider_order_id == started["payment_id"]))
    assert stale.status == "created"

    body = urlencode(reply_to(started))
    assert shop.client.post(WEBHOOK, content=body, headers=FORM).status_code == 200

    order_payments.apply(other, verified, "return")
    other.commit()
    other.close()

    db_session.expire_all()
    assert db_session.scalar(select(func.count()).select_from(PaymentRecord)) == 1
    notes = [event.note for event in db_session.scalars(select(OrderEvent))]
    assert order_payments.REFUND_SECOND_PAYMENT not in notes
    assert read(shop, headers, order)["payment_status"] == "paid"
    assert len(outbox.emails) == 1


def test_a_return_that_breaks_still_sends_the_customer_to_their_order(shop, customer, payu, monkeypatch):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    started = start(shop, headers, order)

    def broken(db, fields):
        raise RuntimeError("database went away")

    monkeypatch.setattr(order_payments, "confirm_return", broken)
    response = shop.client.post(
        RETURN, content=urlencode(reply_to(started)), headers=FORM, follow_redirects=False
    )
    assert response.status_code == 303
    assert response.headers["location"].endswith(f"/orders/{order['public_id']}?from=payment")


# --- from the backend review ---------------------------------------------------


def test_the_ids_kept_for_a_payment_are_payus_own_not_the_browsers(shop, customer, payu, db_session, outbox):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    started = start(shop, headers, order)
    # PayU's record of the payment...
    payu.knows(reply_to(started, mihpayid="mih-real", mode="UPI", bank_ref_num="BANK-REAL"))

    # ...and the return as the customer's browser posted it, with the fields the
    # hash doesn't cover changed.
    come_back(shop, reply_to(started, mihpayid="mih-forged", mode="CC", bank_ref_num="BANK-FORGED"))

    assert read(shop, headers, order)["payment_status"] == "paid"
    db_session.expire_all()
    [payment] = db_session.scalars(select(Payment)).all()
    [record] = db_session.scalars(select(PaymentRecord)).all()
    assert (payment.provider_payment_id, payment.method) == ("mih-real", "UPI")
    assert (record.provider_payment_id, record.bank_ref) == ("mih-real", "BANK-REAL")


def test_while_payu_cant_confirm_a_payment_only_its_signed_fields_are_kept(
    shop, customer, payu, db_session, outbox
):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    started = start(shop, headers, order)
    payu.down = True

    come_back(shop, reply_to(started, mihpayid="mih-unsure", bank_ref_num="BANK-UNSURE"))

    # The status and amount are signed, so the payment counts...
    assert read(shop, headers, order)["payment_status"] == "paid"
    db_session.expire_all()
    [record] = db_session.scalars(select(PaymentRecord)).all()
    # ...but nothing outside the hash is kept for good.
    assert (record.provider_payment_id, record.bank_ref) == ("", "")
    assert "mihpayid" not in record.provider_payload


def test_a_signed_body_sent_again_with_other_ids_is_kept_once(shop, customer, payu, db_session, outbox):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    started = start(shop, headers, order)
    payu.knows(reply_to(started))

    for n in range(3):
        body = urlencode(reply_to(started, mihpayid=f"mih-{n}"))
        assert shop.client.post(WEBHOOK, content=body, headers=FORM).status_code == 200
        come_back(shop, reply_to(started, mihpayid=f"mih-{n}"))

    db_session.expire_all()
    types = [event.type for event in db_session.scalars(select(PaymentEvent))]
    assert sorted(types) == ["payu.captured", "payu.return.captured"]


def test_pressing_pay_near_the_end_leaves_time_to_finish(shop, customer, payu, db_session):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    db_session.execute(
        update(Order).values(placed_at=datetime.now(timezone.utc) - timedelta(minutes=29))
    )
    db_session.commit()
    start(shop, headers, order)  # Pay pressed at minute 29

    # Minute 31: PayU has nothing yet (they are still choosing UPI or a card).
    db_session.execute(
        update(Order).values(placed_at=datetime.now(timezone.utc) - timedelta(minutes=31))
    )
    db_session.commit()
    order_payments._checked.clear()
    assert read(shop, headers, order)["status"] == "awaiting_payment"

    # Past the grace too, it is cancelled whatever.
    make_stale(db_session, 61)
    order_payments._checked.clear()
    assert read(shop, headers, order)["status"] == "cancelled"


def test_a_failed_attempt_retried_on_payus_page_is_found_paid(shop, customer, payu, db_session, outbox):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    started = start(shop, headers, order)
    body = urlencode(reply_to(started, status="failure", error="E308"))
    assert shop.client.post(WEBHOOK, content=body, headers=FORM).status_code == 200
    assert read(shop, headers, order)["payment_status"] == "failed"

    # They tried again on PayU's page, under the same txnid, and it went
    # through; neither the browser nor the webhook came back.
    payu.says(started["fields"]["txnid"], amount=started["fields"]["amount"], mihpayid="mih-retry")
    make_stale(db_session, 31)
    order_payments._checked.clear()

    paid = read(shop, headers, order)
    assert (paid["status"], paid["payment_status"]) == ("placed", "paid")


def test_payu_down_is_not_asked_again_on_every_read(shop, customer, payu, db_session):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    start(shop, headers, order)
    make_stale(db_session, 31)
    payu.down = True

    for _ in range(3):
        order_payments._checked.clear()
        assert read(shop, headers, order)["status"] == "awaiting_payment"
    assert payu.calls == 1
