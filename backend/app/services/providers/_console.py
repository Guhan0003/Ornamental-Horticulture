"""
What the console stand-ins share: one logger, and the rule that keeps them out
of production.

They log at WARNING on purpose. Nothing in the app configures logging, and
Python prints WARNING and above to the terminal by itself, so the code shows up
in the uvicorn window with no setup at all.
"""

import logging

from app.core.config import Settings

logger = logging.getLogger("stomatalworld.console_sender")


def refuse_in_production(config: Settings, setting: str) -> None:
    """
    In production a code on a `console` channel is already answered with a 503
    before it is made (otp.require_a_real_sender). This is the second lock: a
    console sender prints a customer's code into the server logs, so it is
    never handed out in production at all.
    """
    if config.is_production:
        raise RuntimeError(
            f"{setting} is 'console', which would print customers' codes into the "
            "production logs. Choose a real provider before sending anything."
        )
