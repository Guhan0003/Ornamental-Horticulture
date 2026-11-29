"""
What the real senders share: one way to call a provider over HTTP, and one way
for that call to fail.

Every failure, whatever its cause, comes out as DeliveryFailed with the
provider's name and, when there is one, the HTTP status. Never the code, never
the key and never the provider's answer: the message reaches the logs, and a
provider's error body can quote the request back, code and all.
"""

import logging

import httpx

from app.core.config import Settings
from app.services.providers.errors import DeliveryFailed

logger = logging.getLogger("stomatalworld.providers")

# A customer is waiting on the sign-in sheet while this runs, and a serverless
# function has its own limit behind that. Ten seconds covers a slow provider;
# past it, "try again" is the better answer.
TIMEOUT = 10.0


def post_json(
    client: httpx.Client | None,
    provider: str,
    url: str,
    *,
    headers: dict[str, str],
    json: dict,
    params: dict[str, str] | None = None,
) -> httpx.Response:
    """
    POST `json` to `url` and return the answer if it was a 2xx. Anything else
    raises DeliveryFailed. `client` is for tests; None uses a one-off client.
    """
    try:
        if client is None:
            response = httpx.post(
                url, headers=headers, json=json, params=params, timeout=TIMEOUT
            )
        else:
            response = client.post(
                url, headers=headers, json=json, params=params, timeout=TIMEOUT
            )
    except httpx.TimeoutException:
        logger.error("%s did not answer within %s seconds", provider, TIMEOUT)
        # `from None`: the httpx error carries the request, and a request can
        # carry the code (MSG91 takes it in the query string).
        raise DeliveryFailed(f"{provider}: no answer within {TIMEOUT:g} seconds") from None
    except httpx.HTTPError as exc:
        kind = type(exc).__name__
        logger.error("%s could not be reached (%s)", provider, kind)
        raise DeliveryFailed(f"{provider}: could not be reached ({kind})") from None

    if not response.is_success:
        logger.error("%s refused the message with HTTP %s", provider, response.status_code)
        raise DeliveryFailed(f"{provider}: refused with HTTP {response.status_code}")
    return response


def refuse_missing_keys(config: Settings, setting: str, keys: tuple[str, ...]) -> None:
    """
    The settings checks require these keys in production once accounts are on.
    In development nothing does, and a sender with an empty key would only fail
    at the provider with a 401; say what is missing here instead.
    """
    missing = [key for key in keys if not getattr(config, key)]
    if missing:
        raise RuntimeError(
            f"{setting} is '{getattr(config, setting)}', which needs "
            f"{', '.join(missing)} set before anything can be sent."
        )
