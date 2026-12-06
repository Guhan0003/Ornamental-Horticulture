"""
Taking payment for an order.

Every provider sits behind one interface, and PAYMENT_PROVIDER picks which one
the shop actually uses. The orders code (app/services/orders/payments.py) talks
to a provider only through it.

- PayU is the one the shop uses: a hosted form the browser POSTs, so a card,
  UPI id or netbanking password never arrives here.
- Razorpay Standard Checkout is built the same way and stays unused until the
  setting names it.
- "simulated" is a stand-in for development and staging, with the same steps
  (start, then a signed reply), so the whole order can be tried without a
  gateway. It is refused in production (app/core/config.py).
- "none" is the default. An order's payment is then "due", and the shop
  collects it itself (decision D4), so nothing reaches a provider at all.

Money inside the app is integer paise. The only place it becomes a rupee
string is the PayU form, and that string is built by splitting paise, never by
adding floats.

No provider is believed without a signature. PayU's is a SHA-512 hash of
a fixed field list plus the salt. Razorpay's is HMAC-SHA256, one for the
browser and one for the webhook, the second over the raw body. The simulated
one is an HMAC with SECRET_KEY. A missing or mismatched signature is a failed
payment, never a success.
"""

import base64
import hashlib
import hmac
import json
import logging
import secrets
from collections.abc import Mapping
from dataclasses import dataclass, field
from urllib.parse import parse_qs

import httpx

from app.core.config import Settings, settings

logger = logging.getLogger("stomatalworld.providers")

# Same bound as the email senders: a customer is waiting, and a serverless
# function has its own limit behind that.
TIMEOUT = 10.0

PAYU_TEST_URL = "https://test.payu.in/_payment"
PAYU_LIVE_URL = "https://secure.payu.in/_payment"
# PayU's server-to-server API, where `verify_payment` says how a txnid ended.
PAYU_TEST_VERIFY_URL = "https://test.payu.in/merchant/postservice.php?form=2"
PAYU_LIVE_VERIFY_URL = "https://info.payu.in/merchant/postservice.php?form=2"
# Asking PayU happens while a customer waits for their order page, so it gets
# less time than opening a payment does.
CHECK_TIMEOUT = 5.0
RAZORPAY_ORDERS_URL = "https://api.razorpay.com/v1/orders"

# Not a description of the cart. It is a hash field, so it must stay free of
# "|" and must be the same string on the way out and, echoed, on the way back.
PAYU_PRODUCTINFO = "StomatalWorld plants"

# PayU's response can carry a masked card number, and its verify API a card
# token. Each is still a card detail, and this server does not keep those.
_CARD_FIELDS = frozenset(
    {
        "cardnum",
        "card_no",
        "cardnumber",
        "card_number",
        "name_on_card",
        "cardhash",
        "card_hash",
        "card_token",
        "cardtoken",
        "cvv",
        "ccvv",
    }
)


class PaymentsNotEnabled(RuntimeError):
    """Something asked for a payment while PAYMENT_PROVIDER is 'none'."""


class PaymentRejected(Exception):
    """
    The signature did not match, or a field the check needs was missing.

    The message is safe to log: it never includes the salt, the key or the body.
    """


class PaymentProviderError(RuntimeError):
    """
    The provider could not be reached or refused to open the payment.

    Nothing was charged. The message is for the logs and the shopper, and it
    does not quote the provider's answer, which can echo the request.
    """


@dataclass(frozen=True)
class PaymentCustomer:
    """The few fields a hosted checkout prints on its page. Never a card."""

    first_name: str
    email: str
    phone: str


@dataclass(frozen=True)
class CheckoutStart:
    """
    What the browser needs to open checkout, and nothing it could charge with
    on its own. PayU fills `action` and `fields` (the hash is one of the
    fields). Razorpay fills `key_id` (the public one), `order_id` and the amount.
    """

    provider: str
    action: str = ""
    fields: dict[str, str] = field(default_factory=dict)
    key_id: str = ""
    order_id: str = ""
    amount_minor: int = 0
    currency: str = "INR"


