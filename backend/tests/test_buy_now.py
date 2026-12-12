"""
"Buy now": ordering one plant from its own page, without the cart. The same
checkout as the cart's, the same money rules, and the cart is left as it was.
"""

import pytest

from app.core.config import settings
from app.models.cart import CartItem
from app.models.order import Order, OrderItem
from tests.test_orders import (  # noqa: F401 - fixtures
    ACCOUNT,
    ORDERS,
    PREVIEW,
    add,
    customer,
    detail,
    pay_on_confirmation,
    shop,
    simulated,
)

KEY = "7d1c2b3a-0000-4000-8000-00000000b0b0"


def buy(slug="peace-lily", **fields):
    return {"slug": slug, **fields}


def preview(shop, headers, buy_now, **extra):
    return shop.client.post(PREVIEW, headers=headers, json={"buy_now": buy_now, **extra})


def place(shop, user, headers, buy_now, total, key=KEY, **extra):
    return shop.client.post(
        ORDERS,
        headers=headers,
        json={
            "address_id": user.address_id,
            "expected_total_minor": total,
            "idempotency_key": key,
            "buy_now": buy_now,
            **extra,
        },
    )


def cart_lines(shop):
    shop.db.expire_all()
    return [(line.variant_id, line.quantity) for line in shop.db.query(CartItem).order_by(CartItem.id)]


# ---------------------------------------------------------------- the preview


def test_the_preview_is_of_that_one_plant(shop, customer):
    _, headers = customer()

    data = preview(shop, headers, buy("peace-lily", quantity=2)).json()

    assert data["ready"] is True and data["blockers"] == []
    [line] = data["lines"]
    assert (line["plant_slug"], line["quantity"], line["unit_price_minor"]) == ("peace-lily", 2, 39900)
    assert line["variant_id"] == shop.size("peace-lily")
    assert data["total_minor"] == 79800


def test_the_cart_does_not_come_into_it(shop, customer):
    _, headers = customer()
    add(shop, headers, "zz-plant", 3)

    [line] = preview(shop, headers, buy("peace-lily")).json()["lines"]

    assert line["plant_slug"] == "peace-lily"
    # And without buy_now, the preview is still the cart's.
    [cart] = shop.client.post(PREVIEW, headers=headers, json={}).json()["lines"]
    assert cart["plant_slug"] == "zz-plant"


def test_a_chosen_size(shop, customer):
    _, headers = customer()
    response = shop.client.put(
        "/api/v1/plants/peace-lily/variants",
        headers=shop.admin,
        json={
            "variants": [
                {"id": shop.size("peace-lily"), "label": "4-inch pot", "price_minor": 39900, "is_default": True},
                {"label": "6-inch pot", "price_minor": 59900},
            ]
        },
    )
    assert response.status_code == 200, response.text
    large = next(v for v in response.json() if v["label"] == "6-inch pot")

    [line] = preview(shop, headers, buy(variant_id=large["id"])).json()["lines"]

    assert (line["variant_label"], line["unit_price_minor"]) == ("6-inch pot", 59900)
    # Another plant's size is not this plant's.
    zz = shop.size("zz-plant")
    refused = preview(shop, headers, buy(variant_id=zz))
    assert (refused.status_code, detail(refused)["code"]) == (404, "plant_unavailable")


def test_a_plant_that_is_gone(shop, customer):
    _, headers = customer()
    refused = preview(shop, headers, buy("not-a-plant"))
    assert (refused.status_code, detail(refused)["code"]) == (404, "plant_unavailable")


@pytest.mark.parametrize("wrong", [{"quantity": 0}, {"quantity": 10}, {"slug": ""}, {"price": 1}])
def test_what_it_will_not_take(shop, customer, wrong):
    _, headers = customer()
    assert preview(shop, headers, {**buy(), **wrong}).status_code == 422


def test_what_cannot_be_bought_is_said(shop, customer):
    _, headers = customer()
    shop.patch("zz-plant", availability="sold_out")

    sold = preview(shop, headers, buy("zz-plant")).json()
    unpriced = preview(shop, headers, buy("monstera-albo")).json()

    assert sold["blockers"] == ["cart_problems"] and sold["lines"][0]["problem"]["code"] == "sold_out"
    assert unpriced["lines"][0]["problem"]["code"] == "price_on_request"


