"""
Sending email: sign-in codes now, receipts and order updates later.

`console` prints the email in the backend terminal; `resend` sends it through
Resend. Amazon SES is the planned step up once Resend's free allowance runs
out, but it needs boto3 first (see get_email_sender).
"""

from abc import ABC, abstractmethod

import httpx

from app.core.config import EMAIL_PROVIDER_KEYS, Settings, settings
from app.services.providers._console import logger, refuse_in_production
from app.services.providers._http import post_json, refuse_missing_keys

RESEND_URL = "https://api.resend.com/emails"


class EmailSender(ABC):
    @abstractmethod
    def send(self, to: str, subject: str, text: str, html: str | None = None) -> None:
        """
        Send one email. Plain text is required, because some clients show
        nothing else; HTML is optional.

        Raises DeliveryFailed when the provider could not take it.
        """


class ConsoleEmailSender(EmailSender):
    """Prints the email in the backend terminal instead of sending it."""

    def send(self, to: str, subject: str, text: str, html: str | None = None) -> None:
        # The text body is what carries the code, so that is what is printed;
        # the HTML would only bury it.
        logger.warning("[console email] to=%s subject=%s\n%s", to, subject, text)


class ResendEmailSender(EmailSender):
    """
    Resend's REST API (https://resend.com/docs/api-reference/emails/send-email).

    Free for 3,000 emails a month and 100 a day. The `from` domain must be
    verified in Resend, with its SPF and DKIM records on stomatalworld.app, or
    Resend refuses the send with a 403.
    """

    def __init__(self, api_key: str, sender: str, client: httpx.Client | None = None):
        self._api_key = api_key
        self._sender = sender
        self._client = client

    def send(self, to: str, subject: str, text: str, html: str | None = None) -> None:
        payload = {"from": self._sender, "to": [to], "subject": subject, "text": text}
        if html is not None:
            payload["html"] = html
        post_json(
            self._client,
            "Resend",
            RESEND_URL,
            headers={"Authorization": f"Bearer {self._api_key}"},
            json=payload,
        )


def get_email_sender(config: Settings | None = None) -> EmailSender:
    """The sender EMAIL_PROVIDER names."""
    config = settings if config is None else config
    provider = config.EMAIL_PROVIDER

    if provider == "console":
        refuse_in_production(config, "EMAIL_PROVIDER")
        return ConsoleEmailSender()

    if provider == "resend":
        refuse_missing_keys(config, "EMAIL_PROVIDER", EMAIL_PROVIDER_KEYS["resend"])
        return ResendEmailSender(config.RESEND_API_KEY, config.EMAIL_FROM)

    raise NotImplementedError(
        f"EMAIL_PROVIDER '{provider}' is not built. Amazon SES needs boto3, which "
        "would be a new dependency, so it waits for a decision on whether it is "
        "worth one. Use 'resend', or 'console' for local testing."
    )
