"""
Asking the shop to rebuild itself after a save.

The shop no longer fetches its plants; they are baked into the site at build
time (frontend/scripts/build-catalogue.js). That is what makes a QR scan open
on a file from the nearest CDN, with no sleeping server and no price that was
changed an hour ago.

The price of baking them is that a save has to reach the shop somehow. This is
how: a Vercel deploy hook, which is a URL that starts a new build when something
POSTs to it. Save a price, the shop rebuilds, and about ninety seconds later the
new price is live everywhere — bounded and predictable, in place of "up to an
hour, depending on when somebody last looked".

Two rules hold here. A rebuild must never be the reason a save appears to fail:
the row is already committed by the time this runs, so anything that goes wrong
is logged and swallowed, and the owner is told separately if it matters. And it
must never make the owner wait, so it is handed to a background task — unlike
the analytics signals, a save is a request somebody is actually sitting in front
of.

With no hook configured this does nothing, which is what local development and
the test suite want.
"""

import logging

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

# The hook answers immediately — it queues a build, it does not run one — so this
# only has to cover reaching Vercel at all.
TIMEOUT = 10


def hook_url() -> str:
    """Amplify webhook when set, otherwise the Vercel hook still in production."""
    return settings.REBUILD_HOOK_URL or settings.VERCEL_DEPLOY_HOOK_URL


def is_configured() -> bool:
    return bool(hook_url())


def request_rebuild(reason: str = "") -> bool:
    """
    Ask the host to rebuild the shop. Never raises. True if the ask got through.

    Several saves in a row ask several times. That is left alone on purpose:
    a host collapses builds queued on the same commit, and a few extra builds
    cost less than the machinery to hold a save back and wonder whether the last
    one made it.
    """
    url = hook_url()
    if not url:
        logger.debug("No deploy hook set, so nothing to rebuild for %s", reason or "a save")
        return False

    try:
        response = httpx.post(url, timeout=TIMEOUT)
    except httpx.HTTPError:
        # The save is already committed. The shop will catch up on the next one,
        # or on a deploy by hand.
        logger.warning("Could not reach the deploy hook after %s", reason, exc_info=True)
        return False

    if response.status_code >= 400:
        logger.warning(
            "The deploy hook refused the rebuild after %s (%s): %s",
            reason,
            response.status_code,
            response.text[:200],
        )
        return False

    logger.info("Asked the shop to rebuild after %s", reason or "a save")
    return True
