"""
Sending a sign-in code to a phone.

Only the console stand-in exists so far. WhatsApp (the plan's first choice,
decision D2) and MSG91 SMS arrive with M1, in this file, behind the same
`send_code`.
"""

from abc import ABC, abstractmethod

from app.core.config import Settings, settings
from app.services.providers._console import logger, refuse_in_production


class PhoneOtpSender(ABC):
    @abstractmethod
    def send_code(self, phone_e164: str, code: str) -> None:
        """
        Send `code` to a number in E.164 form (+91...). The code is generated,
        hashed and counted by the caller; a sender only delivers it.
        """


class ConsolePhoneOtpSender(PhoneOtpSender):
    """Prints the code in the backend terminal instead of sending it."""

    def send_code(self, phone_e164: str, code: str) -> None:
        logger.warning("[console OTP] %s code=%s", phone_e164, code)


def get_phone_otp_sender(config: Settings | None = None) -> PhoneOtpSender:
    """The sender PHONE_OTP_PROVIDER names."""
    config = settings if config is None else config
    provider = config.PHONE_OTP_PROVIDER

    if provider == "console":
        refuse_in_production(config, "PHONE_OTP_PROVIDER")
        return ConsolePhoneOtpSender()

    raise NotImplementedError(
        f"PHONE_OTP_PROVIDER '{provider}' is not built yet; it arrives with M1 in "
        "app/services/providers/phone_otp.py. Use 'console' until then."
    )
