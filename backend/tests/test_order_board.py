"""
The Orders screen's side of the API: seeing an order, the unseen count, the
three stages and their one button, refunds due, a day's list in India time, the
board leaving out unpaid orders, the earlier days, what a row and the detail
carry and what they never do, and migration 0012.

Nothing here reaches PayU: the payment mode is `none` (test_orders'
pay_on_confirmation), and money is recorded through the shop's own paths.
"""

import logging
import secrets
from datetime import date, datetime, timedelta, timezone

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from sqlalchemy import select

from app.core.config import settings
from app.models.order import Order, OrderItem, Payment
from app.services.orders import after_payment, numbering
from app.services.orders import payments as order_payments
from app.services.orders import queries
from app.services.providers.payments import VerifiedPayment
from tests.test_customer_migration import schema_differences
from tests.test_order_migration import insert_order
from tests.test_orders import ADMIN, admin_move, customer, pay_on_confirmation, placed, shop  # noqa: F401
from tests.test_password_migration import columns
from tests.test_price_migration import BACKEND

NOW = datetime.now(timezone.utc)
# Nothing the API sends the shop may carry these: row ids, the account, the
# checkout's key, the provider's stored message.
NEVER_SENT = {
    "id",
    "order_id",
    "payment_id",
    "user_id",
    "customer_user_id",
    "plant_id",
    "variant_id",
    "idempotency_key",
    "provider_payload",
}


def make_order(
    db,
    *,
    at=None,
    status="placed",
    payment_status="paid",
    name="Priya Sharma",
    lines=(("peace-lily", "Peace Lily", "6-inch pot", 39900, 2),),
):
    """An order written straight to the database, placed at `at`, numbered for its India day."""
    at = at or datetime.now(timezone.utc)
    subtotal = sum(price * quantity for *_, price, quantity in lines)
    order = Order(
        number=numbering.allocate(db, at),
        status=status,
        payment_status=payment_status,
        payment_provider="payu",
        item_count=sum(quantity for *_, quantity in lines),
        subtotal_minor=subtotal,
        delivery_fee_minor=0,
        total_minor=subtotal,
        contact_name=name,
        contact_phone="+919876543210",
        recipient_name=name,
        recipient_phone="+919876543210",
        line1="4B Lotus Apartments",
        city="Chennai",
        state="Tamil Nadu",
        pincode="600017",
        idempotency_key=secrets.token_hex(8),
        placed_at=at,
        paid_at=at if payment_status == "paid" else None,
        created_at=at,
        updated_at=at,
    )
    db.add(order)
    db.flush()
    for slug, plant, size, price, quantity in lines:
        db.add(
            OrderItem(
                order_id=order.id,
                plant_slug=slug,
                plant_name=plant,
                variant_label=size,
                image_url=f"/media/{slug}.webp",
                unit_price_minor=price,
                quantity=quantity,
                line_total_minor=price * quantity,
            )
        )
    db.commit()
    return order


def listed(shop, **params):
    response = shop.client.get(ADMIN, headers=shop.admin, params=params)
    assert response.status_code == 200, response.text
    return response.json()["items"]


def numbers(shop, **params):
    return [row["number"] for row in listed(shop, **params)]


def summary(shop):
    response = shop.client.get(f"{ADMIN}/summary", headers=shop.admin)
    assert response.status_code == 200, response.text
    return response.json()


def keys(value) -> set[str]:
    """Every key anywhere in a JSON answer."""
    if isinstance(value, dict):
        return set(value) | {key for inner in value.values() for key in keys(inner)}
    if isinstance(value, list):
        return {key for inner in value for key in keys(inner)}
    return set()


