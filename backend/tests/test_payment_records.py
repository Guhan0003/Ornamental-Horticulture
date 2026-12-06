"""
The payment record, the database's own money rules, and the after-payment trigger.

- A payment that arrives writes one record with everything about it, however
  many times and however it is reported (return, webhook, asking PayU, by hand).
- The database refuses a total that doesn't add up, a line that isn't price ×
  quantity, an amount of zero, and any change to a record's money or its delete.
- What a payment sets off (the "Order received" email today) is saved with the
  payment, runs once, and is retried until it works.

Nothing here reaches PayU: the `payu` fixture's fake answers instead.
"""

from datetime import datetime, timedelta, timezone

import pytest
import sqlalchemy as sa
from alembic import command
from sqlalchemy import func, select, update
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.models import order as order_models
from app.models.order import AfterPaymentTask, Order, OrderItem, Payment, PaymentEvent, PaymentRecord
from app.services.orders import after_payment, money
from app.services.orders import payments as order_payments
from app.services.orders import records as order_records
from tests.test_order_migration import at_revision_0010  # noqa: F401  (fixture)
from tests.test_orders import ADMIN as ADMIN_ORDERS
from tests.test_orders import ORDERS, customer, outbox, pay_on_confirmation, placed, shop  # noqa: F401
from tests.test_payments import (  # noqa: F401  (fixtures and helpers)
    WEBHOOK,
    come_back,
    payu,
    read,
    reply_to,
    start,
)

ADMIN_PAYMENTS = "/api/v1/admin/payments"
FORM = {"content-type": "application/x-www-form-urlencoded"}

# What PayU sends back beside the signed fields: the bank's reference, the
# method's details, its own time, and contact details and a masked card that
# must not be kept.
PAYU_EXTRAS = {
    "mihpayid": "31543818901",
    "mode": "CC",
    "bank_ref_num": "6512345678901234",
    "bankcode": "CC",
    "PG_TYPE": "CC-PG",
    "card_type": "MAST",
    "issuing_bank": "HDFC",
    "addedon": "2026-12-03 00:16:14",
    "net_amount_debit": "399",
    "cardnum": "512345XXXXXX2346",
    "card_token": "tok-0001",
    "name_on_card": "Test Customer",
    "phone": "9876543210",
}


def records(db_session):
    db_session.expire_all()
    return list(db_session.scalars(select(PaymentRecord).order_by(PaymentRecord.id)))


def tasks(db_session):
    db_session.expire_all()
    return list(db_session.scalars(select(AfterPaymentTask).order_by(AfterPaymentTask.id)))


def paid_by_payu(shop, payu, headers, order, **extra):
    started = start(shop, headers, order)
    back = come_back(shop, payu.knows(reply_to(started, **{**PAYU_EXTRAS, **extra})))
    assert back.status_code == 303
    return started


# --- the record -----------------------------------------------------------------


def test_a_payu_payment_writes_one_record_with_everything(shop, customer, payu, db_session, outbox):
    asha, headers = customer()
    order = placed(shop, asha, headers, quantity=2)
    started = paid_by_payu(shop, payu, headers, order)

    [record] = records(db_session)
    [payment] = db_session.scalars(select(Payment)).all()
    row = db_session.get(Order, payment.order_id)
    assert (record.payment_id, record.order_id, record.order_number) == (payment.id, row.id, order["number"])
    assert record.customer_user_id == asha.id

    # The money, exactly: two plants at ₹399 is ₹798, and that is what was paid.
    assert (record.amount_minor, record.currency) == (79800, "INR")
    assert (record.subtotal_minor, record.delivery_fee_minor, record.order_total_minor) == (79800, 0, 79800)
    assert record.item_count == 2
    assert record.items == [
        {
            "plant_name": "Peace Lily",
            "variant_label": record.items[0]["variant_label"],
            "sku": record.items[0]["sku"],
            "unit_price_minor": 39900,
            "quantity": 2,
            "line_total_minor": 79800,
        }
    ]
    assert record.provider_debited_minor == 39900  # what PayU said it debited, kept as said

    # How it was paid.
    assert (record.provider, record.provider_txn_id, record.provider_payment_id) == (
        "payu",
        started["fields"]["txnid"],
        "31543818901",
    )
    assert (record.bank_ref, record.method, record.bank_code, record.gateway) == (
        "6512345678901234",
        "CC",
        "CC",
        "CC-PG",
    )
    assert (record.card_network, record.issuing_bank, record.provider_time) == (
        "MAST",
        "HDFC",
        "2026-12-03 00:16:14",
    )

    # Who paid and where it goes, as the order says.
    assert (record.customer_name, record.customer_phone, record.customer_email) == (
        row.contact_name,
        row.contact_phone,
        "asha@example.com",
    )
    assert (record.recipient_name, record.line1, record.city, record.state, record.pincode) == (
        row.recipient_name,
        row.line1,
        row.city,
        row.state,
        row.pincode,
    )

    # When, and how we came to know.
    assert record.paid_at is not None
    assert (record.confirmed_via, record.order_status_before, record.refund_due) == (
        "return",
        "awaiting_payment",
        False,
    )

    # PayU's own message is kept, without the card or the contact details.
    payload = record.provider_payload
    assert payload["bank_ref_num"] == "6512345678901234"
    assert payload["txnid"] == started["fields"]["txnid"]
    for gone in ("cardnum", "card_token", "name_on_card", "phone", "email"):
        assert gone not in payload


