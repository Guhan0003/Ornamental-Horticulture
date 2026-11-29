"""
Cleaning up an email address or an Indian phone number before it is stored or compared.

Every place that reads one from a customer goes through here, so "Asha@Example.com "
and "asha@example.com" are the same account, and "98765 43210", "09876543210" and
"+91 98765-43210" are the same phone.
"""

import re

# Indian mobile numbers are ten digits starting 6–9.
_INDIAN_MOBILE = re.compile(r"[6-9]\d{9}")


def normalize_email(value: str) -> str:
    return value.strip().lower()


def normalize_indian_phone(value: str) -> str | None:
    """
    `+91XXXXXXXXXX` for anything that is an Indian mobile number, or None.

    Accepts spaces, hyphens, brackets, a leading 0, and 91 or +91 in front.
    Landlines and other countries are refused for now: couriers and WhatsApp need
    a mobile, and every customer so far is in India.
    """
    digits = re.sub(r"[\s\-().]", "", value.strip())
    if digits.startswith("+"):
        if not digits.startswith("+91"):
            return None
        digits = digits[3:]
    elif len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]

    return f"+91{digits}" if _INDIAN_MOBILE.fullmatch(digits) else None