def pay_again(db, public_id, bank_ref="UTR-2", payload_marker="kept-only-in-the-record"):
    """A second payment for an order already paid: its record says a refund is due."""
    order = db.scalar(select(Order).where(Order.public_id == public_id))
    payment = Payment(
        order_id=order.id,
        provider="simulated",
        amount_minor=order.total_minor,
        currency="INR",
        status="succeeded",
        provider_order_id="sw" + secrets.token_hex(10),
        provider_payment_id="sim_pay_second",
    )
    db.add(payment)
    db.flush()
    verified = VerifiedPayment(
        outcome="captured",
        receipt=payment.provider_order_id,
        details={"bank_ref_num": bank_ref, "marker": payload_marker},
    )
    order_payments._write_record(
        db, order, payment, verified, via="webhook", before=order.status,
        trigger=after_payment.PAID_TWICE, now=datetime.now(timezone.utc),
    )
    db.commit()


# ---------------------------------------------------------------- seeing an order


def test_opening_an_order_marks_it_seen_once(shop, customer, db_session):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    url = f"{ADMIN}/{order['public_id']}"

    assert shop.client.get(url, headers=shop.admin).json()["seen_at"] is None  # reading isn't seeing
    first = shop.client.post(f"{url}/seen", headers=shop.admin)
    assert first.status_code == 200, first.text
    assert first.headers["cache-control"] == "private, no-store"
    seen_at = first.json()["seen_at"]
    assert seen_at

    again = shop.client.post(f"{url}/seen", headers=shop.admin)
    assert again.status_code == 200
    assert again.json()["seen_at"] == seen_at  # the first time is kept


def test_only_the_shop_can_mark_an_order_seen(shop, customer):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    url = f"{ADMIN}/{order['public_id']}/seen"

    assert shop.client.post(url).status_code == 401
    assert shop.client.post(url, headers=headers).status_code == 401  # a customer's token
    assert shop.client.post(f"{ADMIN}/no-such-order/seen", headers=shop.admin).status_code == 404
    assert shop.client.get(f"{ADMIN}/{order['public_id']}", headers=shop.admin).json()["seen_at"] is None


@pytest.mark.parametrize(
    "act",
    [
        lambda shop, public_id: admin_move(shop, public_id, "confirmed"),
        lambda shop, public_id: admin_move(shop, public_id, "packed"),
        lambda shop, public_id: admin_move(shop, public_id, "cancelled", reason="Out of stock"),
        lambda shop, public_id: shop.client.post(
            f"{ADMIN}/{public_id}/payment", headers=shop.admin, json={"status": "paid"}
        ),
    ],
    ids=["confirm", "send to hub", "cancel", "mark paid"],
)
def test_anything_the_shop_does_to_an_order_marks_it_seen(shop, customer, act):
    asha, headers = customer()
    order = placed(shop, asha, headers)

    response = act(shop, order["public_id"])

    assert response.status_code == 200, response.text
    assert response.json()["seen_at"]


def test_the_unseen_count_is_orders_the_shop_has_to_act_on(shop, customer, db_session):
    for status, payment_status in [
        ("placed", "paid"),
        ("confirmed", "paid"),
        ("packed", "paid"),
        ("shipped", "paid"),
        ("awaiting_payment", "pending"),  # not an order yet
        ("delivered", "paid"),  # nothing left to do
        ("cancelled", "paid"),
        ("cancelled", "failed"),
    ]:
        make_order(db_session, status=status, payment_status=payment_status)
    assert summary(shop)["unseen"] == 4
    assert summary(shop)["awaiting_today"] == 1

    [first] = [row for row in listed(shop, unseen=True) if row["status"] == "placed"]
    shop.client.post(f"{ADMIN}/{first['public_id']}/seen", headers=shop.admin)

    assert summary(shop)["unseen"] == 3
    assert {row["status"] for row in listed(shop, unseen=True)} == {"confirmed", "packed", "shipped"}


# ---------------------------------------------------------------- stages and the one button


