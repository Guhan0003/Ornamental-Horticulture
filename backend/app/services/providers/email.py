"""
Sending email: sign-in codes now, receipts and order updates later.

Only the console stand-in exists so far. Resend and Amazon SES arrive with M1,
in this file, behind the same `send`.
"""

from abc import ABC, abstractmethod

from app.core.config import Settings, settings
from app.services.providers._console import logger, refuse_in_production


class EmailSender(ABC):
    @abstractmethod
    def send(self, to: str, subject: str, text: str, html: str | None = None) -> None:
        """
        Send one email. Plain text is required, because some clients show
        nothing else; HTML is optional.
        """


class ConsoleEmailSender(EmailSender):
    """Prints the email in the backend terminal instead of sending it."""

    def send(self, to: str, subject: str, text: str, html: str | None = None) -> None:
        # The text body is what carries the code, so that is what is printed;
        # the HTML would only bury it.
        logger.warning("[console email] to=%s subject=%s\n%s", to, subject, text)


def get_email_sender(config: Settings | None = None) -> EmailSender:
    """The sender EMAIL_PROVIDER names."""
    config = settings if config is None else config
    provider = config.EMAIL_PROVIDER

    if provider == "console":
        refuse_in_production(config, "EMAIL_PROVIDER")
        return ConsoleEmailSender()

    raise NotImplementedError(
        f"EMAIL_PROVIDER '{provider}' is not built yet; it arrives with M1 in "
        "app/services/providers/email.py. Use 'console' until then."
    )