# ---------------------------------------------------------------- placing


def test_buying_one_plant(shop, customer):
    user, headers = customer()

    response = place(shop, user, headers, buy(quantity=2), 79800)

    assert response.status_code == 201, response.text
    order = response.json()
    assert (order["status"], order["total_minor"], order["item_count"]) == ("placed", 79800, 2)
    [item] = order["items"]
    assert (item["plant_slug"], item["quantity"], item["line_total_minor"]) == ("peace-lily", 2, 79800)


def test_the_cart_is_left_as_it_was(shop, customer):
    """Even with the very plant bought in it."""
    user, headers = customer()
    add(shop, headers, "zz-plant", 3)
    add(shop, headers, "peace-lily")
    before = cart_lines(shop)

    assert place(shop, user, headers, buy(), 39900).status_code == 201

    assert cart_lines(shop) == before
    # And the cart can still be ordered on its own afterwards.
    cart = shop.client.post(PREVIEW, headers=headers, json={}).json()
    assert cart["ready"] is True and len(cart["lines"]) == 2


def test_an_empty_cart_does_not_stop_it(shop, customer):
    user, headers = customer()
    assert cart_lines(shop) == []
    assert place(shop, user, headers, buy(), 39900).status_code == 201


def test_the_same_tap_twice_is_one_order(shop, customer):
    user, headers = customer()
    first = place(shop, user, headers, buy(), 39900)
    again = place(shop, user, headers, buy(), 39900)
    assert (first.status_code, again.status_code) == (201, 200)
    assert first.json()["public_id"] == again.json()["public_id"]
    assert shop.db.query(Order).count() == 1


def test_a_changed_price_is_asked_about_again(shop, customer):
    user, headers = customer()
    shop.patch("peace-lily", price_minor=44900)

    refused = place(shop, user, headers, buy(), 39900)

    assert (refused.status_code, detail(refused)["code"]) == (409, "price_changed")
    assert detail(refused)["preview"]["total_minor"] == 44900
    assert shop.db.query(Order).count() == 0


def test_what_cannot_be_bought_is_refused(shop, customer):
    user, headers = customer()
    shop.patch("zz-plant", availability="sold_out")

    refused = place(shop, user, headers, buy("zz-plant"), 29900)

    assert (refused.status_code, detail(refused)["code"]) == (409, "cart_problems")
    assert detail(refused)["message"] == "This plant can't be ordered as it is."
    assert place(shop, user, headers, buy("not-a-plant"), 100).status_code == 404


def test_stock_is_taken_and_never_oversold(shop, customer):
    user, headers = customer()
    shop.stock("peace-lily", 2)

    refused = place(shop, user, headers, buy(quantity=3), 3 * 39900)
    assert detail(refused)["code"] == "cart_problems"
    assert detail(refused)["lines"][0]["problem"] == {
        "code": "limited_stock",
        "message": "Only 2 left. Lower the quantity to 2 to order it.",
        "available": 2,
    }

    assert place(shop, user, headers, buy(quantity=2), 2 * 39900).status_code == 201
    assert shop.stock_of("peace-lily") == 0
    assert shop.db.query(OrderItem).one().stock_taken is True


def test_paid_online_it_waits_for_its_payment(shop, customer, simulated):
    user, headers = customer()
    order = place(shop, user, headers, buy(), 39900).json()
    assert (order["status"], order["payment_status"], order["can_pay"]) == ("awaiting_payment", "pending", True)


def test_the_same_rules_as_the_cart(shop, account_client, make_customer, monkeypatch):
    """Signed in, ready to order, and only while ordering here is on."""
    assert shop.client.post(PREVIEW, json={"buy_now": buy()}).status_code == 401

    user, headers = make_customer(email="asha@example.com")
    refused = shop.client.post(
        ORDERS,
        headers=headers,
        json={"address_id": 1, "expected_total_minor": 39900, "idempotency_key": KEY, "buy_now": buy()},
    )
    assert detail(refused)["code"] == "phone_required"

    monkeypatch.setattr(settings, "CHECKOUT_ENABLED", False)
    assert preview(shop, headers, buy()).status_code == 503
