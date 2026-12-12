"""
The minute's housekeeping: everything that has to happen without a customer.

    python scripts/tick.py

Run it from a systemd timer on the API host (deploy/stomatal-tick.timer). These
things need doing on a clock, and until this existed the first three only happened
as a side effect of somebody reading an order:

- **Orders that waited too long for payment** are cancelled and their stock put
  back on sale (`cancelling.expire_stale`). PayU is asked first, so an order that
  was in fact paid is placed rather than cancelled. Without a clock, a plant
  could sit off sale all night because the one person who would have triggered
  this went to bed.

- **A customer who paid and never came back** — closed the tab before PayU
  returned, and the webhook was missed too — leaves an order waiting on money
  that has already arrived. `expire_stale` asks PayU about those attempts, so the
  same pass finds them and places them.

- **After-payment tasks** (the "Order received" email) are retried
  (`after_payment.run_due`). They back off 1, 2, 4 ... minutes up to eight tries,
  which only means anything if something runs on those minutes.

- **The shop is told when money needs a person** (`alerts.sweep`): a task that
  gave up after all eight tries, or a refund that is owed and not yet made. One
  digest every few hours, never one email per item.

- **Reviews** (`reviews.upkeep`): a customer is emailed, some hours after their
  plants were delivered, to ask how they are; and photos and videos that ended up
  in no review are deleted.

Safe to run as often as you like, and safe to run twice at once: each order is
locked and re-checked, and each task is claimed with a short lease before it
runs. A run that finds nothing to do costs two indexed queries.

Exits 0 when it did its work (whether or not there was any), 1 if it could not —
so systemd records a failure and `systemctl status` shows why.
"""

import logging
import os
import sys
from pathlib import Path

# Run from anywhere: the backend folder is this file's parent's parent.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db.session import SessionLocal  # noqa: E402
from app.services.orders import after_payment, alerts, cancelling  # noqa: E402
from app.services.reviews import upkeep as review_upkeep  # noqa: E402

logger = logging.getLogger("stomatalworld.tick")


def tick() -> tuple[int, int, bool]:
    """
    Do the round. Returns (orders cancelled, tasks run from the backlog, alerted).

    The task pass comes first, and deliberately. `expire_stale` ends by running
    the due tasks itself (cancelling.py), because placing an order it finds was
    paid after all schedules that order's "Order received" email and it should go
    out in the same breath. Draining the backlog first therefore keeps the two
    counts meaningful: `ran` is what was waiting from earlier rounds, and
    anything expiring sets off its own follow-ups.

    The sweep comes last, so it sees what this round has just left behind: a task
    that has now given up for good, or an order cancelled with its money still
    held. It sends at most one digest every alerts.ALERT_EVERY.
    """
    db = SessionLocal()
    try:
        ran = after_payment.run_due(db)
        expired = cancelling.expire_stale(db)
        alerted = alerts.sweep(db)
        # Last, and never raises: a review must not hold up anybody's money.
        asked, deleted = review_upkeep.run(db)
        if asked or deleted:
            logger.info("tick: %s review(s) asked for, %s unused file(s) deleted", asked, deleted)
        return expired, ran, alerted
    finally:
        db.close()


def main() -> int:
    logging.basicConfig(
        level=os.environ.get("TICK_LOG_LEVEL", "INFO"),
        format="%(levelname)s %(name)s %(message)s",
    )
    try:
        expired, ran, alerted = tick()
    except Exception:  # noqa: BLE001 - the timer should see a failure, with the reason
        logger.exception("The tick could not finish")
        return 1

    if expired or ran or alerted:
        logger.info(
            "tick: %s unpaid order(s) cancelled, %s after-payment task(s) run, "
            "alert sent: %s",
            expired, ran, alerted,
        )
    else:
        # Most minutes. Kept at debug so the journal doesn't fill with "nothing".
        logger.debug("tick: nothing to do")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
