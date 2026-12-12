"""
Asking for a review: one email, some hours after an order is delivered, to a
customer who hasn't left one yet. (The shop's own pages ask from the moment it
is delivered; that is the website's doing, not this.)

`send_due` runs every minute (scripts/tick.py). It looks for the orders delivered
at least REVIEW_ASK_AFTER_HOURS ago and not asked about, writes a row for each,
and sends what is due, only between REVIEW_ASK_FROM_HOUR and
REVIEW_ASK_UNTIL_HOUR in India. The row is unique to the order, so each is asked
about once, ever. A failed email is tried again later, a few times.

The orders are found by looking rather than by being told, so orders know
nothing about reviews; and only the last LOOK_BACK, so switching this on, or a
day's outage, never emails people about plants they got weeks ago.
"""

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.order import Order, OrderItem
from app.models.review import Review, ReviewReminder
from app.services.orders import statuses as s
from app.services.orders.numbering import IST
from app.services.providers.email import get_email_sender
from app.services.reviews import emails

logger = logging.getLogger("stomatalworld.reviews")

EMAIL = "email"
PENDING = "pending"
SENT = "sent"
SKIPPED = "skipped"
FAILED = "failed"

LOOK_BACK = timedelta(days=3)
LEASE = timedelta(minutes=5)
MAX_ATTEMPTS = 5
RUN_AT_MOST = 10


def _now() -> datetime:
    return datetime.now(timezone.utc)


def switched_on() -> bool:
    if settings.REVIEW_ASK_AFTER_HOURS == 0:
        return False
    # In production `console` sends nothing. Wait for a real sender, rather than
    # marking customers asked who never were.
    return not (settings.is_production and settings.EMAIL_PROVIDER == "console")


def is_daytime(now: datetime) -> bool:
    hour = now.astimezone(IST).hour
    return settings.REVIEW_ASK_FROM_HOUR <= hour < settings.REVIEW_ASK_UNTIL_HOUR


def send_due(db: Session, now: datetime | None = None) -> int:
    """Ask whoever it is time to ask. Returns how many emails went."""
    now = now or _now()
    if not switched_on() or not is_daytime(now):
        return 0
    _write_rows(db, now)
    due = list(
        db.scalars(
            select(ReviewReminder.id)
            .where(ReviewReminder.status == PENDING, ReviewReminder.run_after <= now)
            .order_by(ReviewReminder.run_after, ReviewReminder.id)
            .limit(RUN_AT_MOST)
        )
    )
    return sum(_run_one(db, reminder_id, now) for reminder_id in due if _claim(db, reminder_id, now))


def _write_rows(db: Session, now: datetime) -> None:
    """A row for each order it is now time to ask about."""
    asked = select(ReviewReminder.order_id).where(ReviewReminder.channel == EMAIL)
    ready = db.scalars(
        select(Order.id)
        .where(
            Order.status == s.DELIVERED,
            Order.delivered_at <= now - timedelta(hours=settings.REVIEW_ASK_AFTER_HOURS),
            Order.delivered_at > now - LOOK_BACK,
            Order.id.not_in(asked),
        )
        .order_by(Order.delivered_at)
        .limit(RUN_AT_MOST)
    )
    for order_id in list(ready):
        try:
            with db.begin_nested():
                db.add(
                    ReviewReminder(
                        order_id=order_id, channel=EMAIL, status=PENDING, run_after=now, created_at=now
                    )
                )
        except IntegrityError:
            pass  # Another round got there first.
    db.commit()


def _claim(db: Session, reminder_id: int, now: datetime) -> bool:
    """Take it for LEASE, so two rounds at once never both send it."""
    claimed = db.execute(
        update(ReviewReminder)
        .where(
            ReviewReminder.id == reminder_id,
            ReviewReminder.status == PENDING,
            ReviewReminder.run_after <= now,
        )
        .values(run_after=now + LEASE, attempts=ReviewReminder.attempts + 1)
        .execution_options(synchronize_session=False)
    )
    db.commit()
    return claimed.rowcount == 1


def still_to_review(db: Session, order: Order) -> list[OrderItem]:
    """The order's plants its customer hasn't reviewed, and that are still sold."""
    reviewed = select(Review.plant_slug).where(Review.user_id == order.user_id)
    return list(
        db.scalars(
            select(OrderItem)
            .where(
                OrderItem.order_id == order.id,
                OrderItem.plant_id.is_not(None),
                OrderItem.plant_slug.not_in(reviewed),
            )
            .order_by(OrderItem.id)
        )
    )


def _run_one(db: Session, reminder_id: int, now: datetime) -> bool:
    """Send one. True if an email went."""
    reminder = db.get(ReviewReminder, reminder_id, populate_existing=True)
    order = db.get(Order, reminder.order_id, populate_existing=True)
    if order.status != s.DELIVERED:
        # Moved back from Delivered since: ask when it is really delivered.
        db.delete(reminder)
        db.commit()
        return False

    items = still_to_review(db, order) if order.user_id else []
    # Nowhere to send it, nothing left to ask, or the money went back.
    if not order.contact_email or not items or order.payment_status == s.REFUNDED:
        reminder.status = SKIPPED
        db.commit()
        return False

    email = emails.build(
        order, items, settings.PUBLIC_SITE_URL, production=settings.is_production
    )
    try:
        get_email_sender().send(order.contact_email, email.subject, email.text, email.html)
    except Exception as exc:  # noqa: BLE001 - one failed email must not stop the others
        db.rollback()
        reminder = db.get(ReviewReminder, reminder_id, populate_existing=True)
        reminder.last_error = f"{type(exc).__name__}: {exc}"[:500]
        if reminder.attempts >= MAX_ATTEMPTS:
            reminder.status = FAILED
        else:
            # 5, 10, 20, 40 minutes.
            reminder.run_after = now + timedelta(minutes=5 * 2 ** (reminder.attempts - 1))
        db.commit()
        logger.warning(
            "Asking about order %s failed, try %s of %s",
            order.number, reminder.attempts, MAX_ATTEMPTS, exc_info=True,
        )
        return False
    reminder.status = SENT
    reminder.sent_at = _now()
    reminder.last_error = ""
    db.commit()
    return True
