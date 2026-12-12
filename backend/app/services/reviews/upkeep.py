"""
The reviews' share of the minute's housekeeping (scripts/tick.py): ask for the
reviews it is time to ask for, and delete the files no review wants.

Never raises. The same round looks after customers' payments, and a review must
not be the reason that doesn't happen.
"""

import logging
from collections.abc import Callable

from sqlalchemy.orm import Session

from app.services.reviews import media, reminders

logger = logging.getLogger("stomatalworld.reviews")


def run(db: Session) -> tuple[int, int]:
    """Returns (emails sent, files deleted)."""
    return _safely(db, reminders.send_due), _safely(db, media.sweep)


def _safely(db: Session, job: Callable[[Session], int]) -> int:
    try:
        return job(db)
    except Exception:  # noqa: BLE001
        db.rollback()
        logger.exception("The reviews' housekeeping stopped early")
        return 0