@dataclass(frozen=True)
class VerifiedPayment:
    """
    A return or a webhook whose signature matched.

    `outcome` is "captured" only when the provider's own success status was
    inside that signature. "failed" is a signed failure. "pending" is signed
    but not final, and must not be stored as either.
    """

    outcome: str
    receipt: str
    provider_payment_id: str = ""
    provider_order_id: str = ""
    amount_minor: int | None = None
    method: str = ""
    error_code: str = ""
    # The currency the provider reports, when it reports one. A capture in any
    # currency other than the attempt's is refused.
    currency: str = ""
    # The provider's own message, without any card field, for the payment record.
    details: dict = field(default_factory=dict)


@dataclass(frozen=True)
class WebhookNotice:
    """One signed webhook. `payment` is set when the event is a payment result."""

    event_id: str
    type: str
    payload: dict
    payment: VerifiedPayment | None = None


def paise_to_rupees(amount_minor: int) -> str:
    """
    10000 paise -> "100.00". Split, don't divide: a float would be able to
    land on "99.999999" and PayU would sign a different amount from ours.
    """
    if isinstance(amount_minor, bool) or not isinstance(amount_minor, int):
        raise PaymentProviderError("The amount has to be a whole number of paise.")
    if amount_minor < 0:
        raise PaymentProviderError("The amount cannot be negative.")
    rupees, paise = divmod(amount_minor, 100)
    return f"{rupees}.{paise:02d}"


def rupees_to_paise(amount: str) -> int:
    """PayU's "100.00" back into paise. Anything else is not an amount we sent."""
    text = (amount or "").strip()
    whole, dot, fraction = text.partition(".")
    if not dot or not whole.isdigit() or len(fraction) != 2 or not fraction.isdigit():
        raise PaymentRejected("The amount in the payment reply was not one we could read.")
    return int(whole) * 100 + int(fraction)


def _paise_from(amount: str) -> int | None:
    """
    An amount PayU's verify API reports ("449.00", "449.0" or "449"), in paise.
    None when it is not a plain amount of whole paise.
    """
    text = (amount or "").strip()
    whole, dot, fraction = text.partition(".")
    if not whole.isdigit() or (dot and not fraction.isdigit()) or len(fraction) > 2:
        return None
    return int(whole) * 100 + int(fraction.ljust(2, "0") or "0")


def _same(expected: str, presented: str) -> bool:
    """
    Constant-time compare. A missing signature, or one of a different length,
    is a mismatch: compare_digest wants two strings of the same length, and a
    short-circuit on length is not a success.
    """
    if not presented or len(presented) != len(expected):
        return False
    return hmac.compare_digest(expected, presented)


def _sha512(value: str) -> str:
    return hashlib.sha512(value.encode("utf-8")).hexdigest()


def payu_request_hash(
    *,
    key: str,
    txnid: str,
    amount: str,
    productinfo: str,
    firstname: str,
    email: str,
    salt: str,
    udf1: str = "",
    udf2: str = "",
    udf3: str = "",
    udf4: str = "",
    udf5: str = "",
) -> str:
    """
    Lowercase hex SHA-512 of PayU's request string. udf1–udf5 stay empty
    unless a caller deliberately fills them; the five extra pipes are part of
    the documented string, not unused room we put data in.

    key|txnid|amount|productinfo|firstname|email|udf1|udf2|udf3|udf4|udf5||||||SALT
    """
    raw = "|".join(
        [
            key,
            txnid,
            amount,
            productinfo,
            firstname,
            email,
            udf1,
            udf2,
            udf3,
            udf4,
            udf5,
            "",
            "",
            "",
            "",
            "",
            salt,
        ]
    )
    return _sha512(raw)