def test_each_status_has_a_stage_and_at_most_one_button(shop, db_session):
    expected = {
        ("awaiting_payment", "pending"): ("awaiting", None),
        ("placed", "paid"): ("paid", "packed"),
        ("confirmed", "paid"): ("paid", "packed"),
        ("packed", "paid"): ("sent", "delivered"),
        ("shipped", "paid"): ("sent", "delivered"),
        ("delivered", "paid"): ("delivered", None),
        ("cancelled", "due"): ("cancelled", None),
    }
    made = {make_order(db_session, status=status, payment_status=paid).public_id: (status, paid)
            for status, paid in expected}

    rows = listed(shop)
    assert len(rows) == len(expected)
    for row in rows:
        assert (row["stage"], row["shop_next"]) == expected[made[row["public_id"]]], row["status"]
        detail = shop.client.get(f"{ADMIN}/{row['public_id']}", headers=shop.admin).json()
        assert (detail["stage"], detail["shop_next"]) == (row["stage"], row["shop_next"])


def test_the_button_moves_an_order_paid_then_sent_to_hub_then_delivered(shop, customer):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    url = f"{ADMIN}/{order['public_id']}"
    now = shop.client.get(url, headers=shop.admin).json()
    assert (now["stage"], now["shop_next"]) == ("paid", "packed")

    sent = admin_move(shop, order["public_id"], now["shop_next"]).json()
    assert (sent["status"], sent["stage"], sent["shop_next"]) == ("packed", "sent", "delivered")
    assert sent["confirmed_at"] and sent["packed_at"]  # the step skipped is stamped too

    done = admin_move(shop, order["public_id"], sent["shop_next"]).json()
    assert (done["status"], done["stage"], done["shop_next"]) == ("delivered", "delivered", None)
    assert done["can_cancel"] is False
    assert [(e["to_status"], e["actor"]) for e in done["events"]][-2:] == [
        ("packed", "admin"), ("delivered", "admin"),
    ]
    assert admin_move(shop, order["public_id"], "packed").status_code == 409


# ---------------------------------------------------------------- refunds due


def test_a_paid_order_cancelled_has_a_refund_due_and_no_button(shop, customer):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    shop.client.post(f"{ADMIN}/{order['public_id']}/payment", headers=shop.admin, json={"status": "paid"})

    cancelled = admin_move(shop, order["public_id"], "cancelled", reason="Plant damaged").json()

    assert (cancelled["status"], cancelled["payment_status"]) == ("cancelled", "paid")
    assert (cancelled["refund_due"], cancelled["shop_next"]) == (True, None)
    [row] = listed(shop)
    assert (row["refund_due"], row["shop_next"]) == (True, None)


def test_a_second_payment_means_a_refund_due_on_a_live_order(shop, customer, db_session):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    other = placed(shop, asha, headers, slug="zz-plant", key="1c2d3e4f-0000-4000-8000-000000000002")
    for public_id in (order["public_id"], other["public_id"]):
        shop.client.post(f"{ADMIN}/{public_id}/payment", headers=shop.admin, json={"status": "paid"})

    pay_again(db_session, order["public_id"])

    rows = {row["public_id"]: row for row in listed(shop)}
    # Still a real order to send: only the second payment goes back.
    assert (rows[order["public_id"]]["refund_due"], rows[order["public_id"]]["shop_next"]) == (True, "packed")
    assert (rows[other["public_id"]]["refund_due"], rows[other["public_id"]]["shop_next"]) == (False, "packed")
    detail = shop.client.get(f"{ADMIN}/{order['public_id']}", headers=shop.admin).json()
    assert (detail["status"], detail["refund_due"], detail["shop_next"]) == ("placed", True, "packed")
    assert [p["refund_due"] for p in detail["payments"]] == [False, True]


# ---------------------------------------------------------------- days in India


