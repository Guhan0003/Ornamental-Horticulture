"""
Telling the shop when money needs a person.

The rules that matter: it fires when something is genuinely outstanding, it does
not fire when nothing is, it does not fire twice inside the cooldown, and a
refund that has been recorded stops it firing at all. And it never raises —
failing to warn must not also break the housekeeping that calls it.
"""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.models.order import AfterPaymentTask, Order
from app.models.site_setting import SiteSetting
from app.services.orders import alerts
from tests.test_orders import (
    ADMIN,
    add,
    customer,  # noqa: F401 - fixture
    pay_on_confirmation,  # noqa: F401 - autouse fixture
    place,
    shop,  # noqa: F401 - fixture
    simulated,  # noqa: F401 - fixture
)
from tests.test_refunds import paid_order, refund


class Sent:
    def __init__(self):
        self.mail = []
        self.fail = False

    def send(self, to, subject, text, html=None):
        if self.fail:
            raise RuntimeError("provider down")
        self.mail.append({"to": to, "subject": subject, "text": text})


@pytest.fixture
def mailbox(monkeypatch):
    sent = Sent()
    monkeypatch.setattr(alerts, "get_email_sender", lambda: sent)
    monkeypatch.setattr(settings, "ALERT_EMAIL", "shop@example.com")
    return sent


def a_failed_task(db_session, order_id, action="email_order_received"):
    """
    The order's after-payment task, pushed to "gave up".

    Paying for an order schedules one already, and `(payment_id, action)` is
    unique, so this moves that row rather than adding a second. Getting there for
    real means failing the send eight times over.
    """
    task = db_session.scalar(
        select(AfterPaymentTask).where(
            AfterPaymentTask.order_id == order_id, AfterPaymentTask.action == action
        )
    )
    assert task is not None, "paying for the order should have scheduled a task"
    task.status = "failed"
    task.attempts = 8
    task.last_error = "RuntimeError: provider down"
    task.done_at = None
    db_session.commit()
    return task


# ---------------------------------------------------------------- when it fires


def test_nothing_outstanding_sends_nothing(db_session, mailbox):
    assert alerts.sweep(db_session) is False
    assert mailbox.mail == []


def test_a_task_that_gave_up_is_reported(shop, customer, simulated, db_session, mailbox):
    order, _ = paid_order(shop, customer, simulated)
    row = db_session.scalar(select(Order).where(Order.public_id == order["public_id"]))
    a_failed_task(db_session, row.id)

    assert alerts.sweep(db_session) is True
    [mail] = mailbox.mail
    assert mail["to"] == "shop@example.com"
    assert "stuck task" in mail["subject"]
    assert row.number in mail["text"]
    assert "provider down" in mail["text"]


def test_a_refund_owed_is_reported(shop, customer, simulated, db_session, mailbox):
    order, _ = paid_order(shop, customer, simulated)
    shop.client.post(
        f"{ADMIN}/{order['public_id']}/status",
        headers=shop.admin,
        json={"to": "cancelled", "reason": "Out of stock after all"},
    )

    assert alerts.sweep(db_session) is True
    [mail] = mailbox.mail
    assert "refund" in mail["subject"]
    assert order["number"] in mail["text"]


def test_both_go_in_one_email(shop, customer, simulated, db_session, mailbox):
    order, _ = paid_order(shop, customer, simulated)
    row = db_session.scalar(select(Order).where(Order.public_id == order["public_id"]))
    a_failed_task(db_session, row.id)
    shop.client.post(
        f"{ADMIN}/{order['public_id']}/status",
        headers=shop.admin,
        json={"to": "cancelled", "reason": "Out of stock after all"},
    )

    assert alerts.sweep(db_session) is True
    assert len(mailbox.mail) == 1
    assert "and" in mailbox.mail[0]["subject"]


# ---------------------------------------------------------------- when it doesn't


def test_a_recorded_refund_stops_the_alert(shop, customer, simulated, db_session, mailbox):
    """The feature working end to end: refund it, and the shop stops being nagged."""
    order, _ = paid_order(shop, customer, simulated)
    shop.client.post(
        f"{ADMIN}/{order['public_id']}/status",
        headers=shop.admin,
        json={"to": "cancelled", "reason": "Out of stock after all"},
    )
    assert alerts.sweep(db_session, force=True) is True

    refunded = refund(shop, order["public_id"])
    assert refunded.status_code == 200, refunded.text
    assert alerts.sweep(db_session, force=True) is False


def test_it_does_not_send_twice_inside_the_cooldown(shop, customer, simulated, db_session, mailbox):
    order, _ = paid_order(shop, customer, simulated)
    row = db_session.scalar(select(Order).where(Order.public_id == order["public_id"]))
    a_failed_task(db_session, row.id)

    assert alerts.sweep(db_session) is True
    assert alerts.sweep(db_session) is False
    assert alerts.sweep(db_session) is False
    assert len(mailbox.mail) == 1


def test_it_sends_again_once_the_cooldown_has_passed(shop, customer, simulated, db_session, mailbox):
    order, _ = paid_order(shop, customer, simulated)
    row = db_session.scalar(select(Order).where(Order.public_id == order["public_id"]))
    a_failed_task(db_session, row.id)
    assert alerts.sweep(db_session) is True

    later = datetime.now(timezone.utc) + alerts.ALERT_EVERY + timedelta(minutes=1)
    assert alerts.sweep(db_session, now=later) is True
    assert len(mailbox.mail) == 2


def test_the_watermark_stays_out_of_the_public_settings(shop, customer, simulated, db_session, mailbox):
    """It is a row in site_settings, and site_settings is a public endpoint."""
    order, _ = paid_order(shop, customer, simulated)
    row = db_session.scalar(select(Order).where(Order.public_id == order["public_id"]))
    a_failed_task(db_session, row.id)
    alerts.sweep(db_session)
    assert db_session.get(SiteSetting, alerts.WATERMARK_KEY) is not None

    public = shop.client.get("/api/v1/settings")
    assert public.status_code == 200
    assert alerts.WATERMARK_KEY not in public.json()
    assert "alerts" not in public.text


# ---------------------------------------------------------------- it never raises


def test_a_sender_that_fails_does_not_raise(shop, customer, simulated, db_session, mailbox):
    order, _ = paid_order(shop, customer, simulated)
    row = db_session.scalar(select(Order).where(Order.public_id == order["public_id"]))
    a_failed_task(db_session, row.id)
    mailbox.fail = True

    assert alerts.sweep(db_session) is False
    # Nothing was stamped, so the next sweep tries again rather than going quiet.
    assert db_session.get(SiteSetting, alerts.WATERMARK_KEY) is None


def test_with_nowhere_to_send_it_says_so_and_carries_on(shop, customer, simulated, db_session, mailbox, monkeypatch):
    order, _ = paid_order(shop, customer, simulated)
    row = db_session.scalar(select(Order).where(Order.public_id == order["public_id"]))
    a_failed_task(db_session, row.id)
    monkeypatch.setattr(settings, "ALERT_EMAIL", "")
    monkeypatch.setattr(settings, "ADMIN_EMAIL", "")

    assert alerts.sweep(db_session) is False
    assert mailbox.mail == []


def test_alerts_fall_back_to_the_dashboard_login(monkeypatch):
    monkeypatch.setattr(settings, "ALERT_EMAIL", "")
    monkeypatch.setattr(settings, "ADMIN_EMAIL", "owner@example.com")
    assert alerts.alert_to() == "owner@example.com"