def test_a_payment_reported_many_ways_is_recorded_once(shop, customer, payu, db_session, outbox):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    started = start(shop, headers, order)
    reply = reply_to(started, **PAYU_EXTRAS)

    come_back(shop, reply)
    come_back(shop, reply)
    body = "&".join(f"{key}={value}" for key, value in reply.items()).encode()
    assert shop.client.post(WEBHOOK, content=body, headers=FORM).status_code == 200
    payu.says(started["fields"]["txnid"], amount=started["fields"]["amount"])
    order_payments._checked.clear()
    read(shop, headers, order)

    assert len(records(db_session)) == 1
    assert [(task.action, task.status) for task in tasks(db_session)] == [("email_order_received", "done")]
    assert len(outbox.emails) == 1


def test_every_message_believed_is_kept(shop, customer, payu, db_session, outbox):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    started = start(shop, headers, order)
    come_back(shop, reply_to(started, status="failure", error="E308"))
    second = start(shop, headers, order)
    come_back(shop, reply_to(second, **PAYU_EXTRAS))

    db_session.expire_all()
    kept = [event.type for event in db_session.scalars(select(PaymentEvent).order_by(PaymentEvent.id))]
    assert kept == ["payu.return.failed", "payu.return.captured"]
    for event in db_session.scalars(select(PaymentEvent)):
        assert "cardnum" not in event.payload and "phone" not in event.payload


@pytest.mark.parametrize("via", ["webhook", "check"])
def test_the_record_says_how_the_payment_was_confirmed(shop, customer, payu, db_session, outbox, via):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    started = start(shop, headers, order)
    if via == "webhook":
        body = "&".join(f"{k}={v}" for k, v in payu.knows(reply_to(started, **PAYU_EXTRAS)).items()).encode()
        assert shop.client.post(WEBHOOK, content=body, headers=FORM).status_code == 200
    else:
        payu.says(started["fields"]["txnid"], amount=started["fields"]["amount"], mihpayid="31543818901")
        payu.ledger[started["fields"]["txnid"]]["bank_ref_num"] = "UTR-778"
        order_payments._checked.clear()
        read(shop, headers, order)

    [record] = records(db_session)
    assert record.confirmed_via == via
    assert record.provider_payment_id == "31543818901"
    assert record.bank_ref == ("6512345678901234" if via == "webhook" else "UTR-778")
    assert len(outbox.emails) == 1


def test_money_after_cancelling_is_recorded_as_a_refund_due(shop, customer, payu, db_session, outbox):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    started = start(shop, headers, order)
    db_session.execute(
        update(Order).values(placed_at=datetime.now(timezone.utc) - timedelta(minutes=61))
    )
    db_session.commit()
    assert read(shop, headers, order)["status"] == "cancelled"

    come_back(shop, reply_to(started, **PAYU_EXTRAS))

    [record] = records(db_session)
    assert (record.order_status_before, record.refund_due, record.amount_minor) == ("cancelled", True, 39900)
    assert tasks(db_session) == []  # nothing set for a refund yet; no "Order received"
    assert outbox.emails == []