def test_a_day_is_the_day_in_india(shop, db_session):
    # 23:59 in India on 1 December is 18:29 UTC; a minute after midnight is 18:31.
    before_midnight = make_order(db_session, at=datetime(2026, 12, 1, 18, 29, tzinfo=timezone.utc))
    after_midnight = make_order(db_session, at=datetime(2026, 12, 1, 18, 31, tzinfo=timezone.utc))

    assert numbers(shop, day="2026-12-01") == [before_midnight.number]
    assert numbers(shop, day="2026-12-02") == [after_midnight.number]
    assert numbers(shop, day="2026-11-30") == []


def test_a_day_must_be_a_date(shop):
    for bad in ("2026-13-01", "yesterday", "01-12-2026"):
        assert shop.client.get(ADMIN, headers=shop.admin, params={"day": bad}).status_code == 422
    assert shop.client.get(f"{ADMIN}/days", headers=shop.admin, params={"before": "soon"}).status_code == 422
    assert shop.client.get(f"{ADMIN}/days", headers=shop.admin, params={"limit": 0}).status_code == 422
    assert shop.client.get(f"{ADMIN}/days", headers=shop.admin, params={"limit": 1000}).status_code == 422
    assert shop.client.get(f"{ADMIN}/days").status_code == 401


def test_the_board_leaves_out_orders_never_paid_for(shop, db_session):
    paid = make_order(db_session)
    due = make_order(db_session, status="placed", payment_status="due")
    make_order(db_session, status="awaiting_payment", payment_status="pending")
    make_order(db_session, status="awaiting_payment", payment_status="failed")
    make_order(db_session, status="cancelled", payment_status="pending")
    make_order(db_session, status="cancelled", payment_status="failed")
    refund = make_order(db_session, status="cancelled", payment_status="paid")
    dropped = make_order(db_session, status="cancelled", payment_status="due")

    today = queries.ist_today().isoformat()
    assert set(numbers(shop, day=today, board=True)) == {paid.number, due.number, refund.number, dropped.number}
    # Still found by status and search.
    assert len(numbers(shop, day=today)) == 8
    assert len(numbers(shop, status="awaiting_payment")) == 2


def test_earlier_days_with_their_counts(shop, db_session):
    def at(day, hour_utc):
        return datetime(2026, 11, day, hour_utc, 0, tzinfo=timezone.utc)

    for moment in (at(28, 5), at(28, 19), at(30, 4), at(30, 10), at(30, 12)):
        make_order(db_session, at=moment)
    # 28 Nov 19:00 UTC is 29 Nov in India.
    make_order(db_session, at=at(29, 6), status="awaiting_payment", payment_status="pending")
    make_order(db_session, at=at(27, 6), status="cancelled", payment_status="failed")
    make_order(db_session, at=datetime(2026, 12, 1, 6, tzinfo=timezone.utc))  # the day asked about

    def days(**params):
        response = shop.client.get(f"{ADMIN}/days", headers=shop.admin, params=params)
        assert response.status_code == 200, response.text
        return [(row["day"], row["count"]) for row in response.json()]

    assert days(before="2026-12-01") == [("2026-11-30", 3), ("2026-11-29", 1), ("2026-11-28", 1)]
    assert days(before="2026-12-01", limit=2) == [("2026-11-30", 3), ("2026-11-29", 1)]
    assert days(before="2026-11-29") == [("2026-11-28", 1)]
    # Left out, it is today in India: 1 December is earlier, once it is past.
    if queries.ist_today() > date(2026, 12, 1):
        assert days()[0] == ("2026-12-01", 1)


def test_a_days_list_pages_with_the_cursor(shop, db_session):
    for hour in range(5):
        make_order(db_session, at=datetime(2026, 11, 30, 4 + hour, tzinfo=timezone.utc))

    first = shop.client.get(ADMIN, headers=shop.admin, params={"day": "2026-11-30", "board": True, "limit": 3}).json()
    rest = shop.client.get(
        ADMIN, headers=shop.admin,
        params={"day": "2026-11-30", "board": True, "limit": 3, "cursor": first["next_cursor"]},
    ).json()

    assert len(first["items"]) == 3 and first["next_cursor"]
    assert len(rest["items"]) == 2 and rest["next_cursor"] is None
    seen_numbers = [row["number"] for row in first["items"] + rest["items"]]
    assert seen_numbers == sorted(seen_numbers, reverse=True)