def payu_response_hash(
    *,
    salt: str,
    status: str,
    email: str,
    firstname: str,
    productinfo: str,
    amount: str,
    txnid: str,
    key: str,
    udf1: str = "",
    udf2: str = "",
    udf3: str = "",
    udf4: str = "",
    udf5: str = "",
    additional_charges: str = "",
) -> str:
    """
    The reverse of the request hash. When PayU adds a convenience fee it
    prepends `additionalCharges|`; that variant is a different string, and a
    hash of one must not be accepted as the other.

    SALT|status||||||udf5|udf4|udf3|udf2|udf1|email|firstname|productinfo|amount|txnid|key
    """
    raw = "|".join(
        [
            salt,
            status,
            "",
            "",
            "",
            "",
            "",
            udf5,
            udf4,
            udf3,
            udf2,
            udf1,
            email,
            firstname,
            productinfo,
            amount,
            txnid,
            key,
        ]
    )
    if additional_charges:
        raw = f"{additional_charges}|{raw}"
    return _sha512(raw)


def _field(value: str, limit: int) -> str:
    """A hash field. A "|" inside one would move the salt into the wrong place."""
    cleaned = "".join(ch for ch in value if ch.isprintable() and ch not in "|\r\n")
    return cleaned.strip()[:limit]


# The fields of a PayU reply that its response hash covers. Everything else in
# the reply (mihpayid, bank_ref_num, mode, net_amount_debit...) is not signed:
# the customer's browser carries the reply, so those could have been changed.
PAYU_SIGNED_FIELDS = (
    "status", "email", "firstname", "productinfo", "amount", "txnid", "key",
    "udf1", "udf2", "udf3", "udf4", "udf5", "additionalCharges",
)


def _udf(fields: Mapping[str, str], name: str) -> str:
    return fields.get(name, "") or ""


# Contact details a provider echoes back. The order already holds them, where an
# account deletion can blank them; a provider's message is kept for good, so they
# are left out of it.
_PERSONAL_FIELDS = frozenset(
    {"email", "phone", "address1", "address2", "contact", "vpa", "payer_vpa", "upi_va"}
)


def _without_card(fields: Mapping[str, str]) -> dict:
    """A provider's message as we keep it: no card field, no contact detail."""
    return {
        key: value
        for key, value in fields.items()
        if key.lower() not in _CARD_FIELDS and key.lower() not in _PERSONAL_FIELDS
    }


class PaymentProvider:
    """
    What both gateways can honestly do.

    `start` hands the browser a checkout it can open. `verify_return` checks
    the browser's "paid" message. `verify_webhook` checks a server-to-server
    notice against the raw bytes the signature was made over. A provider that
    cannot do one of them raises rather than pretending it did.

    `check` asks the provider itself how an attempt ended, for when neither the
    browser nor the webhook came back. Only providers with `can_check` have it.
    """

    can_check = False

    def check(self, receipt: str) -> VerifiedPayment | None:
        """
        How the attempt `receipt` ended, from the provider's own records: a
        VerifiedPayment ("captured", "failed" or "pending"), or None when the
        provider has no payment under that id (the customer never paid).
        Raises PaymentProviderError when the provider could not be asked.
        """
        raise NotImplementedError

    def start(
        self,
        amount_minor: int,
        currency: str,
        receipt: str,
        customer: PaymentCustomer,
        *,
        return_url: str = "",
        order_id: str = "",
    ) -> CheckoutStart:
        raise NotImplementedError

    def verify_return(self, fields: Mapping[str, str]) -> VerifiedPayment:
        raise NotImplementedError

    def verify_webhook(self, body: bytes, signature: str) -> WebhookNotice:
        raise NotImplementedError


