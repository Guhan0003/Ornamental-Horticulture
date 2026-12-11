"""
Telling the shop when money needs a human.

Two things can go quietly wrong once the shop takes payments, and until now
neither told anybody:

- **An after-payment task gave up.** Eight tries, then `failed`, and the only
  place that shows is a dashboard screen nobody has a reason to open. The usual
  one is the "Order received" email, so the customer paid and heard nothing.
- **A refund is owed.** Money arrived for a cancelled order, or twice for one
  order. The order says "Refund due" and waits for someone to notice.

So the tick (scripts/tick.py) sweeps for both and sends the shop one email.

**A digest, not an event stream.** One message listing everything outstanding, at
most once every ALERT_EVERY, rather than one per item. A shop that is having a bad
morning should not get forty emails, and an alert nobody reads is the same as no
alert. The watermark lives in `site_settings`, whose `read()` ignores keys it does
not know, so it never reaches the public settings endpoint.

Nothing here raises. An alert that cannot be sent is logged and tried again on the
next sweep, because failing to warn must not also break the housekeeping.
"""

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.order import AfterPaymentTask, Order, PaymentRecord
from app.models.site_setting import SiteSetting
from app.services.orders import refunds as refunds_service
from app.services.orders import statuses as s
from app.services.providers.email import get_email_sender
from app.services.rupees import rupees

logger = logging.getLogger("stomatalworld.alerts")

# One digest per this long, however much is outstanding.
ALERT_EVERY = timedelta(hours=6)
# Not one of site_settings.KEYS, so read() leaves it out of the public answer.
WATERMARK_KEY = "alerts.money_last_sent"
# Enough to act on; the dashboard has the rest.
AT_MOST = 20

FAILED = "failed"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def alert_to() -> str:
    """Where the shop's alerts go: ALERT_EMAIL, or the dashboard login."""
    return (settings.ALERT_EMAIL or settings.ADMIN_EMAIL).strip()


def failed_tasks(db: Session, limit: int = AT_MOST) -> list[tuple[AfterPaymentTask, str]]:
    """Tasks that gave up, newest first, with their order's number."""
    rows = db.execute(
        select(AfterPaymentTask, Order.number)
        .join(Order, Order.id == AfterPaymentTask.order_id)
        .where(AfterPaymentTask.status == FAILED)
        .order_by(AfterPaymentTask.id.desc())
        .limit(limit)
    ).all()
    return [(task, number) for task, number in rows]


def refunds_outstanding(db: Session, limit: int = AT_MOST) -> list[Order]:
    """
    Orders a refund is still owed on: paid then cancelled, or paid twice, and not
    yet refunded. The same rule the dashboard shows, asked across every order
    rather than one page of them.
    """
    candidates = list(
        db.scalars(
            select(Order)
            .outerjoin(PaymentRecord, PaymentRecord.order_id == Order.id)
            .where(
                (
                    (Order.status == s.CANCELLED) & (Order.payment_status == s.PAID)
                )
                | PaymentRecord.refund_due.is_(True)
            )
            .order_by(Order.id.desc())
            .distinct()
            .limit(limit * 2)
        )
    )
    if not candidates:
        return []
    done = refunds_service.fully_refunded(db, [order.id for order in candidates])
    return [order for order in candidates if order.id not in done][:limit]


def _watermark(db: Session) -> datetime | None:
    row = db.get(SiteSetting, WATERMARK_KEY)
    if row is None or not row.value:
        return None
    try:
        return _as_utc(datetime.fromisoformat(row.value))
    except ValueError:
        return None


def _stamp(db: Session, now: datetime) -> None:
    row = db.get(SiteSetting, WATERMARK_KEY)
    if row is None:
        db.add(SiteSetting(key=WATERMARK_KEY, value=now.isoformat()))
    else:
        row.value = now.isoformat()
    db.commit()


def _message(tasks, orders) -> tuple[str, str]:
    """The digest, as a subject and plain text. Deliberately plain: it is a page."""
    lines: list[str] = []
    if tasks:
        lines.append(f"{len(tasks)} after-payment task(s) gave up:")
        for task, number in tasks:
            lines.append(f"  - {number}: {task.action} — {task.last_error or 'no reason recorded'}")
        lines.append("")
        lines.append("Retry them in the dashboard: Payments -> the failed list.")
        lines.append("")
    if orders:
        lines.append(f"{len(orders)} order(s) are owed a refund:")
        for order in orders:
            lines.append(
                f"  - {order.number}: {rupees(order.total_minor)}, {order.status}"
                f"/{order.payment_status}"
            )
        lines.append("")
        lines.append(
            "Refund in PayU, then record it on the order so it stops showing as due."
        )
        lines.append("")

    what = []
    if tasks:
        what.append(f"{len(tasks)} stuck task{'s' if len(tasks) != 1 else ''}")
    if orders:
        what.append(f"{len(orders)} refund{'s' if len(orders) != 1 else ''} due")
    subject = f"StomatalWorld: {' and '.join(what)}"
    lines.append("You are getting this because something about money needs a person.")
    lines.append(f"At most one of these every {int(ALERT_EVERY.total_seconds() // 3600)} hours.")
    return subject, "\n".join(lines)


def sweep(db: Session, now: datetime | None = None, *, force: bool = False) -> bool:
    """
    Look for money that needs a person and, if the cooldown has passed, send the
    shop one digest. Returns whether an email went. Never raises.

    `force` skips the cooldown, for the dashboard's "send it now" and the tests.
    """
    now = now or _now()
    try:
        tasks = failed_tasks(db)
        orders = refunds_outstanding(db)
    except SQLAlchemyError:
        db.rollback()
        logger.warning("Could not look for money needing attention", exc_info=True)
        return False

    if not tasks and not orders:
        return False

    if not force:
        last = _watermark(db)
        if last is not None and now - last < ALERT_EVERY:
            return False

    to = alert_to()
    if not to:
        logger.error(
            "%s task(s) failed and %s refund(s) are due, but no ALERT_EMAIL or "
            "ADMIN_EMAIL is set to tell anyone",
            len(tasks), len(orders),
        )
        return False

    subject, text = _message(tasks, orders)
    try:
        get_email_sender().send(to, subject, text)
    except Exception:  # noqa: BLE001 - warning about a problem must not become one
        logger.warning("Could not send the money alert", exc_info=True)
        return False

    try:
        _stamp(db, now)
    except SQLAlchemyError:
        # The mail went; only the watermark failed. Another may follow early.
        db.rollback()
        logger.warning("Could not record that the money alert was sent", exc_info=True)
    logger.info(
        "Money alert sent to the shop: %s stuck task(s), %s refund(s) due",
        len(tasks), len(orders),
    )
    return True