# ---------------------------------------------------------------- what a row and the detail carry


def test_a_row_carries_every_line_and_nothing_internal(shop, db_session):
    make_order(
        db_session,
        lines=(
            ("peace-lily", "Peace Lily", "6-inch pot", 39900, 2),
            ("zz-plant", "ZZ Plant", "", 29900, 1),
        ),
    )

    [row] = listed(shop)

    assert row["lines"] == [
        {"plant_name": "Peace Lily", "variant_label": "6-inch pot", "image_url": "/media/peace-lily.webp", "quantity": 2},
        {"plant_name": "ZZ Plant", "variant_label": "", "image_url": "/media/zz-plant.webp", "quantity": 1},
    ]
    assert (row["first_item_name"], row["more_count"]) == ("Peace Lily", 1)
    assert (row["contact_name"], row["city"], row["pincode"], row["total_minor"]) == (
        "Priya Sharma", "Chennai", "600017", 109700,
    )
    assert row["paid_at"] and row["seen_at"] is None
    assert not keys(row) & NEVER_SENT


def test_the_detail_shows_each_payments_record_but_never_its_message(shop, customer, db_session):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    shop.client.post(
        f"{ADMIN}/{order['public_id']}/payment", headers=shop.admin, json={"status": "paid", "note": "UPI"}
    )
    pay_again(db_session, order["public_id"], bank_ref="UTR-778", payload_marker="only-in-the-payload")

    response = shop.client.get(f"{ADMIN}/{order['public_id']}", headers=shop.admin)

    data = response.json()
    by_hand, second = data["payments"]
    assert (by_hand["provider"], by_hand["confirmed_via"], by_hand["bank_ref"]) == ("manual", "shop", "")
    assert by_hand["paid_at"] and by_hand["amount_minor"] == 39900
    assert (second["provider"], second["confirmed_via"], second["bank_ref"]) == ("simulated", "webhook", "UTR-778")
    assert second["provider_payment_id"] == "sim_pay_second"
    assert second["provider_order_id"].startswith("sw")  # the txnid
    assert "only-in-the-payload" not in response.text
    assert not keys(data) & NEVER_SENT


def test_an_attempt_not_paid_has_no_record_fields(shop, db_session):
    order = make_order(db_session, status="awaiting_payment", payment_status="pending")
    db_session.add(
        Payment(order_id=order.id, provider="payu", amount_minor=order.total_minor, currency="INR",
                status="created", provider_order_id="sw" + "0" * 20)
    )
    db_session.commit()

    [attempt] = shop.client.get(f"{ADMIN}/{order.public_id}", headers=shop.admin).json()["payments"]

    assert (attempt["bank_ref"], attempt["confirmed_via"], attempt["paid_at"], attempt["refund_due"]) == (
        None, None, None, False,
    )


# ---------------------------------------------------------------- migration 0012


@pytest.fixture
def at_revision_0011(tmp_path, monkeypatch):
    """A throwaway SQLite file with every migration up to the one before this."""
    url = f"sqlite:///{tmp_path / 'shop.db'}"
    monkeypatch.setattr(settings, "DATABASE_URL", url)
    monkeypatch.chdir(BACKEND)

    # alembic's env.py reconfigures logging; don't let that leak into other tests.
    loggers = {name: getattr(l, "disabled", False) for name, l in logging.root.manager.loggerDict.items()}
    config = Config(str(BACKEND / "alembic.ini"))
    command.upgrade(config, "0011")
    engine = sa.create_engine(url)

    yield config, engine
    engine.dispose()
    for name, disabled in loggers.items():
        logging.getLogger(name).disabled = disabled