class NoPaymentProvider(PaymentProvider):
    """Refuses everything, loudly, so a payment cannot quietly half-happen."""

    def _refuse(self) -> None:
        raise PaymentsNotEnabled(
            "Payments are not switched on: PAYMENT_PROVIDER is 'none', so an order's "
            "payment is collected by the shop when it confirms the order. Set "
            "PAYMENT_PROVIDER=payu to take payments here (or razorpay, built and unused)."
        )

    def start(
        self,
        amount_minor: int,
        currency: str,
        receipt: str,
        customer: PaymentCustomer,
        *,
        return_url: str = "",
        order_id: str = "",
    ) -> CheckoutStart:
        self._refuse()

    def verify_return(self, fields: Mapping[str, str]) -> VerifiedPayment:
        self._refuse()

    def verify_webhook(self, body: bytes, signature: str) -> WebhookNotice:
        # Refused rather than answered as a rejection: a webhook with no
        # provider behind it means something is misconfigured, and that should
        # be heard.
        self._refuse()


class PayUPaymentProvider(PaymentProvider):
    """
    PayU's hosted checkout.

    The server builds the form, including the hash, and the browser POSTs it
    to PayU. The card form is PayU's page. The reply is trusted only when the
    hash, rebuilt with our salt, matches the one PayU sent.
    """

    can_check = True

    def __init__(self, config: Settings, client: httpx.Client | None = None):
        self._key = config.PAYU_MERCHANT_KEY
        self._salt = config.PAYU_SALT
        live = config.PAYU_MODE == "live"
        self._action = PAYU_LIVE_URL if live else PAYU_TEST_URL
        self._verify_url = PAYU_LIVE_VERIFY_URL if live else PAYU_TEST_VERIFY_URL
        self._client = client

    def check(self, receipt: str) -> VerifiedPayment | None:
        """
        PayU's `verify_payment` for one txnid. The request is signed with
        sha512(key|command|txnid|salt); the answer comes over TLS from PayU's
        own API, so it is believed the way a matching hash is.

        "success" is captured, "failure" (and a bounced or dropped attempt) is
        failed, "Not Found" is None, and anything else ("pending", "in
        progress") is pending: not final, so it is neither paid nor failed.
        """
        command = "verify_payment"
        data = {
            "key": self._key,
            "command": command,
            "var1": receipt,
            "hash": _sha512(f"{self._key}|{command}|{receipt}|{self._salt}"),
        }
        post = self._client.post if self._client is not None else httpx.post
        try:
            response = post(self._verify_url, data=data, timeout=CHECK_TIMEOUT)
        except httpx.TimeoutException:
            logger.error("PayU's verify API did not answer within %s seconds", CHECK_TIMEOUT)
            raise PaymentProviderError("PayU did not answer.") from None
        except httpx.HTTPError as exc:
            logger.error("PayU's verify API could not be reached (%s)", type(exc).__name__)
            raise PaymentProviderError("PayU could not be reached.") from None
        if not response.is_success:
            logger.error("PayU's verify API answered HTTP %s", response.status_code)
            raise PaymentProviderError("PayU refused the check.")
        try:
            body = response.json()
        except (json.JSONDecodeError, ValueError):
            raise PaymentProviderError("PayU's answer could not be read.") from None

        details = body.get("transaction_details") if isinstance(body, dict) else None
        detail = details.get(receipt) if isinstance(details, dict) else None
        if not isinstance(detail, dict):
            # A refused request (a wrong key or hash) says so in `msg`, not here.
            if isinstance(body, dict) and body.get("status") == 0 and not details:
                logger.error("PayU refused the verify request: %s", str(body.get("msg"))[:120])
                raise PaymentProviderError("PayU refused the check.")
            return None
        if detail.get("txnid") not in (None, "", receipt):
            raise PaymentProviderError("PayU answered about a different payment.")

        status = str(detail.get("status") or "").strip().lower()
        if status == "not found":
            return None
        if status == "success":
            outcome = "captured"
        elif status in ("failure", "failed", "bounced", "dropped", "usercancelled"):
            outcome = "failed"
        else:
            outcome = "pending"

        amount_minor = _paise_from(str(detail.get("amt") or detail.get("transaction_amount") or ""))
        if outcome == "captured" and amount_minor is None:
            raise PaymentProviderError("PayU reported a payment with an amount we could not read.")
        mihpayid = str(detail.get("mihpayid") or "")
        return VerifiedPayment(
            outcome=outcome,
            receipt=receipt,
            provider_payment_id="" if mihpayid.lower() == "not found" else mihpayid,
            provider_order_id=receipt,
            amount_minor=amount_minor,
            method=str(detail.get("mode") or ""),
            error_code=str(detail.get("error_code") or "")[:64] if outcome == "failed" else "",
            currency="INR",
            details=_without_card(detail),
        )

    def start(
        self,
        amount_minor: int,
        currency: str,
        receipt: str,
        customer: PaymentCustomer,
        *,
        return_url: str = "",
        order_id: str = "",
    ) -> CheckoutStart:
        if currency != "INR":
            raise PaymentProviderError("PayU is set up for INR only.")
        if not return_url:
            raise PaymentProviderError("PayU needs an address to send the customer back to.")
        amount = paise_to_rupees(amount_minor)
        if amount_minor < 1:
            raise PaymentProviderError("There is nothing to charge.")
        firstname = _field(customer.first_name, 60) or "Customer"
        email = _field(customer.email, 80)
        productinfo = PAYU_PRODUCTINFO
        digest = payu_request_hash(
            key=self._key,
            txnid=receipt,
            amount=amount,
            productinfo=productinfo,
            firstname=firstname,
            email=email,
            salt=self._salt,
        )
        # surl and furl are the same address on purpose. Which one PayU posts
        # to is not what decides success; the hash and the status inside it do.
        # `order_id` is unused: PayU's id for the attempt is our receipt (txnid).
        fields = {
            "key": self._key,
            "txnid": receipt,
            "amount": amount,
            "productinfo": productinfo,
            "firstname": firstname,
            "email": email,
            "phone": _field(customer.phone, 15),
            "surl": return_url,
            "furl": return_url,
            "udf1": "",
            "udf2": "",
            "udf3": "",
            "udf4": "",
            "udf5": "",
            "hash": digest,
        }
        return CheckoutStart(
            provider="payu",
            action=self._action,
            fields=fields,
            amount_minor=amount_minor,
            currency=currency,
        )

    def _verify_fields(self, fields: Mapping[str, str]) -> VerifiedPayment:
        presented = (fields.get("hash") or "").strip().lower()
        if not presented:
            raise PaymentRejected("The payment signature was missing.")
        additional = fields.get("additionalCharges") or ""
        expected = payu_response_hash(
            salt=self._salt,
            status=fields.get("status", ""),
            email=fields.get("email", ""),
            firstname=fields.get("firstname", ""),
            productinfo=fields.get("productinfo", ""),
            amount=fields.get("amount", ""),
            txnid=fields.get("txnid", ""),
            key=self._key,
            udf1=_udf(fields, "udf1"),
            udf2=_udf(fields, "udf2"),
            udf3=_udf(fields, "udf3"),
            udf4=_udf(fields, "udf4"),
            udf5=_udf(fields, "udf5"),
            additional_charges=additional,
        )
        if not _same(expected, presented):
            raise PaymentRejected("The payment signature did not match.")
        status = (fields.get("status") or "").strip().lower()
        # The hash matched, so the status is PayU's. Only "success" is captured.
        if status == "success":
            outcome = "captured"
        elif status == "failure":
            outcome = "failed"
        else:
            outcome = "pending"
        try:
            amount_minor = rupees_to_paise(fields.get("amount", ""))
        except PaymentRejected:
            if outcome == "captured":
                raise
            amount_minor = None
        return VerifiedPayment(
            outcome=outcome,
            receipt=fields.get("txnid", ""),
            provider_payment_id=fields.get("mihpayid", "") or "",
            provider_order_id=fields.get("txnid", ""),
            amount_minor=amount_minor,
            method=fields.get("mode", "") or "",
            error_code=(fields.get("error") or "")[:64],
            # PayU is set up for INR only (start refuses anything else).
            currency="INR",
            details=_without_card(fields),
        )

    def verify_return(self, fields: Mapping[str, str]) -> VerifiedPayment:
        return self._verify_fields(fields)

    def verify_webhook(self, body: bytes, signature: str) -> WebhookNotice:
        # PayU signs the fields, not a separate header. `signature` is unused
        # for that reason; the hash travels inside the body.
        del signature
        fields = _form_body(body)
        verified = self._verify_fields(fields)
        # Keyed on the txnid, which is signed, not on mihpayid, which is not: a
        # signed body sent again with another mihpayid is the same notice.
        event_key = verified.receipt or hashlib.sha256(body).hexdigest()
        return WebhookNotice(
            event_id=f"payu:{event_key}:{verified.outcome}",
            type=f"payu.{verified.outcome}",
            payload=_without_card(fields),
            payment=verified,
        )


