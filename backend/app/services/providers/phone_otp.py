"""
Sending a sign-in code to a phone.

`console` prints the code in the backend terminal. `whatsapp` sends it as a
WhatsApp authentication template through Meta's Cloud API, the plan's first
choice (decision D2): no DLT paperwork, and about half the price of an SMS.
`msg91` sends it as an SMS, the fallback if WhatsApp delivery proves poor.
"""

from abc import ABC, abstractmethod

import httpx

from app.core.config import PHONE_OTP_PROVIDER_KEYS, Settings, settings
from app.services.providers._console import logger, refuse_in_production
from app.services.providers._http import logger as http_logger
from app.services.providers._http import post_json, refuse_missing_keys
from app.services.providers.errors import DeliveryFailed

# Meta retires a Graph API version about two years after release. v21.0 is
# removed on 21 January 2027. v25.0 (released 18 February 2026) is what this
# sends on: the authentication-template message is the same shape as on v21.
WHATSAPP_API_VERSION = "v25.0"
WHATSAPP_URL = "https://graph.facebook.com/{version}/{phone_number_id}/messages"

MSG91_OTP_URL = "https://control.msg91.com/api/v5/otp"


class PhoneOtpSender(ABC):
    @abstractmethod
    def send_code(self, phone_e164: str, code: str) -> None:
        """
        Send `code` to a number in E.164 form (+91...). The code is generated,
        hashed and counted by the caller; a sender only delivers it.

        Raises DeliveryFailed when the provider could not take it.
        """


class ConsolePhoneOtpSender(PhoneOtpSender):
    """Prints the code in the backend terminal instead of sending it."""

    def send_code(self, phone_e164: str, code: str) -> None:
        logger.warning("[console OTP] %s code=%s", phone_e164, code)


class WhatsAppOtpSender(PhoneOtpSender):
    """
    Meta's WhatsApp Cloud API, with an authentication template.

    The template (WHATSAPP_OTP_TEMPLATE) is created and approved in WhatsApp
    Manager first, in the Authentication category. Meta writes its text
    ("<code> is your verification code") and adds the copy-code button.
    `language` is the code beside that template (English is "en", English (US)
    is "en_US"); a mismatch is refused.
    """

    def __init__(
        self,
        phone_number_id: str,
        access_token: str,
        template: str,
        client: httpx.Client | None = None,
        *,
        language: str = "en",
    ):
        self._url = WHATSAPP_URL.format(
            version=WHATSAPP_API_VERSION, phone_number_id=phone_number_id
        )
        self._access_token = access_token
        self._template = template
        self._language = language or "en"
        self._client = client

    def send_code(self, phone_e164: str, code: str) -> None:
        payload = {
            "messaging_product": "whatsapp",
            # The Cloud API takes the number as digits, country code first, no "+".
            "to": phone_e164.lstrip("+"),
            "type": "template",
            "template": {
                "name": self._template,
                "language": {"code": self._language},
                "components": [
                    {"type": "body", "parameters": [{"type": "text", "text": code}]},
                    # The copy-code button, which is how Meta's documentation
                    # shapes an authentication template. These components must
                    # match the template as it was approved: a one-tap or
                    # zero-tap template, or one approved without a button, is
                    # refused with a 400 until this is changed to match.
                    {
                        "type": "button",
                        "sub_type": "url",
                        "index": "0",
                        "parameters": [{"type": "text", "text": code}],
                    },
                ],
            },
        }
        post_json(
            self._client,
            "WhatsApp",
            self._url,
            headers={"Authorization": f"Bearer {self._access_token}"},
            json=payload,
        )


class Msg91OtpSender(PhoneOtpSender):
    """
    MSG91's OTP API, as an SMS.

    It only delivers once the shop is registered on TRAI's DLT platform, with
    the sender ID and the template's text approved there, and that template's
    DLT id entered on the MSG91 template (MSG91_OTP_TEMPLATE_ID). Before that,
    the operators block the message, however MSG91 answers.
    """

    def __init__(self, auth_key: str, template_id: str, client: httpx.Client | None = None):
        self._auth_key = auth_key
        self._template_id = template_id
        self._client = client

    def send_code(self, phone_e164: str, code: str) -> None:
        response = post_json(
            self._client,
            "MSG91",
            MSG91_OTP_URL,
            headers={"authkey": self._auth_key},
            # MSG91 takes these in the query string, the code included, which
            # is why nothing here ever logs the request URL.
            params={
                "template_id": self._template_id,
                # 91XXXXXXXXXX: the country code and number, no "+".
                "mobile": phone_e164.lstrip("+"),
                "otp": code,
            },
            json={},
        )
        # MSG91 answers some refusals (a bad template, a blocked number) with a
        # 200 and {"type": "error"}, so a 2xx alone is not proof it was taken.
        try:
            answer = response.json()
        except ValueError:
            answer = None
        if not isinstance(answer, dict) or answer.get("type") != "success":
            http_logger.error(
                "MSG91 answered HTTP %s without a success", response.status_code
            )
            raise DeliveryFailed(
                f"MSG91: answered HTTP {response.status_code} without a success"
            )


def get_phone_otp_sender(config: Settings | None = None) -> PhoneOtpSender:
    """The sender PHONE_OTP_PROVIDER names."""
    config = settings if config is None else config
    provider = config.PHONE_OTP_PROVIDER

    if provider == "console":
        refuse_in_production(config, "PHONE_OTP_PROVIDER")
        return ConsolePhoneOtpSender()

    refuse_missing_keys(config, "PHONE_OTP_PROVIDER", PHONE_OTP_PROVIDER_KEYS[provider])

    if provider == "whatsapp":
        return WhatsAppOtpSender(
            config.WHATSAPP_PHONE_NUMBER_ID,
            config.WHATSAPP_ACCESS_TOKEN,
            config.WHATSAPP_OTP_TEMPLATE,
            language=(config.WHATSAPP_OTP_LANGUAGE or "en").strip(),
        )

    if provider == "msg91":
        return Msg91OtpSender(config.MSG91_AUTH_KEY, config.MSG91_OTP_TEMPLATE_ID)

    raise NotImplementedError(f"PHONE_OTP_PROVIDER '{provider}' is not built.")