def test_money_the_shop_collects_by_hand_is_recorded_too(shop, customer, db_session):
    asha, headers = customer()
    order = placed(shop, asha, headers)  # mode "none": placed now, payment due

    response = shop.client.post(
        f"{ADMIN_ORDERS}/{order['public_id']}/payment",
        headers=shop.admin,
        json={"status": "paid", "note": "UPI received"},
    )
    assert response.status_code == 200, response.text

    [record] = records(db_session)
    assert (record.provider, record.confirmed_via, record.amount_minor) == ("manual", "shop", 39900)
    assert (record.order_status_before, record.refund_due) == ("placed", False)
    assert record.provider_payload == {"note": "UPI received"}
    assert tasks(db_session) == []  # paid_by_hand sets nothing off yet


# --- the database's own rules --------------------------------------------------------


def test_the_database_refuses_to_change_or_delete_a_record(shop, customer, payu, db_session, outbox):
    asha, headers = customer()
    paid_by_payu(shop, payu, headers, placed(shop, asha, headers))
    [record] = records(db_session)

    for change in (
        {"amount_minor": 100},
        {"bank_ref": "forged"},
        {"provider_payment_id": "other"},
        {"paid_at": datetime.now(timezone.utc)},
        {"refund_due": True},
        {"customer_name": "Someone else"},
    ):
        with pytest.raises(DBAPIError, match="never changed"):
            db_session.execute(update(PaymentRecord).values(**change))
        db_session.rollback()

    with pytest.raises(DBAPIError, match="never changed"):
        db_session.execute(sa.delete(PaymentRecord))
    db_session.rollback()

    # Nor can the order or the payment be deleted out from under it.
    with pytest.raises(DBAPIError):
        db_session.execute(sa.delete(Payment))
    db_session.rollback()
    with pytest.raises(DBAPIError):
        db_session.execute(sa.delete(Order))
    db_session.rollback()
    assert records(db_session)[0].amount_minor == record.amount_minor


@pytest.mark.parametrize(
    "change",
    [
        {"total_minor": 39901},  # not subtotal + delivery
        {"subtotal_minor": 0, "total_minor": 0},
        {"delivery_fee_minor": -1, "total_minor": 39899},
        {"item_count": 0},
        {"status": "paid"},
        {"payment_status": "free"},
    ],
)
def test_the_database_refuses_an_order_whose_money_is_wrong(shop, customer, db_session, change):
    asha, headers = customer()
    placed(shop, asha, headers)
    with pytest.raises(IntegrityError):
        db_session.execute(update(Order).values(**change))
    db_session.rollback()


@pytest.mark.parametrize(
    "change",
    [
        {"line_total_minor": 39901},
        {"quantity": 2},  # the line total would no longer be price × quantity
        {"unit_price_minor": 0, "line_total_minor": 0},
        {"quantity": 0, "line_total_minor": 0},
    ],
)
def test_the_database_refuses_a_line_that_isnt_price_times_quantity(shop, customer, db_session, change):
    asha, headers = customer()
    placed(shop, asha, headers)
    with pytest.raises(IntegrityError):
        db_session.execute(update(OrderItem).values(**change))
    db_session.rollback()


def test_the_database_refuses_a_payment_for_nothing(shop, customer, payu, db_session):
    asha, headers = customer()
    start(shop, headers, placed(shop, asha, headers))
    for change in ({"amount_minor": 0}, {"amount_minor": -399}, {"status": "maybe"}):
        with pytest.raises(IntegrityError):
            db_session.execute(update(Payment).values(**change))
        db_session.rollback()


def test_an_order_whose_lines_dont_add_up_is_never_sent_to_payu(shop, customer, payu, db_session):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    # Total and subtotal still agree with each other, so the database allows
    # it, but the lines say ₹399 and the order says ₹400.
    db_session.execute(update(Order).values(subtotal_minor=40000, total_minor=40000))
    db_session.commit()
    [row] = db_session.scalars(select(Order)).all()
    assert money.totals_problem(db_session, row) == "the lines do not add up to the subtotal"

    response = shop.client.post(f"{ORDERS}/{order['public_id']}/pay", headers=headers)
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "order_total_mismatch"
    assert db_session.scalar(select(func.count()).select_from(Payment)) == 0