class RazorpayPaymentProvider(PaymentProvider):
    """
    Razorpay Standard Checkout.

    The server opens an order for the paise it decided. The browser pays
    against that order with checkout.js, then hands back a signature over
    "order_id|payment_id". The webhook is a second signature, over the raw
    body, made with the webhook secret rather than the key secret.
    """

    def __init__(self, config: Settings, client: httpx.Client | None = None):
        self._key_id = config.RAZORPAY_KEY_ID
        self._key_secret = config.RAZORPAY_KEY_SECRET
        self._webhook_secret = config.RAZORPAY_WEBHOOK_SECRET
        self._client = client

    def start(
        self,
        amount_minor: int,
        currency: str,
        receipt: str,
        customer: PaymentCustomer,
        *,
        return_url: str = "",
        order_id: str = "",
    ) -> CheckoutStart:
        # A second start for a payment we already opened must not open a second
        # order. `customer` and `return_url` are unused: Razorpay's checkout
        # reads them in the browser, and the order itself only needs the amount.
        del customer, return_url
        if currency != "INR":
            raise PaymentProviderError("Razorpay is set up for INR only.")
        if amount_minor < 1:
            raise PaymentProviderError("There is nothing to charge.")
        if not order_id:
            order_id = self._create_order(amount_minor, currency, receipt)
        return CheckoutStart(
            provider="razorpay",
            key_id=self._key_id,
            order_id=order_id,
            amount_minor=amount_minor,
            currency=currency,
        )

    def _create_order(self, amount_minor: int, currency: str, receipt: str) -> str:
        token = base64.b64encode(f"{self._key_id}:{self._key_secret}".encode()).decode("ascii")
        body = {
            "amount": amount_minor,
            "currency": currency,
            "receipt": receipt,
            "notes": {"receipt": receipt},
        }
        try:
            if self._client is None:
                response = httpx.post(
                    RAZORPAY_ORDERS_URL,
                    headers={"Authorization": f"Basic {token}"},
                    json=body,
                    timeout=TIMEOUT,
                )
            else:
                response = self._client.post(
                    RAZORPAY_ORDERS_URL,
                    headers={"Authorization": f"Basic {token}"},
                    json=body,
                    timeout=TIMEOUT,
                )
        except httpx.TimeoutException:
            logger.error("Razorpay did not answer within %s seconds", TIMEOUT)
            raise PaymentProviderError("Razorpay did not answer. Nothing was charged.") from None
        except httpx.HTTPError as exc:
            logger.error("Razorpay could not be reached (%s)", type(exc).__name__)
            raise PaymentProviderError("Razorpay could not be reached. Nothing was charged.") from None
        if not response.is_success:
            logger.error("Razorpay refused the order with HTTP %s", response.status_code)
            raise PaymentProviderError("Razorpay refused the order. Nothing was charged.")
        try:
            opened = response.json()
        except json.JSONDecodeError:
            raise PaymentProviderError("Razorpay's answer could not be read. Nothing was charged.")
        order_id = opened.get("id") if isinstance(opened, dict) else None
        if not order_id or opened.get("amount") != amount_minor:
            raise PaymentProviderError("Razorpay opened an order for a different amount.")
        return order_id

    def verify_return(self, fields: Mapping[str, str]) -> VerifiedPayment:
        order_id = fields.get("razorpay_order_id", "")
        payment_id = fields.get("razorpay_payment_id", "")
        presented = (fields.get("razorpay_signature") or "").strip().lower()
        if not order_id or not payment_id or not presented:
            raise PaymentRejected("The payment signature was missing.")
        expected = hmac.new(
            self._key_secret.encode("utf-8"),
            f"{order_id}|{payment_id}".encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        if not _same(expected, presented):
            raise PaymentRejected("The payment signature did not match.")
        return VerifiedPayment(
            outcome="captured",
            receipt="",
            provider_payment_id=payment_id,
            provider_order_id=order_id,
            details={"razorpay_order_id": order_id, "razorpay_payment_id": payment_id},
        )

    def verify_webhook(self, body: bytes, signature: str) -> WebhookNotice:
        presented = (signature or "").strip().lower()
        if not presented:
            raise PaymentRejected("The payment signature was missing.")
        expected = hmac.new(
            self._webhook_secret.encode("utf-8"),
            body,
            hashlib.sha256,
        ).hexdigest()
        if not _same(expected, presented):
            raise PaymentRejected("The payment signature did not match.")
        try:
            event = json.loads(body)
        except json.JSONDecodeError as exc:
            raise PaymentRejected("The webhook body was not JSON.") from exc
        if not isinstance(event, dict):
            raise PaymentRejected("The webhook body was not JSON.")
        payment = _razorpay_payment(event)
        event_id = hashlib.sha256(body).hexdigest()
        return WebhookNotice(
            event_id=f"razorpay:{event_id}",
            type=str(event.get("event") or "razorpay.event"),
            payload=event,
            payment=payment,
        )


def _razorpay_payment(event: dict) -> VerifiedPayment | None:
    """The payment inside a Razorpay event, or None when the event is not one."""
    name = str(event.get("event") or "")
    entity = (
        event.get("payload", {})
        .get("payment", {})
        .get("entity", {})
    )
    if not isinstance(entity, dict) or not entity.get("id"):
        return None
    status = str(entity.get("status") or "")
    if name == "payment.captured" or status == "captured":
        outcome = "captured"
    elif name == "payment.failed" or status == "failed":
        outcome = "failed"
    else:
        outcome = "pending"
    amount = entity.get("amount")
    notes = entity.get("notes") if isinstance(entity.get("notes"), dict) else {}
    error = entity.get("error_code") or entity.get("error_reason") or ""
    return VerifiedPayment(
        outcome=outcome,
        receipt=str(notes.get("receipt") or ""),
        provider_payment_id=str(entity.get("id") or ""),
        provider_order_id=str(entity.get("order_id") or ""),
        amount_minor=amount if isinstance(amount, int) else None,
        method=str(entity.get("method") or ""),
        error_code=str(error)[:64],
        currency=str(entity.get("currency") or "").upper(),
        details=_without_card({key: value for key, value in entity.items() if key != "card"}),
    )


def _form_body(body: bytes) -> dict[str, str]:
    """A PayU webhook is the same fields as the browser return, form-encoded."""
    if not body:
        raise PaymentRejected("The payment signature was missing.")
    text = body.decode("utf-8", errors="replace")
    if text.lstrip().startswith("{"):
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            raise PaymentRejected("The webhook body could not be read.") from exc
        if not isinstance(parsed, dict):
            raise PaymentRejected("The webhook body could not be read.")
        return {str(key): "" if value is None else str(value) for key, value in parsed.items()}
    parsed = parse_qs(text, keep_blank_values=True, strict_parsing=False)
    return {key: values[0] if values else "" for key, values in parsed.items()}


class SimulatedPaymentProvider(PaymentProvider):
    """
    A pretend provider for development and staging. No money moves.

    It takes the same steps as the real ones: `start` opens an attempt under our
    receipt, and a result is believed only with a signature over the receipt,
    the payment id and the status, made by `sign` with the server's SECRET_KEY.
    `sign` stands in for the provider's own page (the "Pay (test)" and
    "Fail (test)" buttons), so a browser cannot forge a "paid".
    """

    PAYMENT_PREFIX = "sim_pay_"

    def __init__(self, key: str):
        self._key = key.encode("utf-8")

    def start(
        self,
        amount_minor: int,
        currency: str,
        receipt: str,
        customer: PaymentCustomer,
        *,
        return_url: str = "",
        order_id: str = "",
    ) -> CheckoutStart:
        del customer, return_url, order_id
        if isinstance(amount_minor, bool) or not isinstance(amount_minor, int) or amount_minor < 1:
            raise PaymentProviderError("There is nothing to charge.")
        return CheckoutStart(
            provider="simulated",
            order_id=receipt,
            amount_minor=amount_minor,
            currency=currency,
        )

    def new_payment_id(self) -> str:
        """The id the provider would give the payment the customer just made."""
        return self.PAYMENT_PREFIX + secrets.token_urlsafe(12)

    def sign(self, receipt: str, payment_id: str, status: str) -> str:
        """What the provider's page hands back with a result."""
        message = f"{receipt}|{payment_id}|{status}".encode("utf-8")
        return hmac.new(self._key, message, hashlib.sha256).hexdigest()

    def verify_return(self, fields: Mapping[str, str]) -> VerifiedPayment:
        receipt = fields.get("receipt", "")
        payment_id = fields.get("payment_id", "")
        status = fields.get("status", "")
        presented = (fields.get("signature") or "").strip().lower()
        if not receipt or not payment_id or status not in ("success", "failure"):
            raise PaymentRejected("The payment signature was missing.")
        if not _same(self.sign(receipt, payment_id, status), presented):
            raise PaymentRejected("The payment signature did not match.")
        return VerifiedPayment(
            outcome="captured" if status == "success" else "failed",
            receipt=receipt,
            provider_payment_id=payment_id,
            provider_order_id=receipt,
            method="test",
            error_code="" if status == "success" else "test_failure",
            details={"receipt": receipt, "payment_id": payment_id, "status": status},
        )

    def verify_webhook(self, body: bytes, signature: str) -> WebhookNotice:
        # A simulated payment sends no webhooks, so none is ever believed.
        raise PaymentRejected("A simulated payment sends no webhooks.")


def get_payment_provider(config: Settings | None = None) -> PaymentProvider:
    """The provider PAYMENT_PROVIDER names. One of them, never both."""
    config = settings if config is None else config
    provider = config.PAYMENT_PROVIDER

    if provider == "none":
        return NoPaymentProvider()
    if provider == "simulated":
        if config.is_production:
            # The settings refuse this at start-up; this is the second lock.
            raise RuntimeError("PAYMENT_PROVIDER 'simulated' is never used in production.")
        return SimulatedPaymentProvider(config.SECRET_KEY)
    if provider == "payu":
        return PayUPaymentProvider(config)
    if provider == "razorpay":
        return RazorpayPaymentProvider(config)

    raise NotImplementedError(
        f"PAYMENT_PROVIDER '{provider}' is not a provider this shop knows. "
        "Use 'none', 'simulated', 'payu' or 'razorpay'."
    )