def indexes(engine, table):
    return {index["name"] for index in sa.inspect(engine).get_indexes(table)}


def test_existing_orders_start_unseen_and_the_column_comes_and_goes(at_revision_0011):
    config, engine = at_revision_0011
    with engine.begin() as connection:
        insert_order(connection, None)

    command.upgrade(config, "0012")

    assert "seen_at" in columns(engine, "orders")
    assert "ix_orders_seen_at_status" in indexes(engine, "orders")
    with engine.connect() as connection:
        assert connection.execute(sa.text("SELECT seen_at FROM orders")).all() == [(None,)]
    assert schema_differences(engine) == []

    command.downgrade(config, "0011")

    assert "seen_at" not in columns(engine, "orders")
    assert "ix_orders_seen_at_status" not in indexes(engine, "orders")
    with engine.connect() as connection:
        assert connection.execute(sa.text("SELECT number FROM orders")).all() == [("SW-261201-0001",)]

    command.upgrade(config, "0012")
    assert "seen_at" in columns(engine, "orders")


# ---------------------------------------------------------------- the pick list

PICKLIST = f"{ADMIN}/picklist"
LILY = ("peace-lily", "Peace Lily", "6-inch pot", 39900, 2)
LILY_SMALL = ("peace-lily", "Peace Lily", "4-inch pot", 29900, 1)
ZZ = ("zz-plant", "ZZ Plant", "", 29900, 1)


def test_the_pick_list_adds_up_plants_still_to_pack(shop, db_session):
    make_order(db_session, status="placed", lines=(LILY, ZZ))
    make_order(db_session, status="confirmed", lines=(LILY,))
    make_order(db_session, status="placed", payment_status="due", lines=(LILY_SMALL,))
    make_order(db_session, at=datetime(2026, 11, 20, 6, tzinfo=timezone.utc), lines=(ZZ, ZZ))
    # Not to pack: already sent, delivered, cancelled, or not paid for yet.
    for status, paid in [("packed", "paid"), ("shipped", "paid"), ("delivered", "paid"),
                         ("cancelled", "paid"), ("awaiting_payment", "pending")]:
        make_order(db_session, status=status, payment_status=paid, lines=(LILY, ZZ))

    response = shop.client.get(PICKLIST, headers=shop.admin)

    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "private, no-store"
    data = response.json()
    assert [(i["plant_name"], i["variant_label"], i["quantity"], i["orders"]) for i in data["items"]] == [
        ("Peace Lily", "6-inch pot", 4, 2),
        ("ZZ Plant", "", 3, 2),
        ("Peace Lily", "4-inch pot", 1, 1),
    ]
    assert data["items"][0]["image_url"] == "/media/peace-lily.webp"
    assert (data["total_plants"], data["total_orders"]) == (8, 4)


def test_an_order_paid_twice_is_still_packed_and_a_cancelled_one_is_not(shop, customer, db_session):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    shop.client.post(f"{ADMIN}/{order['public_id']}/payment", headers=shop.admin, json={"status": "paid"})
    assert shop.client.get(PICKLIST, headers=shop.admin).json()["total_orders"] == 1

    # A second payment: a refund is due on it, but the order itself still goes out.
    pay_again(db_session, order["public_id"])
    assert shop.client.get(PICKLIST, headers=shop.admin).json()["total_orders"] == 1

    shop.client.post(
        f"{ADMIN}/{order['public_id']}/status",
        headers=shop.admin,
        json={"to": "cancelled", "reason": "Customer asked"},
    )
    assert shop.client.get(PICKLIST, headers=shop.admin).json() == {
        "items": [], "total_plants": 0, "total_orders": 0,
    }


def test_only_the_shop_sees_the_pick_list(shop, customer):
    _, headers = customer()
    assert shop.client.get(PICKLIST).status_code == 401
    assert shop.client.get(PICKLIST, headers=headers).status_code == 401