def test_the_currency_must_match_the_attempt(shop, customer, payu, db_session):
    from app.services.providers.payments import PaymentRejected, VerifiedPayment

    asha, headers = customer()
    started = start(shop, headers, placed(shop, asha, headers))
    verified = VerifiedPayment(
        outcome="captured",
        receipt=started["fields"]["txnid"],
        provider_order_id=started["fields"]["txnid"],
        amount_minor=39900,
        currency="USD",
    )
    with pytest.raises(PaymentRejected):
        order_payments.apply(db_session, verified, "webhook")
    db_session.rollback()
    assert records(db_session) == []


# --- the after-payment trigger ----------------------------------------------------------


def test_a_failed_email_is_tried_again_until_it_goes(shop, customer, payu, db_session, outbox):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    outbox.fail = True
    paid_by_payu(shop, payu, headers, order)

    # The payment is saved and the order paid, whatever the email did.
    assert read(shop, headers, order)["payment_status"] == "paid"
    [task] = tasks(db_session)
    assert (task.trigger, task.action, task.status, task.attempts) == (
        "order_paid",
        "email_order_received",
        "pending",
        1,
    )
    assert "provider down" in task.last_error
    assert outbox.emails == []

    # It waits before the next try, then goes once the provider is back.
    outbox.fail = False
    assert after_payment.run_due(db_session) == 0  # not due yet
    db_session.execute(update(AfterPaymentTask).values(run_after=datetime.now(timezone.utc) - timedelta(seconds=1)))
    db_session.commit()
    shop.client.get(ORDERS, headers=headers)  # any read of orders runs what is due
    [task] = tasks(db_session)
    assert (task.status, task.attempts, task.last_error) == ("done", 2, "")
    assert [email["subject"] for email in outbox.emails] == [f"Order received: {order['number']}"]


def test_a_task_that_keeps_failing_stops_and_the_shop_can_retry_it(shop, customer, payu, db_session, outbox):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    outbox.fail = True
    paid_by_payu(shop, payu, headers, order)

    for _ in range(after_payment.MAX_ATTEMPTS):
        db_session.execute(
            update(AfterPaymentTask).values(run_after=datetime.now(timezone.utc) - timedelta(seconds=1))
        )
        db_session.commit()
        after_payment.run_due(db_session)
    [task] = tasks(db_session)
    assert (task.status, task.attempts) == ("failed", after_payment.MAX_ATTEMPTS)

    listed = shop.client.get(f"{ADMIN_PAYMENTS}/tasks?status=failed", headers=shop.admin)
    assert [(row["order_number"], row["action"]) for row in listed.json()] == [
        (order["number"], "email_order_received")
    ]

    outbox.fail = False
    retry = shop.client.post(f"{ADMIN_PAYMENTS}/tasks/{task.id}/retry", headers=shop.admin)
    assert retry.status_code == 204
    assert tasks(db_session)[0].status == "done"
    assert len(outbox.emails) == 1
    # Only a failed task can be started over.
    assert shop.client.post(f"{ADMIN_PAYMENTS}/tasks/{task.id}/retry", headers=shop.admin).status_code == 404


def test_two_runners_never_both_run_a_task(shop, customer, payu, db_session, outbox):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    outbox.fail = True
    paid_by_payu(shop, payu, headers, order)
    [task] = tasks(db_session)
    now = datetime.now(timezone.utc) + timedelta(hours=7)

    assert after_payment._claim(db_session, task.id, now) is True
    assert after_payment._claim(db_session, task.id, now) is False


def test_a_task_for_an_action_that_no_longer_exists_fails_plainly(shop, customer, payu, db_session, outbox, monkeypatch):
    monkeypatch.setitem(after_payment.TRIGGERS, after_payment.ORDER_PAID, ("email_order_received", "gone_action"))
    asha, headers = customer()
    paid_by_payu(shop, payu, headers, placed(shop, asha, headers))
    by_action = {task.action: task for task in tasks(db_session)}
    assert by_action["email_order_received"].status == "done"
    assert by_action["gone_action"].status == "failed"
    assert "No action named" in by_action["gone_action"].last_error


def test_every_trigger_names_only_actions_that_exist():
    assert set(after_payment.TRIGGERS) == {
        after_payment.ORDER_PAID,
        after_payment.PAID_AFTER_CANCEL,
        after_payment.PAID_TWICE,
        after_payment.PAID_BY_HAND,
    }
    for actions in after_payment.TRIGGERS.values():
        assert set(actions) <= set(after_payment.ACTIONS)


# --- the dashboard and account deletion ------------------------------------------------


