"""
Recording a refund: what it changes, what it refuses, and what it stops showing.

The shop gives the money back in PayU's own dashboard; these are the rules for
writing that down. The point of the feature is the last group: an order that was
paid and cancelled says "Refund due" for ever until a refund is recorded against
it.
"""

import pytest
from sqlalchemy import text

from app.models.order import Refund
from app.services.orders import statuses as s
from tests.test_orders import (
    ACCOUNT,
    ADMIN,
    ORDERS,
    add,
    body,
    customer,  # noqa: F401 - fixture
    detail,
    outbox,  # noqa: F401 - fixture
    pay_on_confirmation,  # noqa: F401 - autouse fixture
    place,
    placed,
    shop,  # noqa: F401 - fixture
    simulated,  # noqa: F401 - fixture
)

REFERENCE = "payu-refund-0001"


def refund(shop, public_id, **fields):
    data = {"amount_minor": 39900, "reference": REFERENCE, **fields}
    return shop.client.post(f"{ADMIN}/{public_id}/refund", headers=shop.admin, json=data)


def paid_order(shop, customer, simulated):
    """An order paid for with the simulated provider, then cancelled by the shop."""
    user, headers = customer()
    cart = add(shop, headers, "peace-lily")
    response = place(shop, user, headers, cart["subtotal_minor"])
    assert response.status_code == 201, response.text
    order = response.json()

    start = shop.client.post(f"{ORDERS}/{order['public_id']}/pay", headers=headers)
    assert start.status_code == 200, start.text
    done = shop.client.post(
        f"{ORDERS}/{order['public_id']}/pay/simulate",
        headers=headers,
        json={"payment_id": start.json()["payment_id"], "outcome": "success"},
    )
    assert done.status_code == 200, done.text
    return done.json(), headers


# ---------------------------------------------------------------- the happy path


def test_a_full_refund_marks_the_order_refunded(shop, customer, simulated):
    order, _ = paid_order(shop, customer, simulated)

    response = refund(shop, order["public_id"])
    assert response.status_code == 200, response.text
    body_ = response.json()
    assert body_["payment_status"] == "refunded"
    assert body_["refunded_minor"] == 39900
    assert body_["paid_minor"] == 39900
    assert body_["can_refund"] is False
    assert [r["reference"] for r in body_["refunds"]] == [REFERENCE]


def test_the_refund_is_on_the_timeline(shop, customer, simulated):
    order, _ = paid_order(shop, customer, simulated)
    refund(shop, order["public_id"], note="Plant arrived broken")

    events = shop.client.get(f"{ADMIN}/{order['public_id']}", headers=shop.admin).json()["events"]
    last = events[-1]
    assert last["actor"] == "admin"
    assert last["payment_status"] == "refunded"
    assert REFERENCE in last["note"]


def test_a_refund_keeps_the_order_where_it_is(shop, customer, simulated):
    """Money going back does not un-deliver a plant, or un-cancel an order."""
    order, _ = paid_order(shop, customer, simulated)
    was = order["status"]

    response = refund(shop, order["public_id"])
    assert response.json()["status"] == was


def test_a_partial_refund_leaves_the_order_paid(shop, customer, simulated):
    order, _ = paid_order(shop, customer, simulated)

    response = refund(shop, order["public_id"], amount_minor=10000)
    assert response.status_code == 200, response.text
    body_ = response.json()
    # Still paid: the order has been paid for, and some of it has gone back.
    assert body_["payment_status"] == "paid"
    assert body_["refunded_minor"] == 10000
    assert body_["can_refund"] is True


def test_partial_refunds_add_up_to_a_full_one(shop, customer, simulated):
    order, _ = paid_order(shop, customer, simulated)

    refund(shop, order["public_id"], amount_minor=20000, reference="utr-1")
    response = refund(shop, order["public_id"], amount_minor=19900, reference="utr-2")
    assert response.status_code == 200, response.text
    assert response.json()["payment_status"] == "refunded"
    assert response.json()["refunded_minor"] == 39900


# ---------------------------------------------------------------- the refusals


def test_an_unpaid_order_cannot_be_refunded(shop, customer):
    order = placed(shop, *customer())

    response = refund(shop, order["public_id"])
    assert response.status_code == 409
    assert detail(response)["code"] == "not_paid"


def test_more_than_arrived_is_refused(shop, customer, simulated):
    order, _ = paid_order(shop, customer, simulated)

    response = refund(shop, order["public_id"], amount_minor=40000)
    assert response.status_code == 409
    assert detail(response)["code"] == "refund_too_much"


