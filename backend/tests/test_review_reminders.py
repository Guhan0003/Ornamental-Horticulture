"""
The email that asks for a review: when it goes, who to, that it goes once, and
that nothing about it can disturb the rest of the housekeeping.
"""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.models.order import Order
from app.models.review import ReviewReminder
from app.services.orders.numbering import IST
from app.services.reviews import media, reminders, upkeep
from tests.test_orders import Sent, admin_move, customer, pay_on_confirmation, placed, shop  # noqa: F401
from tests.test_reviews import asha, posted  # noqa: F401

# Delivered at 9 in the morning in India, so eight hours later is 5 in the afternoon.
DELIVERED = datetime(2026, 12, 11, 9, 0, tzinfo=IST).astimezone(timezone.utc)


def after(hours):
    return DELIVERED + timedelta(hours=hours)


@pytest.fixture
def outbox(monkeypatch):
    sent = Sent()
    monkeypatch.setattr(reminders, "get_email_sender", lambda: sent)
    monkeypatch.setattr(settings, "REVIEW_ASK_AFTER_HOURS", 8)
    monkeypatch.setattr(settings, "REVIEW_ASK_FROM_HOUR", 9)
    monkeypatch.setattr(settings, "REVIEW_ASK_UNTIL_HOUR", 20)
    return sent


@pytest.fixture
def order(shop, asha):
    row = shop.db.scalar(select(Order))
    row.delivered_at = DELIVERED
    shop.db.commit()
    return row


def reminder(shop):
    shop.db.expire_all()
    return shop.db.scalar(select(ReviewReminder))


def test_it_asks_eight_hours_after_delivery(shop, order, outbox):
    assert reminders.send_due(shop.db, after(7.9)) == 0
    assert reminders.send_due(shop.db, after(8)) == 1

    [email] = outbox.emails
    assert email["to"] == "asha@example.com"
    assert email["subject"] == "How is your Peace Lily?"
    assert f"/orders/{order.public_id}" in email["text"] and f"/orders/{order.public_id}" in email["html"]
    assert "Hi Asha" in email["text"]
    assert "48 hours" in email["text"]
    assert reminder(shop).status == "sent" and reminder(shop).sent_at


def test_it_asks_once(shop, order, outbox):
    for hours in (8, 8.1, 9, 24):
        reminders.send_due(shop.db, after(hours))
    assert len(outbox.emails) == 1


def test_the_wait_is_the_shops_to_set(shop, order, outbox, monkeypatch):
    monkeypatch.setattr(settings, "REVIEW_ASK_AFTER_HOURS", 6)
    assert reminders.send_due(shop.db, after(6)) == 1


def test_zero_turns_it_off(shop, order, outbox, monkeypatch):
    monkeypatch.setattr(settings, "REVIEW_ASK_AFTER_HOURS", 0)
    assert reminders.send_due(shop.db, after(8)) == 0
    assert reminder(shop) is None


def test_nobody_is_emailed_at_night(shop, order, outbox):
    """Delivered at 3 in the afternoon: eight hours later is 11 at night."""
    order.delivered_at = after(6)
    shop.db.commit()
    for hours in (14, 17, 23):  # 11 pm, 2 am, 8 am
        assert reminders.send_due(shop.db, after(hours)) == 0
    assert reminders.send_due(shop.db, after(24)) == 1  # 9 am


def test_someone_who_has_reviewed_is_not_asked(shop, asha, order, outbox):
    posted(shop, asha[1])
    assert reminders.send_due(shop.db, after(8)) == 0
    assert outbox.emails == [] and reminder(shop).status == "skipped"


def test_only_the_plants_not_reviewed_yet(shop, customer, outbox):
    user, headers = customer()
    from tests.test_orders import add

    add(shop, headers, "zz-plant")
    public_id = placed(shop, user, headers)["public_id"]
    admin_move(shop, public_id, "delivered")
    posted(shop, headers)
    row = shop.db.scalar(select(Order))
    row.delivered_at = DELIVERED
    shop.db.commit()

    reminders.send_due(shop.db, after(8))

    assert outbox.emails[0]["subject"] == "How is your ZZ Plant?"