def test_the_dashboard_shows_records_and_each_attempts_record(shop, customer, payu, db_session, outbox):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    paid_by_payu(shop, payu, headers, order)

    assert shop.client.get(f"{ADMIN_PAYMENTS}/records").status_code == 401
    [record] = shop.client.get(f"{ADMIN_PAYMENTS}/records", headers=shop.admin).json()
    assert (record["order_number"], record["order_id"], record["amount_minor"], record["bank_ref"]) == (
        order["number"],
        order["public_id"],
        39900,
        "6512345678901234",
    )
    assert record["customer_email"] == "asha@example.com"

    [attempt] = shop.client.get(ADMIN_PAYMENTS, headers=shop.admin).json()
    assert (attempt["bank_ref"], attempt["confirmed_via"], attempt["refund_due"]) == (
        "6512345678901234",
        "return",
        False,
    )
    assert attempt["paid_at"]


def test_deleting_the_account_blanks_the_records_contact_and_keeps_the_money(
    shop, customer, payu, db_session, outbox
):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    started = start(shop, headers, order)
    # Paid after it was cancelled, so the account can be deleted with a record on it.
    db_session.execute(
        update(Order).values(placed_at=datetime.now(timezone.utc) - timedelta(minutes=61))
    )
    db_session.commit()
    read(shop, headers, order)
    come_back(shop, payu.knows(reply_to(started, **PAYU_EXTRAS)))
    [before] = records(db_session)
    kept = (before.amount_minor, before.bank_ref, before.customer_name, before.city, before.state, before.pincode)
    assert before.line1 and before.customer_phone

    from app.models.customer import User

    user = db_session.get(User, asha.id)
    order_records.forget_customer(db_session, user, datetime.now(timezone.utc))
    db_session.commit()

    [record] = records(db_session)
    assert (record.customer_phone, record.customer_email, record.line1, record.recipient_phone) == ("", None, "", "")
    assert (record.landmark, record.customer_note) == ("", "")
    assert (
        record.amount_minor, record.bank_ref, record.customer_name, record.city, record.state, record.pincode
    ) == kept
    assert kept[0] == 39900 and kept[1] == "6512345678901234"


# --- the migration ----------------------------------------------------------------------


def test_the_migration_and_the_model_freeze_the_same_columns():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "migrations" / "versions" / "0011_orders.py"
    spec = importlib.util.spec_from_file_location("migration_0011", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    assert migration.FROZEN_RECORD_COLUMNS == order_models.FROZEN_RECORD_COLUMNS
    assert migration._guards("sqlite") == order_models.record_guard_sql("sqlite")
    assert migration._guards("postgresql") == order_models.record_guard_sql("postgresql")
    columns = {column.name for column in PaymentRecord.__table__.columns}
    assert set(order_models.FROZEN_RECORD_COLUMNS) <= columns
    # Only the contact and the door are left changeable, for account deletion.
    assert columns - set(order_models.FROZEN_RECORD_COLUMNS) == {
        "id",
        "customer_phone",
        "customer_email",
        "recipient_phone",
        "line1",
        "line2",
        "landmark",
        "district",
        "customer_note",
    }


def test_the_migrated_database_guards_records_too(at_revision_0010):
    config, engine = at_revision_0010
    command.upgrade(config, "0011")
    with engine.begin() as connection:
        names = {
            row[0]
            for row in connection.execute(sa.text("SELECT name FROM sqlite_master WHERE type = 'trigger'"))
        }
    assert {"trg_payment_records_no_update", "trg_payment_records_no_delete"} <= names
    with engine.begin() as connection, pytest.raises(DBAPIError):
        connection.execute(
            sa.text(
                "INSERT INTO orders (public_id, number, status, payment_status, payment_provider, channel,"
                " currency, item_count, subtotal_minor, delivery_fee_minor, total_minor, contact_name,"
                " contact_phone, recipient_name, recipient_phone, line1, line2, landmark, city, district,"
                " state, pincode, country, customer_note, idempotency_key, placed_at, cancel_reason,"
                " created_at, updated_at) VALUES ('p', 'SW-1', 'placed', 'due', 'none', 'web', 'INR', 1,"
                " 39900, 0, 39901, 'A', '1', 'A', '1', 'x', '', '', 'c', '', 's', '600017', 'IN', '', 'k',"
                " '2026-12-01', '', '2026-12-01', '2026-12-01')"
            )
        )
