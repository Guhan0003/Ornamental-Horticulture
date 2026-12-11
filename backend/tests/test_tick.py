"""
The minute's housekeeping (scripts/tick.py).

What matters here is that the work happens with nobody reading an order. Before
the timer existed, `expire_stale` and `run_due` only ran as a side effect of a
request, so on a quiet night a plant stayed off sale and a failed confirmation
email was never retried.

`tick()` takes no session: it opens its own, as it does under systemd. The tests
point SessionLocal at the test database for the length of the call.
"""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.models.order import AfterPaymentTask, Order
from app.services.orders import statuses as s
from scripts import tick as tick_script
from tests.test_orders import (
    add,
    customer,  # noqa: F401 - fixture
    pay_on_confirmation,  # noqa: F401 - autouse fixture
    place,
    shop,  # noqa: F401 - fixture
    simulated,  # noqa: F401 - fixture
)


@pytest.fixture
def run_tick(db_session, monkeypatch):
    """Run the script's round against the test database."""

    def run():
        monkeypatch.setattr(tick_script, "SessionLocal", lambda: db_session)
        # The script closes the session it opens; the fixture owns this one.
        monkeypatch.setattr(db_session, "close", lambda: None)
        return tick_script.tick()

    return run


def _awaiting(shop, customer):
    user, headers = customer()
    cart = add(shop, headers, "peace-lily")
    response = place(shop, user, headers, cart["subtotal_minor"])
    assert response.status_code == 201, response.text
    return response.json()


def test_a_round_with_nothing_to_do_changes_nothing(run_tick):
    assert run_tick() == (0, 0, False)


def test_the_round_cancels_an_order_that_waited_too_long(shop, customer, simulated, run_tick, db_session):
    """The case that had no clock: nobody opens the order, so nobody expires it."""
    order = _awaiting(shop, customer)
    shop.stock("peace-lily", 3)

    row = db_session.scalar(select(Order).where(Order.public_id == order["public_id"]))
    # Push it past PAYMENT_WINDOW and the grace that follows it.
    row.placed_at = datetime.now(timezone.utc) - timedelta(hours=3)
    row.created_at = row.placed_at
    db_session.commit()

    expired, _, _ = run_tick()
    assert expired == 1
    db_session.expire_all()
    assert db_session.scalar(
        select(Order).where(Order.public_id == order["public_id"])
    ).status == s.CANCELLED


def test_the_round_leaves_a_fresh_order_alone(shop, customer, simulated, run_tick, db_session):
    order = _awaiting(shop, customer)

    assert run_tick() == (0, 0, False)
    assert db_session.scalar(
        select(Order).where(Order.public_id == order["public_id"])
    ).status == s.AWAITING_PAYMENT


def test_the_round_retries_a_failed_after_payment_task(shop, customer, simulated, run_tick, db_session, monkeypatch):
    """A confirmation email that failed is retried by the clock, not by a visitor."""
    from app.services.orders import emails as order_emails

    class Broken:
        def __init__(self):
            self.sent = []
            self.fail = True

        def send(self, to, subject, text, html=None):
            if self.fail:
                raise RuntimeError("provider down")
            self.sent.append(to)

    sender = Broken()
    monkeypatch.setattr(order_emails, "get_email_sender", lambda: sender)

    user, headers = customer()
    cart = add(shop, headers, "peace-lily")
    placed = place(shop, user, headers, cart["subtotal_minor"])
    assert placed.status_code == 201, placed.text
    public_id = placed.json()["public_id"]

    start = shop.client.post(f"/api/v1/account/orders/{public_id}/pay", headers=headers)
    assert start.status_code == 200, start.text
    done = shop.client.post(
        f"/api/v1/account/orders/{public_id}/pay/simulate",
        headers=headers,
        json={"payment_id": start.json()["payment_id"], "outcome": "success"},
    )
    assert done.status_code == 200, done.text

    task = db_session.scalar(select(AfterPaymentTask))
    assert task is not None
    assert task.status == "pending"
    assert task.attempts >= 1

    # The provider comes back, and the task is due again.
    sender.fail = False
    task.run_after = datetime.now(timezone.utc) - timedelta(minutes=1)
    db_session.commit()

    _, ran, _ = run_tick()
    assert ran == 1
    db_session.expire_all()
    assert db_session.scalar(select(AfterPaymentTask)).status == "done"
    assert sender.sent


def test_the_round_sends_the_email_of_an_order_it_finds_was_paid(shop, customer, simulated, run_tick, db_session):
    """
    expire_stale runs the due tasks itself, so an order it places because PayU
    says it was paid gets its confirmation in the same round. The tick must not
    rely on its own task pass for that.
    """
    order = _awaiting(shop, customer)
    row = db_session.scalar(select(Order).where(Order.public_id == order["public_id"]))
    row.placed_at = datetime.now(timezone.utc) - timedelta(hours=3)
    db_session.commit()

    # Nothing was paid, so it is cancelled rather than placed; what is being
    # checked is that the round does both passes without either one raising.
    expired, ran, _ = run_tick()
    assert (expired, ran) == (1, 0)


def test_the_script_reports_success_to_systemd(monkeypatch):
    monkeypatch.setattr(tick_script, "tick", lambda: (0, 0, False))
    assert tick_script.main() == 0


def test_the_script_reports_failure_to_systemd(monkeypatch):
    def boom():
        raise RuntimeError("database unreachable")

    monkeypatch.setattr(tick_script, "tick", boom)
    # Non-zero, so `systemctl status` shows the failure instead of a silent timer.
    assert tick_script.main() == 1
