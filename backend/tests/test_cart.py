"""
The signed-in customer's cart: live prices, the problems a line can have, the
limits it shares with My list, and the merge of the phone's list at sign-in.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import settings
from app.main import create_app
from app.models.cart import Cart, CartItem
from tests.test_variants import default_of, make_plant

CART = "/api/v1/account/cart"


@pytest.fixture
def shop(account_client, admin_headers, db_session):
    """Three plants, each with its default size, and a way to set their sizes."""
    make_plant(account_client, admin_headers, slug="peace-lily", price_minor=39900, original_price_minor=49900)
    make_plant(account_client, admin_headers, slug="zz-plant", price_minor=29900)
    make_plant(account_client, admin_headers, slug="monstera-albo")  # price on request

    class Shop:
        client = account_client
        admin = admin_headers

        def size(self, slug):
            return default_of(db_session, slug).id

        def set_sizes(self, slug, variants):
            response = account_client.put(
                f"/api/v1/plants/{slug}/variants", headers=admin_headers, json={"variants": variants}
            )
            assert response.status_code == 200, response.text
            return response.json()

        def patch(self, slug, **fields):
            response = account_client.patch(f"/api/v1/plants/{slug}", headers=admin_headers, json=fields)
            assert response.status_code == 200, response.text

    return Shop()


@pytest.fixture
def asha(make_customer):
    return make_customer(email="asha@example.com")[1]


def put(client, headers, variant_id, quantity):
    return client.put(f"{CART}/items/{variant_id}", headers=headers, json={"quantity": quantity})


def add(shop, headers, slug, quantity=1):
    response = put(shop.client, headers, shop.size(slug), quantity)
    assert response.status_code == 200, response.text
    return response.json()


# ---------------------------------------------------------------- reading


def test_a_new_customers_cart_is_empty(account_client, asha):
    response = account_client.get(CART, headers=asha)

    assert response.status_code == 200
    assert response.json() == {
        "lines": [], "subtotal_minor": 0, "currency": "INR", "item_count": 0,
        "checkout_ready": False, "problems": [], "notices": [],
    }
    assert response.headers["cache-control"] == "private, no-store"


def test_the_cart_needs_a_signed_in_customer(account_client, admin_headers):
    for headers in ({}, admin_headers):
        response = account_client.get(CART, headers=headers)
        assert response.status_code == 401
        assert response.headers["cache-control"] == "private, no-store"


def test_a_line_carries_todays_price_and_the_plant(shop, asha):
    add(shop, asha, "peace-lily", 2)
    cart = add(shop, asha, "zz-plant")

    [lily, zz] = cart["lines"]
    assert lily["variant_id"] == shop.size("peace-lily")
    assert lily["plant"] == {
        "slug": "peace-lily", "common_name": "Peace Lily",
        "image": {
            "url": "https://example.supabase.co/storage/v1/object/public/plant-images/a.webp",
            "alt": "A peace lily in a white pot", "background": "#c3c4c9",
        },
    }
    assert lily["variant"] == {"label": "", "is_default": True, "price_note": ""}
    assert (lily["unit_price_minor"], lily["original_price_minor"], lily["quantity"], lily["line_total_minor"]) == (
        39900, 49900, 2, 79800,
    )
    assert (lily["availability"], lily["stock_quantity"], lily["problems"]) == ("in_stock", None, [])
    assert cart["subtotal_minor"] == 79800 + 29900
    assert cart["item_count"] == 3
    assert cart["checkout_ready"] is True
    assert zz["plant"]["slug"] == "zz-plant"


def test_the_price_is_read_again_every_time(shop, asha):
    add(shop, asha, "zz-plant", 3)
    shop.patch("zz-plant", price_minor=31900)

    cart = shop.client.get(CART, headers=asha).json()

    assert cart["lines"][0]["unit_price_minor"] == 31900
    assert cart["subtotal_minor"] == 3 * 31900


# ---------------------------------------------------------------- problems


def test_a_line_that_sells_out_stays_but_is_not_counted(shop, asha):
    add(shop, asha, "peace-lily", 2)
    add(shop, asha, "zz-plant")
    shop.patch("peace-lily", availability="sold_out")

    cart = shop.client.get(CART, headers=asha).json()

    lily = cart["lines"][0]
    assert lily["availability"] == "sold_out"
    assert [p["code"] for p in lily["problems"]] == ["sold_out"]
    assert cart["subtotal_minor"] == 29900
    assert cart["item_count"] == 1
    assert cart["checkout_ready"] is False
    assert cart["problems"] == [{**lily["problems"][0], "variant_id": lily["variant_id"]}]


def test_a_line_without_a_price_is_counted_but_not_totalled(shop, asha):
    add(shop, asha, "monstera-albo", 2)
    cart = add(shop, asha, "zz-plant")

    albo = cart["lines"][0]
    assert albo["unit_price_minor"] is None
    assert albo["line_total_minor"] is None
    assert [p["code"] for p in albo["problems"]] == ["price_on_request"]
    assert cart["subtotal_minor"] == 29900
    assert cart["item_count"] == 3
    assert cart["checkout_ready"] is False


def test_stock_falling_below_a_line_is_limited_stock(shop, asha):
    lily = shop.size("peace-lily")
    add(shop, asha, "peace-lily", 5)
    shop.set_sizes("peace-lily", [{"id": lily, "price_minor": 39900, "stock_quantity": 2, "is_default": True}])

    cart = shop.client.get(CART, headers=asha).json()

    [problem] = cart["lines"][0]["problems"]
    assert problem["code"] == "limited_stock"
    assert problem["available"] == 2
    assert "Only 2 left" in problem["message"]
    assert cart["checkout_ready"] is False


def test_counted_stock_that_runs_out_is_sold_out(shop, asha):
    lily = shop.size("peace-lily")
    add(shop, asha, "peace-lily")
    shop.set_sizes("peace-lily", [{"id": lily, "price_minor": 39900, "stock_quantity": 0, "is_default": True}])

    line = shop.client.get(CART, headers=asha).json()["lines"][0]

    assert line["availability"] == "sold_out"
    assert [p["code"] for p in line["problems"]] == ["sold_out"]


# ---------------------------------------------------------------- setting a quantity


def test_setting_a_quantity_replaces_it(shop, asha):
    add(shop, asha, "zz-plant", 4)
    cart = add(shop, asha, "zz-plant", 2)
    assert [line["quantity"] for line in cart["lines"]] == [2]


def test_zero_takes_a_line_out(shop, asha):
    add(shop, asha, "zz-plant", 4)
    cart = add(shop, asha, "zz-plant", 0)
    assert cart["lines"] == []


@pytest.mark.parametrize("quantity", [-1, 10, 100])
def test_a_quantity_outside_one_to_nine_is_refused_plainly(shop, asha, quantity):
    response = put(shop.client, asha, shop.size("zz-plant"), quantity)

    assert response.status_code == 422
    assert response.json()["detail"] == "Choose between 1 and 9 of each plant."
    assert response.headers["cache-control"] == "private, no-store"


def test_a_cart_holds_fifteen_plants(shop, asha):
    lily = shop.size("peace-lily")
    sizes = shop.set_sizes(
        "peace-lily",
        [{"id": lily, "label": "Size 0", "price_minor": 100, "is_default": True}]
        + [{"label": f"Size {n}", "price_minor": 100} for n in range(1, 10)],
    )
    zz = shop.size("zz-plant")
    more = shop.set_sizes(
        "zz-plant",
        [{"id": zz, "label": "Size 0", "price_minor": 100, "is_default": True}]
        + [{"label": f"Size {n}", "price_minor": 100} for n in range(1, 10)],
    )
    ids = [v["id"] for v in sizes + more]

    for variant_id in ids[:15]:
        assert put(shop.client, asha, variant_id, 1).status_code == 200

    refused = put(shop.client, asha, ids[15], 1)
    assert refused.status_code == 422
    assert refused.json()["detail"] == "Your cart can hold up to 15 plants. Remove one to add another."
    # A line already there can still be changed.
    assert put(shop.client, asha, ids[0], 3).status_code == 200


def test_a_sold_out_size_cannot_be_added(shop, asha):
    shop.patch("zz-plant", availability="sold_out")

    response = put(shop.client, asha, shop.size("zz-plant"), 1)

    assert response.status_code == 409
    assert response.json()["detail"] == "This plant is sold out."
    assert response.headers["cache-control"] == "private, no-store"


def test_a_size_that_does_not_exist_is_not_found(shop, asha):
    assert put(shop.client, asha, 999_999, 1).status_code == 404


def test_counted_stock_caps_the_quantity_and_says_so(shop, asha):
    lily = shop.size("peace-lily")
    shop.set_sizes("peace-lily", [{"id": lily, "price_minor": 39900, "stock_quantity": 1, "is_default": True}])

    cart = add(shop, asha, "peace-lily", 4)

    assert cart["lines"][0]["quantity"] == 1
    assert cart["lines"][0]["problems"] == []
    assert cart["notices"] == [{
        "code": "quantity_capped", "variant_id": lily, "quantity": 1,
        "message": "Only 1 left, so your cart has 1.",
    }]
    assert cart["checkout_ready"] is True


def test_a_quantity_may_be_lowered_on_a_line(shop, asha):
    add(shop, asha, "zz-plant", 9)
    assert add(shop, asha, "zz-plant", 1)["notices"] == []


# ---------------------------------------------------------------- removing


def test_a_line_can_be_removed_and_removing_it_again_is_fine(shop, asha):
    add(shop, asha, "zz-plant")
    add(shop, asha, "peace-lily")

    for _ in range(2):
        response = shop.client.delete(f"{CART}/items/{shop.size('zz-plant')}", headers=asha)
        assert response.status_code == 200
        assert response.headers["cache-control"] == "private, no-store"
        assert [line["plant"]["slug"] for line in response.json()["lines"]] == ["peace-lily"]


def test_the_cart_can_be_cleared(shop, asha, db_session):
    add(shop, asha, "zz-plant")
    add(shop, asha, "peace-lily")

    response = shop.client.delete(CART, headers=asha)

    assert response.status_code == 200
    assert response.json()["lines"] == []
    assert db_session.scalars(select(CartItem)).all() == []


def test_removing_from_a_cart_that_was_never_made(account_client, asha):
    assert account_client.delete(f"{CART}/items/1", headers=asha).status_code == 200
    assert account_client.delete(CART, headers=asha).status_code == 200


# ---------------------------------------------------------------- whose cart


def test_each_customer_sees_only_their_own_cart(shop, asha, make_customer):
    _, ravi = make_customer(email="ravi@example.com")
    add(shop, asha, "zz-plant", 2)
    add(shop, ravi, "peace-lily")

    assert [l["plant"]["slug"] for l in shop.client.get(CART, headers=asha).json()["lines"]] == ["zz-plant"]
    assert [l["plant"]["slug"] for l in shop.client.get(CART, headers=ravi).json()["lines"]] == ["peace-lily"]

    # Removing or clearing touches only your own.
    shop.client.delete(f"{CART}/items/{shop.size('peace-lily')}", headers=asha)
    shop.client.delete(CART, headers=asha)
    assert len(shop.client.get(CART, headers=ravi).json()["lines"]) == 1


def test_one_cart_per_customer(shop, asha, db_session):
    add(shop, asha, "zz-plant")
    add(shop, asha, "peace-lily")
    assert len(db_session.scalars(select(Cart)).all()) == 1


# ---------------------------------------------------------------- the plant going


def test_a_deleted_plant_leaves_every_cart(shop, asha, make_customer):
    """Its sizes go with it, and their lines with them: nothing is left to sell."""
    _, ravi = make_customer(email="ravi@example.com")
    add(shop, asha, "zz-plant")
    add(shop, asha, "peace-lily")
    add(shop, ravi, "zz-plant")

    assert shop.client.delete("/api/v1/plants/zz-plant", headers=shop.admin).status_code == 204

    asha_cart = shop.client.get(CART, headers=asha).json()
    assert [l["plant"]["slug"] for l in asha_cart["lines"]] == ["peace-lily"]
    assert asha_cart["checkout_ready"] is True
    assert shop.client.get(CART, headers=ravi).json()["lines"] == []


def test_a_size_the_shop_stops_selling_leaves_the_cart_and_one_it_keeps_stays(shop, asha):
    lily = shop.size("peace-lily")
    sizes = shop.set_sizes("peace-lily", [
        {"id": lily, "label": "6-inch pot", "price_minor": 39900, "is_default": True},
        {"label": "8-inch pot", "price_minor": 59900},
    ])
    large = sizes[1]["id"]
    put(shop.client, asha, lily, 1)
    put(shop.client, asha, large, 1)

    shop.set_sizes("peace-lily", [
        {"id": lily, "label": "6-inch pot", "price_minor": 41000, "is_default": True},
    ])

    [line] = shop.client.get(CART, headers=asha).json()["lines"]
    assert (line["variant_id"], line["unit_price_minor"]) == (lily, 41000)


def test_deleting_the_account_empties_the_cart(shop, asha, db_session):
    from app.models.customer import User
    from app.services.accounts.deletion import delete_account

    add(shop, asha, "zz-plant")
    user = db_session.scalar(select(User).where(User.email == "asha@example.com"))

    delete_account(db_session, user)

    assert db_session.scalars(select(Cart)).all() == []
    assert db_session.scalars(select(CartItem)).all() == []


# ---------------------------------------------------------------- the merge at sign-in


def merge(client, headers, items):
    return client.post(f"{CART}/merge", headers=headers, json={"items": items})


def test_the_phones_list_lands_in_an_empty_cart(shop, asha):
    response = merge(shop.client, asha, [
        {"slug": "peace-lily", "quantity": 2}, {"slug": "zz-plant", "quantity": 1},
    ])

    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "private, no-store"
    body = response.json()
    assert [(l["plant"]["slug"], l["quantity"]) for l in body["lines"]] == [("peace-lily", 2), ("zz-plant", 1)]
    # No size from the phone means the default.
    assert body["lines"][0]["variant_id"] == shop.size("peace-lily")
    assert body["skipped"] == []
    assert body["subtotal_minor"] == 2 * 39900 + 29900


def test_merging_adds_to_what_is_already_there(shop, asha):
    add(shop, asha, "zz-plant", 3)

    body = merge(shop.client, asha, [{"slug": "zz-plant", "quantity": 2}]).json()

    assert [l["quantity"] for l in body["lines"]] == [5]


def test_merging_twice_adds_twice(shop, asha):
    """Why the phone must clear its own list once a merge succeeds."""
    merge(shop.client, asha, [{"slug": "zz-plant", "quantity": 2}])
    body = merge(shop.client, asha, [{"slug": "zz-plant", "quantity": 2}]).json()
    assert body["lines"][0]["quantity"] == 4


def test_merging_caps_at_nine_and_at_the_stock(shop, asha):
    lily = shop.size("peace-lily")
    shop.set_sizes("peace-lily", [{"id": lily, "price_minor": 39900, "stock_quantity": 3, "is_default": True}])
    add(shop, asha, "zz-plant", 7)

    body = merge(shop.client, asha, [
        {"slug": "zz-plant", "quantity": 5}, {"slug": "peace-lily", "quantity": 5},
    ]).json()

    assert [l["quantity"] for l in body["lines"]] == [9, 3]
    assert [(n["variant_id"], n["quantity"]) for n in body["notices"]] == [
        (shop.size("zz-plant"), 9), (lily, 3),
    ]
    assert body["notices"][0]["message"] == "You can have up to 9 of each plant, so your cart has 9."


@pytest.mark.parametrize("quantity, kept", [(0, 1), (-4, 1), (50, 9)])
def test_a_phones_odd_quantity_is_brought_into_range(shop, asha, quantity, kept):
    body = merge(shop.client, asha, [{"slug": "zz-plant", "quantity": quantity}]).json()
    assert body["lines"][0]["quantity"] == kept


def test_plants_not_in_the_shop_are_skipped_and_listed(shop, asha):
    body = merge(shop.client, asha, [
        {"slug": "long-gone"}, {"slug": "zz-plant"}, {"slug": "long-gone"},
        {"slug": "zz-plant", "variant_id": shop.size("peace-lily")},
        {"slug": "peace-lily", "variant_id": 999_999},
    ]).json()

    assert [l["plant"]["slug"] for l in body["lines"]] == ["zz-plant"]
    assert body["skipped"] == [
        {"slug": "long-gone", "reason": "not_found"},
        {"slug": "zz-plant", "reason": "size_not_found"},
        {"slug": "peace-lily", "reason": "size_not_found"},
    ]


def test_a_named_size_is_merged_as_that_size(shop, asha):
    lily = shop.size("peace-lily")
    sizes = shop.set_sizes("peace-lily", [
        {"id": lily, "label": "6-inch pot", "price_minor": 39900, "is_default": True},
        {"label": "8-inch pot", "price_minor": 59900},
    ])

    body = merge(shop.client, asha, [{"slug": "peace-lily", "variant_id": sizes[1]["id"]}]).json()

    assert body["lines"][0]["variant"]["label"] == "8-inch pot"


def test_sold_out_plants_are_merged_and_flagged(shop, asha):
    """My list keeps a plant that sells out, so the cart does too."""
    shop.patch("zz-plant", availability="sold_out")

    body = merge(shop.client, asha, [{"slug": "zz-plant", "quantity": 2}]).json()

    assert body["lines"][0]["quantity"] == 2
    assert [p["code"] for p in body["lines"][0]["problems"]] == ["sold_out"]
    assert body["checkout_ready"] is False


def test_a_merge_stops_at_fifteen_plants(shop, asha):
    lily = shop.size("peace-lily")
    sizes = shop.set_sizes(
        "peace-lily",
        [{"id": lily, "label": "Size 0", "price_minor": 100, "is_default": True}]
        + [{"label": f"Size {n}", "price_minor": 100} for n in range(1, 10)],
    )
    zz = shop.size("zz-plant")
    more = shop.set_sizes(
        "zz-plant",
        [{"id": zz, "label": "Size 0", "price_minor": 100, "is_default": True}]
        + [{"label": f"Size {n}", "price_minor": 100} for n in range(1, 5)],
    )
    for variant in sizes + more:
        assert put(shop.client, asha, variant["id"], 1).status_code == 200

    body = merge(shop.client, asha, [{"slug": "monstera-albo"}, {"slug": "zz-plant"}]).json()

    assert len(body["lines"]) == 15
    assert body["skipped"] == [{"slug": "monstera-albo", "reason": "cart_full"}]
    # zz-plant's default was already a line, so it was added to, not refused.
    assert next(l for l in body["lines"] if l["variant_id"] == zz)["quantity"] == 2


def test_a_merge_takes_at_most_thirty_entries(shop, asha):
    assert merge(shop.client, asha, [{"slug": "zz-plant"}] * 31).status_code == 422


def test_an_empty_merge_is_just_the_cart(shop, asha, db_session):
    body = merge(shop.client, asha, []).json()
    assert body["lines"] == [] and body["skipped"] == []
    assert db_session.scalars(select(Cart)).all() == []


def test_a_merge_goes_into_your_own_cart_only(shop, asha, make_customer):
    _, ravi = make_customer(email="ravi@example.com")
    merge(shop.client, asha, [{"slug": "zz-plant"}])
    assert shop.client.get(CART, headers=ravi).json()["lines"] == []


# ---------------------------------------------------------------- switched off


def test_with_accounts_off_there_is_no_cart(monkeypatch):
    monkeypatch.setattr(settings, "ACCOUNTS_ENABLED", False)
    with TestClient(create_app()) as client:
        assert client.get(CART).status_code == 404
        assert client.put(f"{CART}/items/1", json={"quantity": 1}).status_code == 404
        assert client.post(f"{CART}/merge", json={"items": []}).status_code == 404
        assert client.delete(CART).status_code == 404
        assert client.get("/api/v1/account/wishlist").status_code == 404
        # Nor may a browser send PUT across sites.
        preflight = client.options(
            "/api/v1/plants",
            headers={"Origin": settings.CORS_ORIGINS[0], "Access-Control-Request-Method": "PUT"},
        )
        assert "PUT" not in preflight.headers.get("access-control-allow-methods", "")


def test_with_accounts_on_a_browser_may_send_put(account_client):
    preflight = account_client.options(
        CART + "/items/1",
        headers={"Origin": settings.CORS_ORIGINS[0], "Access-Control-Request-Method": "PUT"},
    )
    assert preflight.status_code == 200
    assert "PUT" in preflight.headers["access-control-allow-methods"]
