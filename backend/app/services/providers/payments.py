"""
Taking payment for an order.

Only a sketch until M5, which builds Razorpay here. The shape follows Razorpay
Standard Checkout: the server creates an order for the amount it decided, the
browser pays against it, and the server then checks two signatures, the one the
browser hands back and the one on Razorpay's webhook. Neither is believed
without that check.

Until then PAYMENT_PROVIDER is "none", and orders are paid for on WhatsApp
(decision D4), so nothing should reach this provider at all.
"""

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
            "are paid for on WhatsApp. Set PAYMENT_PROVIDER=razorpay to take "
            "payments here."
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


def get_payment_provider(config: Settings | None = None) -> PaymentProvider:
    """The provider PAYMENT_PROVIDER names."""
    config = settings if config is None else config
    provider = config.PAYMENT_PROVIDER

    if provider == "none":
        return NoPaymentProvider()

    raise NotImplementedError(
        f"PAYMENT_PROVIDER '{provider}' is not built yet; it arrives with M5 in "
        "app/services/providers/payments.py. Use 'none' until then."
    )