def test_no_email_address_is_not_an_error(shop, order, outbox):
    order.contact_email = None
    shop.db.commit()
    assert reminders.send_due(shop.db, after(8)) == 0
    assert reminder(shop).status == "skipped"


def test_a_refunded_order_is_left_alone(shop, order, outbox):
    order.payment_status = "refunded"
    shop.db.commit()
    assert reminders.send_due(shop.db, after(8)) == 0
    assert reminder(shop).status == "skipped"


def test_an_order_not_delivered_is_not_asked_about(shop, customer, outbox):
    user, headers = customer()
    public_id = placed(shop, user, headers)["public_id"]
    admin_move(shop, public_id, "shipped")
    assert reminders.send_due(shop.db, after(48)) == 0
    assert reminder(shop) is None


def test_delivered_by_mistake_is_asked_about_when_it_really_is(shop, order, outbox):
    outbox.fail = True
    reminders.send_due(shop.db, after(8))
    admin_move(shop, order.public_id, "shipped")
    outbox.fail = False
    assert reminders.send_due(shop.db, after(8.5)) == 0
    assert reminder(shop) is None

    admin_move(shop, order.public_id, "delivered")
    order.delivered_at = after(9)
    shop.db.commit()
    assert reminders.send_due(shop.db, after(25)) == 1


def test_old_orders_are_not_asked_about(shop, order, outbox):
    """The day this is switched on, nobody hears about plants they got last month."""
    assert reminders.send_due(shop.db, after(24 * 5)) == 0
    assert reminder(shop) is None


def test_a_failed_email_is_tried_again_and_then_given_up(shop, order, outbox):
    outbox.fail = True
    assert reminders.send_due(shop.db, after(8)) == 0
    row = reminder(shop)
    assert (row.status, row.attempts) == ("pending", 1) and "provider down" in row.last_error

    # Not straight away, and then it goes.
    outbox.fail = False
    assert reminders.send_due(shop.db, after(8) + timedelta(minutes=4)) == 0
    assert reminders.send_due(shop.db, after(8) + timedelta(minutes=6)) == 1


def test_it_gives_up_in_the_end(shop, order, outbox):
    outbox.fail = True
    for minutes in range(0, 180, 5):
        reminders.send_due(shop.db, after(8) + timedelta(minutes=minutes))
    assert (reminder(shop).status, reminder(shop).attempts) == ("failed", reminders.MAX_ATTEMPTS)


def test_live_without_an_email_sender_waits_for_one(shop, order, outbox, monkeypatch):
    """Rather than mark customers asked who never were."""
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "console")
    assert reminders.send_due(shop.db, after(8)) == 0
    assert reminder(shop) is None
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "resend")
    assert reminders.send_due(shop.db, after(9)) == 1
    # And a live email never links to localhost.
    assert "https://www.stomatalworld.app/orders/" in outbox.emails[0]["text"]


def test_two_rounds_at_once_send_one_email(shop, order, outbox, monkeypatch):
    claim = reminders._claim

    def claim_twice(db, reminder_id, now):
        return claim(db, reminder_id, now) and not claim(db, reminder_id, now)

    monkeypatch.setattr(reminders, "_claim", claim_twice)
    assert reminders.send_due(shop.db, after(8)) == 1
    assert len(outbox.emails) == 1


def test_a_failing_review_never_stops_the_round(shop, monkeypatch):
    """The same round looks after payments."""

    def boom(*args):
        raise RuntimeError("no")

    monkeypatch.setattr(reminders, "send_due", boom)
    monkeypatch.setattr(media, "sweep", boom)
    assert upkeep.run(shop.db) == (0, 0)
