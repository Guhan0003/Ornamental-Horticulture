"""
The shop's steps beyond the one button: going back one step to undo a press,
a stale screen never moving an order (from_status), Select moving many orders
one step forward at once, and what the customer sees of all this: "Ordered"
until the order leaves the nursery, then Shipped and Out for delivery together.

Nothing here reaches PayU (test_orders' pay_on_confirmation: payment mode none).
"""

from tests.test_order_board import listed, make_order, summary
from tests.test_orders import ADMIN, ORDERS, admin_move, customer, detail, pay_on_confirmation, placed, shop  # noqa: F401

BULK = f"{ADMIN}/bulk-status"


def admin_order(shop, public_id):
    return shop.client.get(f"{ADMIN}/{public_id}", headers=shop.admin).json()


def mine(shop, headers, public_id):
    response = shop.client.get(f"{ORDERS}/{public_id}", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


# ---------------------------------------------------------------- one step back


def test_each_stage_offers_the_step_back_but_paid_has_none(shop, db_session):
    expected = {
        "placed": None,  # the payment put it there; nothing to undo
        "confirmed": "placed",
        "packed": "confirmed",
        "shipped": "packed",
        "delivered": "shipped",
        "awaiting_payment": None,
        "cancelled": None,
    }
    made = {
        make_order(db_session, status=status, payment_status="pending" if status == "awaiting_payment" else "paid").public_id: status
        for status in expected
    }
    for row in listed(shop):
        assert row["shop_back"] == expected[made[row["public_id"]]], row["status"]
        assert admin_order(shop, row["public_id"])["shop_back"] == row["shop_back"]


def test_going_back_undoes_the_step_and_its_time_and_the_history_keeps_both(shop, customer):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    for step in ("confirmed", "packed", "shipped"):
        assert admin_move(shop, order["public_id"], step).status_code == 200
    before = admin_order(shop, order["public_id"])

    back = admin_move(shop, order["public_id"], "packed", from_status="shipped")

    assert back.status_code == 200, back.text
    data = back.json()
    assert (data["status"], data["stage"], data["shop_next"], data["shop_back"]) == (
        "packed", "nursery", "shipped", "confirmed",
    )
    assert data["shipped_at"] is None  # it hasn't left the nursery after all
    assert data["packed_at"] == before["packed_at"]  # when it got there is unchanged
    assert data["confirmed_at"] == before["confirmed_at"]
    last = data["events"][-1]
    assert (last["from_status"], last["to_status"], last["actor"], last["note"]) == (
        "shipped", "packed", "admin", "Moved back a step.",
    )
    # And forward again, stamped afresh.
    again = admin_move(shop, order["public_id"], "shipped", from_status="packed").json()
    assert again["shipped_at"]


def test_going_back_from_noted_makes_the_order_unseen_again(shop, customer):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    admin_move(shop, order["public_id"], "confirmed")
    assert summary(shop)["unseen"] == 0

    data = admin_move(shop, order["public_id"], "placed", from_status="confirmed").json()

    assert (data["status"], data["stage"], data["confirmed_at"]) == ("placed", "paid", None)
    assert summary(shop)["unseen"] == 1


def test_delivered_can_be_taken_back_one_step(shop, customer):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    admin_move(shop, order["public_id"], "delivered")

    data = admin_move(shop, order["public_id"], "shipped", from_status="delivered").json()

    assert (data["status"], data["delivered_at"], data["can_cancel"]) == ("shipped", None, True)
    assert data["shipped_at"]


# ---------------------------------------------------------------- a stale screen


def test_a_button_pressed_on_a_stale_screen_does_nothing(shop, customer):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    # Another phone moves it on to the nursery...
    admin_move(shop, order["public_id"], "confirmed")
    admin_move(shop, order["public_id"], "packed")

    # ...while this one still shows it Paid and presses Noted. Without the check,
    # packed -> confirmed would be a step back nobody meant.
    response = admin_move(shop, order["public_id"], "confirmed", from_status="placed")

    assert response.status_code == 409
    assert detail(response)["code"] == "order_moved"
    assert detail(response)["from"] == "packed"
    assert admin_order(shop, order["public_id"])["status"] == "packed"


# ---------------------------------------------------------------- Select: many at once


def bulk(shop, moves, headers=None):
    return shop.client.post(BULK, headers=shop.admin if headers is None else headers, json={"moves": moves})


def test_select_moves_each_order_one_step_forward(shop, db_session):
    paid = make_order(db_session, status="placed")
    noted = make_order(db_session, status="confirmed")
    nursery = make_order(db_session, status="packed")
    out = make_order(db_session, status="shipped")

    response = bulk(shop, [
        {"public_id": paid.public_id, "from_status": "placed", "to": "confirmed"},
        {"public_id": noted.public_id, "from_status": "confirmed", "to": "packed"},
        {"public_id": nursery.public_id, "from_status": "packed", "to": "shipped"},
        {"public_id": out.public_id, "from_status": "shipped", "to": "delivered"},
    ])

    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "private, no-store"
    assert response.json() == {
        "moved": [paid.public_id, noted.public_id, nursery.public_id, out.public_id],
        "refused": [],
    }
    statuses = {o.public_id: admin_order(shop, o.public_id) for o in (paid, noted, nursery, out)}
    assert [statuses[o.public_id]["status"] for o in (paid, noted, nursery, out)] == [
        "confirmed", "packed", "shipped", "delivered",
    ]
    assert all(statuses[o.public_id]["events"][-1]["actor"] == "admin" for o in (paid, noted, nursery, out))


def test_select_refuses_each_bad_move_on_its_own_and_still_moves_the_rest(shop, db_session):
    good = make_order(db_session, status="placed")
    moved_meanwhile = make_order(db_session, status="packed")
    jump = make_order(db_session, status="placed")
    backwards = make_order(db_session, status="shipped")
    cancel = make_order(db_session, status="placed")

    result = bulk(shop, [
        {"public_id": good.public_id, "from_status": "placed", "to": "confirmed"},
        {"public_id": good.public_id, "from_status": "placed", "to": "confirmed"},  # twice: once
        {"public_id": moved_meanwhile.public_id, "from_status": "placed", "to": "confirmed"},
        {"public_id": jump.public_id, "from_status": "placed", "to": "shipped"},
        {"public_id": backwards.public_id, "from_status": "shipped", "to": "packed"},
        {"public_id": cancel.public_id, "from_status": "placed", "to": "cancelled"},
        {"public_id": "no-such-order", "from_status": "placed", "to": "confirmed"},
    ]).json()

    assert result["moved"] == [good.public_id]
    refused = {r["public_id"]: r for r in result["refused"]}
    assert set(refused) == {
        moved_meanwhile.public_id, jump.public_id, backwards.public_id, cancel.public_id, "no-such-order",
    }
    assert refused[moved_meanwhile.public_id]["message"] == "Changed meanwhile: it is now packed."
    assert refused[moved_meanwhile.public_id]["number"] == moved_meanwhile.number
    assert refused["no-such-order"]["number"] is None
    # Refused means untouched.
    assert [admin_order(shop, o.public_id)["status"] for o in (moved_meanwhile, jump, backwards, cancel)] == [
        "packed", "placed", "shipped", "placed",
    ]
    assert admin_order(shop, good.public_id)["status"] == "confirmed"
    assert len(admin_order(shop, good.public_id)["events"]) == 1  # moved once, not twice


def test_select_is_the_shops_alone_and_bounded(shop, customer, db_session):
    order = make_order(db_session, status="placed")
    move = {"public_id": order.public_id, "from_status": "placed", "to": "confirmed"}
    _, headers = customer()

    assert shop.client.post(BULK, json={"moves": [move]}).status_code == 401
    assert bulk(shop, [move], headers=headers).status_code == 401
    assert bulk(shop, []).status_code == 422
    assert bulk(shop, [move] * 101).status_code == 422
    assert bulk(shop, [{**move, "extra": 1}]).status_code == 422
    assert admin_order(shop, order.public_id)["status"] == "placed"


# ---------------------------------------------------------------- what the customer sees


def test_the_customer_sees_ordered_until_the_order_leaves_the_nursery(shop, customer):
    asha, headers = customer()
    order = placed(shop, asha, headers)

    for step in ("confirmed", "packed"):
        admin_move(shop, order["public_id"], step)
        seen = mine(shop, headers, order["public_id"])
        assert seen["status"] == "placed", step
        assert (seen["confirmed_at"], seen["packed_at"], seen["shipped_at"]) == (None, None, None)
        assert [e["status"] for e in seen["events"]] == ["placed"]
        [row] = shop.client.get(ORDERS, headers=headers).json()["items"]
        assert row["status"] == "placed"

    admin_move(shop, order["public_id"], "shipped")
    seen = mine(shop, headers, order["public_id"])
    assert seen["status"] == "shipped" and seen["shipped_at"]
    assert [e["status"] for e in seen["events"]] == ["placed", "shipped"]

    admin_move(shop, order["public_id"], "delivered")
    seen = mine(shop, headers, order["public_id"])
    assert seen["status"] == "delivered" and seen["delivered_at"]
    assert [e["status"] for e in seen["events"]] == ["placed", "shipped", "delivered"]


def test_a_step_the_shop_undid_leaves_no_trace_for_the_customer(shop, customer):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    admin_move(shop, order["public_id"], "shipped")
    admin_move(shop, order["public_id"], "packed", from_status="shipped")  # pressed by mistake

    seen = mine(shop, headers, order["public_id"])

    assert (seen["status"], seen["shipped_at"]) == ("placed", None)
    assert [e["status"] for e in seen["events"]] == ["placed"]

    admin_move(shop, order["public_id"], "shipped", from_status="packed")
    seen = mine(shop, headers, order["public_id"])
    assert [e["status"] for e in seen["events"]] == ["placed", "shipped"]