def test_more_than_is_left_after_a_partial_refund_is_refused(shop, customer, simulated):
    order, _ = paid_order(shop, customer, simulated)
    refund(shop, order["public_id"], amount_minor=30000, reference="utr-1")

    response = refund(shop, order["public_id"], amount_minor=10000, reference="utr-2")
    assert response.status_code == 409
    assert detail(response)["code"] == "refund_too_much"


def test_the_same_reference_twice_is_refused(shop, customer, simulated):
    """Keying PayU's refund id in again must not count the money back twice."""
    order, _ = paid_order(shop, customer, simulated)
    first = refund(shop, order["public_id"], amount_minor=10000)
    assert first.status_code == 200, first.text

    again = refund(shop, order["public_id"], amount_minor=10000)
    assert again.status_code == 409
    assert detail(again)["code"] == "refund_already_recorded"
    assert shop.db.query(Refund).count() == 1


def test_a_refund_needs_a_reference(shop, customer, simulated):
    order, _ = paid_order(shop, customer, simulated)

    response = refund(shop, order["public_id"], reference="")
    assert response.status_code == 422


def test_a_refund_of_nothing_is_refused(shop, customer, simulated):
    order, _ = paid_order(shop, customer, simulated)

    assert refund(shop, order["public_id"], amount_minor=0).status_code == 422
    assert refund(shop, order["public_id"], amount_minor=-100).status_code == 422


def test_only_the_shop_can_record_a_refund(shop, customer, simulated):
    order, headers = paid_order(shop, customer, simulated)

    # A customer's own token is not the admin's.
    response = shop.client.post(
        f"{ADMIN}/{order['public_id']}/refund",
        headers=headers,
        json={"amount_minor": 100, "reference": "x"},
    )
    assert response.status_code == 401
    # And nobody at all.
    assert shop.client.post(
        f"{ADMIN}/{order['public_id']}/refund", json={"amount_minor": 100, "reference": "x"}
    ).status_code == 401


# ---------------------------------------------------------------- what it stops showing


def test_a_cancelled_paid_order_stops_saying_refund_due(shop, customer, simulated):
    """The whole point: 'Refund due' goes away once the money has gone back."""
    order, _ = paid_order(shop, customer, simulated)
    cancelled = shop.client.post(
        f"{ADMIN}/{order['public_id']}/status",
        headers=shop.admin,
        json={"to": "cancelled", "reason": "Out of stock after all"},
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["refund_due"] is True

    refunded = refund(shop, order["public_id"])
    assert refunded.status_code == 200, refunded.text
    assert refunded.json()["refund_due"] is False


def test_a_partial_refund_leaves_it_still_due(shop, customer, simulated):
    """Half the money back is not the money back."""
    order, _ = paid_order(shop, customer, simulated)
    shop.client.post(
        f"{ADMIN}/{order['public_id']}/status",
        headers=shop.admin,
        json={"to": "cancelled", "reason": "Out of stock after all"},
    )

    response = refund(shop, order["public_id"], amount_minor=10000)
    assert response.json()["refund_due"] is True


def test_the_board_stops_flagging_a_refunded_order(shop, customer, simulated):
    order, _ = paid_order(shop, customer, simulated)
    shop.client.post(
        f"{ADMIN}/{order['public_id']}/status",
        headers=shop.admin,
        json={"to": "cancelled", "reason": "Out of stock after all"},
    )
    refund(shop, order["public_id"])

    rows = shop.client.get(f"{ADMIN}?status=cancelled", headers=shop.admin).json()["items"]
    [row] = [r for r in rows if r["public_id"] == order["public_id"]]
    assert row["refund_due"] is False


# ------------------------------------------------- the code may arrive before the migration


def test_an_order_still_reads_without_the_refunds_table(shop, customer, simulated, db_session):
    """
    The deploy restarts the API whether or not `alembic upgrade head` worked, and
    reading an order asks about its refunds. A missing table must leave the
    dashboard working, as a missing plant_taps does, not 500 every order.
    """
    order, _ = paid_order(shop, customer, simulated)
    db_session.execute(text("DROP TABLE refunds"))
    db_session.commit()

    response = shop.client.get(f"{ADMIN}/{order['public_id']}", headers=shop.admin)
    assert response.status_code == 200, response.text
    body_ = response.json()
    assert body_["refunds"] == []
    assert body_["refunded_minor"] == 0
    # And the list, which works out refunds due across a whole page of orders.
    assert shop.client.get(ADMIN, headers=shop.admin).status_code == 200


def test_recording_a_refund_without_the_table_is_not_swallowed(shop, customer, simulated, db_session):
    """Reading tolerates it; writing must not pretend the money was recorded."""
    order, _ = paid_order(shop, customer, simulated)
    db_session.execute(text("DROP TABLE refunds"))
    db_session.commit()

    with pytest.raises(Exception):
        refund(shop, order["public_id"])
