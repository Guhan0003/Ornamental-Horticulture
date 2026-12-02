"""
Taking payment for an order.

Only a sketch until M5, which builds Razorpay here. The shape follows Razorpay
Standard Checkout: the server creates an order for the amount it decided, the
browser pays against it, and the server then checks two signatures, the one the
browser hands back and the one on Razorpay's webhook. Neither is believed
without that check.

Until then PAYMENT_PROVIDER is "none", and an order's payment is "due": the shop
confirms the order and collects the money itself (decision D4), so nothing
reaches a provider at all. Or it is "simulated", a stand-in shaped exactly like
Razorpay (create an order, then check a signature over the payment), so the
checkout can be built and tried end to end before Razorpay is verified. The
simulated provider is refused in production (app/core/config.py).

The orders code talks to a provider only through this interface
(app/services/orders/payments.py), so Razorpay drops in as one more class.
"""

import hashlib
import hmac
import secrets
from abc import ABC, abstractmethod

from app.core.config import Settings, settings


class PaymentsNotEnabled(RuntimeError):
    """Something asked for a payment while PAYMENT_PROVIDER is 'none'."""


class PaymentProvider(ABC):
    @abstractmethod
    def create_order(self, amount_minor: int, currency: str, receipt: str) -> dict:
        """
        Open a payment for `amount_minor` (paise, never a float) and return the
        provider's order, whose id the browser's checkout is started with.
        `receipt` is our own order number, so the two can be matched up.
        """

    @abstractmethod
    def verify_payment_signature(
        self, provider_order_id: str, payment_id: str, signature: str
    ) -> bool:
        """Whether the browser's "paid" message was really signed by the provider."""

    @abstractmethod
    def verify_webhook_signature(self, body: bytes, signature: str) -> bool:
        """
        Whether a webhook really came from the provider. Takes the raw body:
        the signature is over the exact bytes, so parsed and re-encoded JSON
        would not match.
        """


class NoPaymentProvider(PaymentProvider):
    """Refuses everything, loudly, so a payment cannot quietly half-happen."""

    def _refuse(self) -> None:
        raise PaymentsNotEnabled(
            "Payments are not switched on: PAYMENT_PROVIDER is 'none', so orders "
            "are paid for when the shop confirms them. Set PAYMENT_PROVIDER=razorpay "
            "to take payments here."
        )

    def create_order(self, amount_minor: int, currency: str, receipt: str) -> dict:
        self._refuse()

    def verify_payment_signature(
        self, provider_order_id: str, payment_id: str, signature: str
    ) -> bool:
        self._refuse()

    def verify_webhook_signature(self, body: bytes, signature: str) -> bool:
        # Refused rather than answered False: a webhook with no provider behind
        # it means something is misconfigured, and that should be heard.
        self._refuse()


class SimulatedPaymentProvider(PaymentProvider):
    """
    A pretend provider for development and staging. No money moves.

    It behaves as Razorpay will: `create_order` opens a payment and gives back
    an id, and a payment is believed only with a signature over the provider's
    order id and the payment id, an HMAC as Razorpay's is. Here the signature is
    made by `sign`, which stands in for the provider's own checkout page, with
    the server's SECRET_KEY, so a browser cannot forge a "paid".
    """

    ORDER_PREFIX = "sim_order_"
    PAYMENT_PREFIX = "sim_pay_"

    def __init__(self, key: str):
        self._key = key.encode()

    def create_order(self, amount_minor: int, currency: str, receipt: str) -> dict:
        if not isinstance(amount_minor, int) or amount_minor <= 0:
            raise ValueError("A payment is for a whole, positive number of paise.")
        return {
            "id": self.ORDER_PREFIX + secrets.token_urlsafe(12),
            "amount": amount_minor,
            "currency": currency,
            "receipt": receipt,
            "status": "created",
        }

    def new_payment_id(self) -> str:
        """The id the provider would give the payment the customer just made."""
        return self.PAYMENT_PREFIX + secrets.token_urlsafe(12)

    def sign(self, provider_order_id: str, payment_id: str) -> str:
        """What the provider's checkout hands back with a successful payment."""
        message = f"{provider_order_id}|{payment_id}".encode()
        return hmac.new(self._key, message, hashlib.sha256).hexdigest()

    def verify_payment_signature(
        self, provider_order_id: str, payment_id: str, signature: str
    ) -> bool:
        return hmac.compare_digest(self.sign(provider_order_id, payment_id), signature or "")

    def verify_webhook_signature(self, body: bytes, signature: str) -> bool:
        # A simulated payment sends no webhooks, so none is ever believed.
        return False


def get_payment_provider(config: Settings | None = None) -> PaymentProvider:
    """The provider PAYMENT_PROVIDER names."""
    config = settings if config is None else config
    provider = config.PAYMENT_PROVIDER

    if provider == "none":
        return NoPaymentProvider()

    if provider == "simulated":
        if config.is_production:
            # The settings refuse this at start-up; this is the second lock.
            raise RuntimeError("PAYMENT_PROVIDER 'simulated' is never used in production.")
        return SimulatedPaymentProvider(config.SECRET_KEY)

    raise NotImplementedError(
        f"PAYMENT_PROVIDER '{provider}' is not built yet; it arrives with M5 in "
        "app/services/providers/payments.py. Use 'none' until then."
    )
