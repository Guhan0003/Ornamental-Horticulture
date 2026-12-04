"""
Checkout and orders: the preview, placing an order and every refusal, the two
payment modes, the simulated payment, cancelling, the dashboard's moves, counts,
search and paging, unpaid orders that wait too long, emails, and what deleting
an account does to orders.
"""

import re
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select, update

from app.core.config import settings
from app.models.cart import CartItem
from app.models.order import Order, OrderEvent, Payment
from app.models.plant_variant import PlantVariant
from app.services.orders import emails as order_emails
from app.services.orders import numbering
from tests.test_variants import default_of, make_plant

ACCOUNT = "/api/v1/account"
PREVIEW = f"{ACCOUNT}/checkout/preview"
ORDERS = f"{ACCOUNT}/orders"
ADMIN = "/api/v1/orders"
ADDRESS = {
    "recipient_name": "Asha Raman",
    "recipient_phone": "98765 43210",
    "line1": "Flat 4B, Lotus Apartments",
    "line2": "12 Lake Road, T. Nagar",
    "landmark": "Opposite the temple",
    "city": "Chennai",
    "state": "Tamil Nadu",
    "pincode": "600017",
}
NUMBER = re.compile(r"^SW-\d{6}-\d{4}$")


@pytest.fixture(autouse=True)
def pay_on_confirmation(monkeypatch):
    """
    Checkout on, mode `none`, unless a test says otherwise, whatever the
    developer's .env says.
    """
    monkeypatch.setattr(settings, "CHECKOUT_ENABLED", True)
    monkeypatch.setattr(settings, "PAYMENT_PROVIDER", "none")
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")


@pytest.fixture
def simulated(monkeypatch):
    monkeypatch.setattr(settings, "PAYMENT_PROVIDER", "simulated")


class Sent:
    def __init__(self):
        self.emails = []
        self.fail = False

    def send(self, to, subject, text, html=None):
        if self.fail:
            raise RuntimeError("provider down")
        self.emails.append({"to": to, "subject": subject, "text": text, "html": html})


@pytest.fixture
def outbox(monkeypatch):
    sent = Sent()
    monkeypatch.setattr(order_emails, "get_email_sender", lambda: sent)
    return sent


@pytest.fixture
def shop(account_client, admin_headers, db_session):
    make_plant(account_client, admin_headers, slug="peace-lily", price_minor=39900, original_price_minor=49900)
    make_plant(account_client, admin_headers, slug="zz-plant", common_name="ZZ Plant", price_minor=29900)
    make_plant(account_client, admin_headers, slug="monstera-albo", common_name="Monstera Albo")

    class Shop:
        client = account_client
        admin = admin_headers
        db = db_session

        def size(self, slug):
            return default_of(db_session, slug).id

        def stock(self, slug, quantity, price=39900):
            response = account_client.put(
                f"/api/v1/plants/{slug}/variants",
                headers=admin_headers,
                json={"variants": [{"id": self.size(slug), "price_minor": price, "stock_quantity": quantity, "is_default": True}]},
            )
            assert response.status_code == 200, response.text

        def stock_of(self, slug):
            db_session.expire_all()
            return default_of(db_session, slug).stock_quantity

        def patch(self, slug, **fields):
            response = account_client.patch(f"/api/v1/plants/{slug}", headers=admin_headers, json=fields)
            assert response.status_code == 200, response.text

    return Shop()


@pytest.fixture
def customer(account_client, make_customer):
    """A customer ready to order: a name, a verified mobile and email, an address."""

    def make(email="asha@example.com", phone="+919876543210", **fields):
        user, headers = make_customer(email=email, phone_e164=phone, **fields)
        response = account_client.post(f"{ACCOUNT}/addresses", headers=headers, json=ADDRESS)
        assert response.status_code == 201, response.text
        user.address_id = response.json()["id"]
        return user, headers

    return make


def add(shop, headers, slug, quantity=1):
    response = shop.client.put(
        f"{ACCOUNT}/cart/items/{shop.size(slug)}", headers=headers, json={"quantity": quantity}
    )
    assert response.status_code == 200, response.text
    return response.json()


def body(user, total, key="0b5f6b1e-1d4e-4f43-9c1e-7f2a4c1d9e01", **extra):
    return {"address_id": user.address_id, "expected_total_minor": total, "idempotency_key": key, **extra}


def place(shop, user, headers, total, **extra):
    return shop.client.post(ORDERS, headers=headers, json=body(user, total, **extra))


def placed(shop, user, headers, slug="peace-lily", quantity=1, **extra):
    """Add a plant and order it. Returns the order."""
    cart = add(shop, headers, slug, quantity)
    response = place(shop, user, headers, cart["subtotal_minor"], **extra)
    assert response.status_code == 201, response.text
    return response.json()


def admin_move(shop, public_id, to, **extra):
    return shop.client.post(f"{ADMIN}/{public_id}/status", headers=shop.admin, json={"to": to, **extra})


def detail(error):
    return error.json()["detail"]


# ---------------------------------------------------------------- numbering


def test_numbers_follow_one_another_within_a_day(db_session):
    moment = datetime(2026, 12, 1, 6, 0, tzinfo=timezone.utc)
    assert numbering.allocate(db_session, moment) == "SW-261201-0001"
    assert numbering.allocate(db_session, moment) == "SW-261201-0002"
    assert numbering.allocate(db_session, moment + timedelta(hours=3)) == "SW-261201-0003"


def test_the_day_is_the_day_in_india(db_session):
    # 23:59 in India on 1 December is 18:29 UTC; a minute after midnight is 18:31.
    before = datetime(2026, 12, 1, 18, 29, tzinfo=timezone.utc)
    after = datetime(2026, 12, 1, 18, 31, tzinfo=timezone.utc)
    assert numbering.allocate(db_session, before) == "SW-261201-0001"
    assert numbering.allocate(db_session, after) == "SW-261202-0001"
    assert numbering.allocate(db_session, before) == "SW-261201-0002"
    assert numbering.allocate(db_session, after) == "SW-261202-0002"


def test_two_placements_take_consecutive_numbers(shop, customer):
    asha, asha_headers = customer()
    ravi, ravi_headers = customer(email="ravi@example.com", phone="+919812345678")

    first = placed(shop, asha, asha_headers)
    second = placed(shop, ravi, ravi_headers, slug="zz-plant", key="1c2d3e4f-0000-4000-8000-000000000002")

    today = numbering.ist_day(datetime.now(timezone.utc))
    assert first["number"] == f"SW-{today}-0001"
    assert second["number"] == f"SW-{today}-0002"
    assert first["public_id"] != second["public_id"]
    assert len(first["public_id"]) >= 20 and first["number"] not in first["public_id"]


# ---------------------------------------------------------------- the preview


def test_preview_lists_what_stands_in_the_way(account_client, make_customer):
    _, headers = make_customer(email="asha@example.com")

    response = account_client.post(PREVIEW, headers=headers, json={})

    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    data = response.json()
    assert data["blockers"] == ["phone_required", "address_required", "cart_empty"]
    assert data["ready"] is False
    assert data["lines"] == []
    assert (data["total_minor"], data["payment_mode"], data["address_id"]) == (0, "none", None)


def test_preview_without_a_name_says_so(account_client, make_customer):
    _, headers = make_customer(email="asha@example.com", name="")
    assert account_client.post(PREVIEW, headers=headers).json()["blockers"][0] == "name_required"


def test_preview_of_a_ready_cart(shop, customer):
    asha, headers = customer()
    add(shop, headers, "peace-lily", 2)
    add(shop, headers, "zz-plant")

    data = shop.client.post(PREVIEW, headers=headers, json={}).json()

    assert data["ready"] is True and data["blockers"] == []
    assert data["address_id"] == asha.address_id
    assert (data["item_count"], data["subtotal_minor"], data["delivery_fee_minor"], data["total_minor"], data["currency"]) == (
        3, 2 * 39900 + 29900, 0, 2 * 39900 + 29900, "INR",
    )
    lily = data["lines"][0]
    assert lily == {
        "variant_id": shop.size("peace-lily"),
        "plant_slug": "peace-lily",
        "plant_name": "Peace Lily",
        "variant_label": "",
        "image_url": lily["image_url"],
        "unit_price_minor": 39900,
        "original_price_minor": 49900,
        "quantity": 2,
        "line_total_minor": 79800,
        "problem": None,
    }
    assert lily["image_url"].endswith("a.webp")


def test_preview_flags_lines_that_cannot_be_ordered(shop, customer):
    _, headers = customer()
    add(shop, headers, "monstera-albo")
    add(shop, headers, "zz-plant")
    shop.patch("zz-plant", availability="sold_out")

    data = shop.client.post(PREVIEW, headers=headers).json()

    assert data["blockers"] == ["cart_problems"]
    assert [line["problem"]["code"] for line in data["lines"]] == ["price_on_request", "sold_out"]
    assert data["total_minor"] == 0


def test_preview_with_someone_elses_address_is_not_found(shop, customer):
    _, asha_headers = customer()
    ravi, _ = customer(email="ravi@example.com", phone="+919812345678")

    response = shop.client.post(PREVIEW, headers=asha_headers, json={"address_id": ravi.address_id})

    assert response.status_code == 404


def test_checkout_needs_a_signed_in_customer(account_client, admin_headers):
    for headers in ({}, admin_headers):
        assert account_client.post(PREVIEW, headers=headers).status_code == 401
        assert account_client.get(ORDERS, headers=headers).status_code == 401
        assert account_client.post(ORDERS, headers=headers, json={}).status_code == 401


# ---------------------------------------------------------------- placing


def test_placing_an_order_with_payment_on_confirmation(shop, customer, db_session):
    asha, headers = customer()
    add(shop, headers, "peace-lily", 2)
    cart = add(shop, headers, "zz-plant")

    response = place(shop, asha, headers, cart["subtotal_minor"], note="  Please ring before coming.  ")

    assert response.status_code == 201, response.text
    assert response.headers["cache-control"] == "private, no-store"
    order = response.json()
    assert NUMBER.match(order["number"])
    assert (order["status"], order["payment_status"], order["payment_provider"], order["channel"]) == (
        "placed", "due", "none", "web",
    )
    assert (order["item_count"], order["subtotal_minor"], order["delivery_fee_minor"], order["total_minor"]) == (
        3, 109700, 0, 109700,
    )
    assert (order["contact_name"], order["contact_phone"], order["contact_email"]) == (
        "Asha", "+919876543210", "asha@example.com",
    )
    assert (order["recipient_name"], order["recipient_phone"], order["line1"], order["city"], order["state"], order["pincode"]) == (
        "Asha Raman", "+919876543210", "Flat 4B, Lotus Apartments", "Chennai", "Tamil Nadu", "600017",
    )
    assert order["customer_note"] == "Please ring before coming."
    assert [(i["plant_slug"], i["quantity"], i["unit_price_minor"], i["line_total_minor"]) for i in order["items"]] == [
        ("peace-lily", 2, 39900, 79800), ("zz-plant", 1, 29900, 29900),
    ]
    assert order["items"][0]["original_price_minor"] == 49900
    assert [(e["status"], e["payment_status"], e["note"]) for e in order["events"]] == [
        ("placed", "due", "Order placed."),
    ]
    assert (order["can_cancel"], order["can_pay"], order["pay_by"]) == (True, False, None)
    assert order["placed_at"]
    for hidden in ("id", "user_id", "idempotency_key"):
        assert hidden not in order

    # The cart is emptied.
    assert shop.client.get(f"{ACCOUNT}/cart", headers=headers).json()["lines"] == []
    assert db_session.scalar(select(func.count()).select_from(CartItem)) == 0


def test_the_same_attempt_twice_is_one_order(shop, customer, db_session):
    asha, headers = customer()
    cart = add(shop, headers, "peace-lily")

    first = place(shop, asha, headers, cart["subtotal_minor"])
    again = place(shop, asha, headers, cart["subtotal_minor"])

    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json()["public_id"] == first.json()["public_id"]
    assert db_session.scalar(select(func.count()).select_from(Order)) == 1


def test_another_attempt_with_an_empty_cart_is_refused(shop, customer):
    asha, headers = customer()
    placed(shop, asha, headers)

    response = place(shop, asha, headers, 39900, key="another-attempt-0002")

    assert response.status_code == 409
    assert detail(response)["code"] == "cart_empty"


def test_an_order_needs_a_verified_mobile(shop, make_customer, account_client):
    user, headers = make_customer(email="asha@example.com")
    add(shop, headers, "peace-lily")

    response = account_client.post(
        ORDERS, headers=headers,
        json={"address_id": 1, "expected_total_minor": 39900, "idempotency_key": "attempt-000001"},
    )

    assert response.status_code == 409
    assert detail(response)["code"] == "phone_required"


def test_an_order_needs_a_name(shop, customer):
    asha, headers = customer(name="")
    cart = add(shop, headers, "peace-lily")

    response = place(shop, asha, headers, cart["subtotal_minor"])

    assert response.status_code == 409
    assert detail(response)["code"] == "not_ready_to_order"


def test_an_order_to_someone_elses_address_is_not_found(shop, customer):
    asha, headers = customer()
    ravi, _ = customer(email="ravi@example.com", phone="+919812345678")
    cart = add(shop, headers, "peace-lily")

    response = shop.client.post(
        ORDERS, headers=headers, json={**body(asha, cart["subtotal_minor"]), "address_id": ravi.address_id}
    )

    assert response.status_code == 404


def test_an_order_to_a_deleted_address_is_not_found(shop, customer):
    asha, headers = customer()
    cart = add(shop, headers, "peace-lily")
    shop.client.delete(f"{ACCOUNT}/addresses/{asha.address_id}", headers=headers)
    shop.client.post(f"{ACCOUNT}/addresses", headers=headers, json=ADDRESS)

    assert place(shop, asha, headers, cart["subtotal_minor"]).status_code == 404


def test_an_empty_cart_is_refused(shop, customer):
    asha, headers = customer()
    response = place(shop, asha, headers, 0)
    assert response.status_code == 409
    assert detail(response) == {"code": "cart_empty", "message": "Your cart is empty."}


@pytest.mark.parametrize(
    "spoil, code",
    [
        (lambda shop: shop.patch("peace-lily", availability="sold_out"), "sold_out"),
        (lambda shop: shop.patch("peace-lily", price_minor=None, original_price_minor=None), "price_on_request"),
        (lambda shop: shop.stock("peace-lily", 1), "limited_stock"),
    ],
    ids=["sold_out", "price_on_request", "limited_stock"],
)
def test_a_line_with_a_problem_is_refused_with_the_line(shop, customer, spoil, code):
    asha, headers = customer()
    cart = add(shop, headers, "peace-lily", 2)
    add(shop, headers, "zz-plant")
    spoil(shop)

    response = place(shop, asha, headers, cart["subtotal_minor"])

    assert response.status_code == 409
    refusal = detail(response)
    assert refusal["code"] == "cart_problems"
    assert [(line["plant_slug"], line["problem"]["code"]) for line in refusal["lines"]] == [("peace-lily", code)]
    assert refusal["preview"]["blockers"] == ["cart_problems"]


def test_a_changed_price_is_refused_with_the_new_totals(shop, customer, db_session):
    asha, headers = customer()
    cart = add(shop, headers, "zz-plant", 2)
    shop.patch("zz-plant", price_minor=31900)

    response = place(shop, asha, headers, cart["subtotal_minor"])

    assert response.status_code == 409
    refusal = detail(response)
    assert refusal["code"] == "price_changed"
    assert refusal["preview"]["total_minor"] == 63800
    assert db_session.scalar(select(func.count()).select_from(Order)) == 0

    # Confirming the new total places it.
    assert place(shop, asha, headers, 63800).status_code == 201


def test_an_order_keeps_the_price_it_was_placed_at(shop, customer):
    asha, headers = customer()
    order = placed(shop, asha, headers, "zz-plant")
    shop.patch("zz-plant", price_minor=45000, common_name="ZZ Raven")

    again = shop.client.get(f"{ORDERS}/{order['public_id']}", headers=headers).json()

    assert (again["items"][0]["plant_name"], again["items"][0]["unit_price_minor"], again["total_minor"]) == (
        "ZZ Plant", 29900, 29900,
    )


def test_an_order_keeps_the_address_it_was_placed_with(shop, customer):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    shop.client.patch(f"{ACCOUNT}/addresses/{asha.address_id}", headers=headers, json={"line1": "New house"})

    again = shop.client.get(f"{ORDERS}/{order['public_id']}", headers=headers).json()

    assert again["line1"] == "Flat 4B, Lotus Apartments"


def test_counted_stock_is_taken_and_given_back_on_cancel(shop, customer, db_session):
    asha, headers = customer()
    shop.stock("peace-lily", 3)

    order = placed(shop, asha, headers, quantity=2)
    assert shop.stock_of("peace-lily") == 1

    response = shop.client.post(f"{ORDERS}/{order['public_id']}/cancel", headers=headers, json={"reason": "Changed my mind"})
    assert response.status_code == 200, response.text
    assert shop.stock_of("peace-lily") == 3


def test_the_last_one_is_sold_out_after_an_order(shop, customer):
    asha, headers = customer()
    shop.stock("peace-lily", 1)
    placed(shop, asha, headers)

    assert shop.stock_of("peace-lily") == 0
    ravi, ravi_headers = customer(email="ravi@example.com", phone="+919812345678")
    response = shop.client.put(
        f"{ACCOUNT}/cart/items/{shop.size('peace-lily')}", headers=ravi_headers, json={"quantity": 1}
    )
    assert response.status_code == 409


def test_uncounted_stock_is_left_alone(shop, customer):
    asha, headers = customer()
    placed(shop, asha, headers)
    assert shop.stock_of("peace-lily") is None


def test_stock_is_taken_only_when_there_is_enough(shop, db_session):
    from app.services.orders import stock

    shop.stock("peace-lily", 1)
    variant_id = shop.size("peace-lily")
    assert stock.take(db_session, variant_id, 2) is False
    assert stock.take(db_session, variant_id, 1) is True
    assert stock.take(db_session, variant_id, 1) is False
    assert stock.take(db_session, shop.size("zz-plant"), 1) is False  # not counted


def test_a_bad_idempotency_key_is_refused(shop, customer):
    asha, headers = customer()
    add(shop, headers, "peace-lily")
    for key in ("short", "has spaces in it", "x" * 65):
        assert place(shop, asha, headers, 39900, key=key).status_code == 422


# ---------------------------------------------------------------- the customer's orders


def test_a_customer_lists_their_orders_newest_first(shop, customer):
    asha, headers = customer()
    first = placed(shop, asha, headers, "peace-lily", 2, key="attempt-00000001")
    add(shop, headers, "peace-lily")
    second = placed(shop, asha, headers, "zz-plant", key="attempt-00000002")

    response = shop.client.get(ORDERS, headers=headers)

    assert response.status_code == 200
    data = response.json()
    assert [row["number"] for row in data["items"]] == [second["number"], first["number"]]
    newest = data["items"][0]
    assert newest == {
        "public_id": second["public_id"],
        "number": second["number"],
        "status": "placed",
        "payment_status": "due",
        "placed_at": newest["placed_at"],
        "item_count": 2,
        "total_minor": 39900 + 29900,
        "currency": "INR",
        "first_item_name": "Peace Lily",
        "first_item_image_url": newest["first_item_image_url"],
        "more_count": 1,
        "can_pay": False,
    }
    assert data["next_cursor"] is None


def test_a_customers_list_pages_with_a_cursor(shop, customer):
    asha, headers = customer()
    numbers = [placed(shop, asha, headers, key=f"attempt-0000000{i}")["number"] for i in range(3)]

    page = shop.client.get(ORDERS, headers=headers, params={"limit": 2}).json()
    rest = shop.client.get(ORDERS, headers=headers, params={"limit": 2, "cursor": page["next_cursor"]}).json()

    assert [row["number"] for row in page["items"] + rest["items"]] == numbers[::-1]
    assert rest["next_cursor"] is None
    assert shop.client.get(ORDERS, headers=headers, params={"cursor": "!!nonsense"}).status_code == 422


def test_nobody_sees_anyone_elses_order(shop, customer):
    asha, asha_headers = customer()
    _, ravi_headers = customer(email="ravi@example.com", phone="+919812345678")
    order = placed(shop, asha, asha_headers)
    url = f"{ORDERS}/{order['public_id']}"

    assert shop.client.get(url, headers=ravi_headers).status_code == 404
    assert shop.client.post(f"{url}/cancel", headers=ravi_headers).status_code == 404
    assert shop.client.post(f"{url}/pay", headers=ravi_headers).status_code == 404
    assert shop.client.get(ORDERS, headers=ravi_headers).json()["items"] == []
    assert shop.client.get(url, headers=asha_headers).status_code == 200


# ---------------------------------------------------------------- paying


def test_payment_is_off_when_orders_are_paid_on_confirmation(shop, customer):
    asha, headers = customer()
    order = placed(shop, asha, headers)

    response = shop.client.post(f"{ORDERS}/{order['public_id']}/pay", headers=headers)
    assert response.status_code == 409
    assert detail(response)["code"] == "payments_off"

    simulate = shop.client.post(
        f"{ORDERS}/{order['public_id']}/pay/simulate", headers=headers,
        json={"payment_id": "sim_order_x", "outcome": "success"},
    )
    assert simulate.status_code == 404


def test_a_simulated_order_waits_for_its_payment(shop, customer, simulated, outbox):
    asha, headers = customer()
    order = placed(shop, asha, headers)

    assert (order["status"], order["payment_status"], order["payment_provider"]) == (
        "awaiting_payment", "pending", "simulated",
    )
    assert (order["can_pay"], order["can_cancel"]) == (True, True)
    assert order["pay_by"]
    assert outbox.emails == []  # not until it is paid


def test_a_simulated_payment_that_succeeds(shop, customer, simulated, db_session, outbox):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    url = f"{ORDERS}/{order['public_id']}"

    started = shop.client.post(f"{url}/pay", headers=headers)
    assert started.status_code == 200, started.text
    payment = started.json()
    assert payment["mode"] == "simulated"
    assert re.fullmatch(r"sw[0-9a-f]{20}", payment["payment_id"])
    assert (payment["amount_minor"], payment["currency"]) == (39900, "INR")
    # Opening the page again hands back the same attempt.
    assert shop.client.post(f"{url}/pay", headers=headers).json()["payment_id"] == payment["payment_id"]

    response = shop.client.post(
        f"{url}/pay/simulate", headers=headers, json={"payment_id": payment["payment_id"], "outcome": "success"}
    )

    assert response.status_code == 200, response.text
    paid = response.json()
    assert (paid["status"], paid["payment_status"], paid["can_pay"], paid["can_cancel"]) == (
        "placed", "paid", False, False,
    )
    assert paid["paid_at"]
    assert [(e["status"], e["payment_status"]) for e in paid["events"]] == [
        ("awaiting_payment", "pending"), ("placed", "paid"),
    ]
    [row] = db_session.scalars(select(Payment)).all()
    assert (row.status, row.provider, row.provider_payment_id.startswith("sim_pay_")) == ("succeeded", "simulated", True)
    assert [email["subject"] for email in outbox.emails] == [f"Order received: {order['number']}"]

    # The same tap again changes nothing.
    again = shop.client.post(
        f"{url}/pay/simulate", headers=headers, json={"payment_id": payment["payment_id"], "outcome": "success"}
    )
    assert again.status_code == 200 and again.json()["payment_status"] == "paid"
    assert len(outbox.emails) == 1
    # And there is nothing left to pay.
    assert detail(shop.client.post(f"{url}/pay", headers=headers))["code"] == "nothing_to_pay"


def test_a_failed_simulated_payment_may_be_tried_again(shop, customer, simulated, db_session):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    url = f"{ORDERS}/{order['public_id']}"
    first = shop.client.post(f"{url}/pay", headers=headers).json()["payment_id"]

    failed = shop.client.post(f"{url}/pay/simulate", headers=headers, json={"payment_id": first, "outcome": "failure"}).json()

    assert (failed["status"], failed["payment_status"], failed["can_pay"]) == ("awaiting_payment", "failed", True)
    closed = shop.client.post(f"{url}/pay/simulate", headers=headers, json={"payment_id": first, "outcome": "success"})
    assert closed.status_code == 409 and detail(closed)["code"] == "payment_closed"

    second = shop.client.post(f"{url}/pay", headers=headers).json()["payment_id"]
    assert second != first
    assert shop.client.get(url, headers=headers).json()["payment_status"] == "pending"

    paid = shop.client.post(f"{url}/pay/simulate", headers=headers, json={"payment_id": second, "outcome": "success"}).json()
    assert (paid["status"], paid["payment_status"]) == ("placed", "paid")
    assert [p.status for p in db_session.scalars(select(Payment).order_by(Payment.id))] == ["failed", "succeeded"]


def test_a_simulated_payment_must_be_this_orders(shop, customer, simulated):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    url = f"{ORDERS}/{order['public_id']}"
    shop.client.post(f"{url}/pay", headers=headers)

    response = shop.client.post(f"{url}/pay/simulate", headers=headers, json={"payment_id": "sim_order_forged", "outcome": "success"})

    assert response.status_code == 404
    bad = shop.client.post(f"{url}/pay/simulate", headers=headers, json={"payment_id": "x", "outcome": "maybe"})
    assert bad.status_code == 422


def test_an_unpaid_order_is_cancelled_after_thirty_minutes(shop, customer, simulated, db_session):
    asha, headers = customer()
    shop.stock("peace-lily", 2)
    order = placed(shop, asha, headers)
    assert shop.stock_of("peace-lily") == 1

    db_session.execute(
        update(Order).values(placed_at=datetime.now(timezone.utc) - timedelta(minutes=31))
    )
    db_session.commit()

    seen = shop.client.get(f"{ORDERS}/{order['public_id']}", headers=headers).json()

    assert (seen["status"], seen["cancelled_by"], seen["can_pay"]) == ("cancelled", "system", False)
    assert "30 minutes" in seen["cancel_reason"]
    assert shop.stock_of("peace-lily") == 2
    paying = shop.client.post(f"{ORDERS}/{order['public_id']}/pay", headers=headers)
    assert detail(paying)["code"] == "nothing_to_pay"


def test_an_order_within_its_thirty_minutes_waits(shop, customer, simulated, db_session):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    db_session.execute(update(Order).values(placed_at=datetime.now(timezone.utc) - timedelta(minutes=29)))
    db_session.commit()

    assert shop.client.get(f"{ORDERS}/{order['public_id']}", headers=headers).json()["status"] == "awaiting_payment"


# ---------------------------------------------------------------- the customer cancelling


def test_a_customer_cancels_a_placed_order(shop, customer):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    url = f"{ORDERS}/{order['public_id']}/cancel"

    response = shop.client.post(url, headers=headers, json={"reason": "Ordered the wrong one"})

    assert response.status_code == 200
    data = response.json()
    assert (data["status"], data["cancelled_by"], data["cancel_reason"], data["can_cancel"]) == (
        "cancelled", "customer", "Ordered the wrong one", False,
    )
    assert data["cancelled_at"]
    again = shop.client.post(url, headers=headers)
    assert again.status_code == 409 and detail(again)["code"] == "cannot_cancel"


def test_a_customer_cancels_without_a_reason(shop, customer):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    response = shop.client.post(f"{ORDERS}/{order['public_id']}/cancel", headers=headers)
    assert response.status_code == 200 and response.json()["status"] == "cancelled"


def test_a_customer_cancels_a_confirmed_order_but_not_a_packed_one(shop, customer):
    asha, headers = customer()
    first = placed(shop, asha, headers, key="attempt-00000001")
    second = placed(shop, asha, headers, key="attempt-00000002")
    admin_move(shop, first["public_id"], "confirmed")
    admin_move(shop, second["public_id"], "packed")

    assert shop.client.post(f"{ORDERS}/{first['public_id']}/cancel", headers=headers).status_code == 200
    refused = shop.client.post(f"{ORDERS}/{second['public_id']}/cancel", headers=headers)
    assert refused.status_code == 409 and detail(refused)["code"] == "cannot_cancel"
    assert shop.client.get(f"{ORDERS}/{second['public_id']}", headers=headers).json()["can_cancel"] is False


def test_a_customer_cannot_cancel_a_paid_order(shop, customer, simulated):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    url = f"{ORDERS}/{order['public_id']}"
    payment = shop.client.post(f"{url}/pay", headers=headers).json()["payment_id"]
    shop.client.post(f"{url}/pay/simulate", headers=headers, json={"payment_id": payment, "outcome": "success"})

    refused = shop.client.post(f"{url}/cancel", headers=headers)

    assert refused.status_code == 409 and detail(refused)["code"] == "cannot_cancel"


def test_a_customer_cancels_while_awaiting_payment(shop, customer, simulated, db_session):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    url = f"{ORDERS}/{order['public_id']}"
    shop.client.post(f"{url}/pay", headers=headers)

    assert shop.client.post(f"{url}/cancel", headers=headers).json()["status"] == "cancelled"
    assert [p.status for p in db_session.scalars(select(Payment))] == ["failed"]


# ---------------------------------------------------------------- the dashboard


def test_the_dashboard_needs_the_admin(shop, customer):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    for who in ({}, headers):
        assert shop.client.get(ADMIN, headers=who).status_code == 401
        assert shop.client.get(f"{ADMIN}/summary", headers=who).status_code == 401
        assert shop.client.get(f"{ADMIN}/{order['public_id']}", headers=who).status_code == 401
        assert shop.client.post(f"{ADMIN}/{order['public_id']}/status", headers=who, json={"to": "confirmed"}).status_code == 401
        assert shop.client.post(f"{ADMIN}/{order['public_id']}/payment", headers=who, json={"status": "paid"}).status_code == 401


def test_the_dashboard_reads_everything(shop, customer, simulated):
    asha, headers = customer()
    order = placed(shop, asha, headers, note="Gift wrap please")
    shop.client.post(f"{ORDERS}/{order['public_id']}/pay", headers=headers)

    response = shop.client.get(f"{ADMIN}/{order['public_id']}", headers=shop.admin)

    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    data = response.json()
    assert (data["contact_phone"], data["line1"], data["customer_note"], data["account_deleted"]) == (
        "+919876543210", "Flat 4B, Lotus Apartments", "Gift wrap please", False,
    )
    assert data["events"][0]["actor"] == "customer" and data["events"][0]["from_status"] is None
    assert [(p["provider"], p["status"]) for p in data["payments"]] == [("simulated", "created")]
    assert (data["next_status"], data["can_cancel"], data["can_mark_paid"]) == (None, True, False)
    assert shop.client.get(f"{ADMIN}/nope", headers=shop.admin).status_code == 404


def test_the_shop_moves_an_order_along(shop, customer):
    asha, headers = customer()
    order = placed(shop, asha, headers)

    for step, stamp in [("confirmed", "confirmed_at"), ("packed", "packed_at"), ("shipped", "shipped_at"), ("delivered", "delivered_at")]:
        response = admin_move(shop, order["public_id"], step, note="Note for the shop")
        assert response.status_code == 200, response.text
        assert response.json()["status"] == step and response.json()[stamp]

    data = shop.client.get(f"{ADMIN}/{order['public_id']}", headers=shop.admin).json()
    assert [(e["from_status"], e["to_status"], e["actor"]) for e in data["events"]] == [
        (None, "placed", "customer"), ("placed", "confirmed", "admin"), ("confirmed", "packed", "admin"),
        ("packed", "shipped", "admin"), ("shipped", "delivered", "admin"),
    ]
    assert (data["next_status"], data["can_cancel"]) == (None, False)

    # The customer sees Ordered, then nothing until it leaves the nursery (the
    # shop's own Noted and At nursery are folded into "placed"), and never the
    # shop's own notes.
    mine = shop.client.get(f"{ORDERS}/{order['public_id']}", headers=headers).json()
    assert [e["status"] for e in mine["events"]] == ["placed", "shipped", "delivered"]
    assert all(e["note"] == "" for e in mine["events"][1:])


def test_a_skipped_step_is_stamped_too(shop, customer):
    asha, headers = customer()
    order = placed(shop, asha, headers)

    data = admin_move(shop, order["public_id"], "shipped").json()

    assert data["confirmed_at"] and data["packed_at"] and data["shipped_at"]
    assert data["next_status"] == "delivered"


@pytest.mark.parametrize(
    "before, to",
    [
        ([], "placed"),
        (["packed"], "placed"),  # back two steps at once
        (["delivered"], "packed"),
        (["delivered"], "cancelled"),
        (["confirmed"], "awaiting_payment"),  # only the payment moves it there
    ],
)
def test_the_shop_goes_back_one_step_at_most_and_never_before_paid(shop, customer, before, to):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    for step in before:
        assert admin_move(shop, order["public_id"], step).status_code == 200

    response = admin_move(shop, order["public_id"], to, reason="Because")

    assert response.status_code == 409
    assert detail(response)["code"] == "bad_transition"


def test_the_shop_cannot_place_an_unpaid_order(shop, customer, simulated):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    response = admin_move(shop, order["public_id"], "placed")
    assert response.status_code == 409 and detail(response)["code"] == "bad_transition"


def test_an_unknown_status_is_refused(shop, customer):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    assert admin_move(shop, order["public_id"], "lost").status_code == 422


def test_the_shop_cancels_with_a_reason(shop, customer):
    asha, headers = customer()
    shop.stock("peace-lily", 2)
    order = placed(shop, asha, headers)
    admin_move(shop, order["public_id"], "packed")

    refused = admin_move(shop, order["public_id"], "cancelled")
    assert refused.status_code == 422 and detail(refused)["code"] == "reason_required"

    response = admin_move(shop, order["public_id"], "cancelled", reason="Damaged while packing")
    assert response.status_code == 200
    data = response.json()
    assert (data["status"], data["cancelled_by"], data["cancel_reason"]) == ("cancelled", "admin", "Damaged while packing")
    assert shop.stock_of("peace-lily") == 2
    # The customer sees why.
    assert shop.client.get(f"{ORDERS}/{order['public_id']}", headers=headers).json()["cancel_reason"] == "Damaged while packing"


def test_a_shipped_order_cancelled_gives_no_stock_back(shop, customer):
    asha, headers = customer()
    shop.stock("peace-lily", 2)
    order = placed(shop, asha, headers)
    admin_move(shop, order["public_id"], "shipped")

    assert admin_move(shop, order["public_id"], "cancelled", note="Lost by the courier").status_code == 200
    assert shop.stock_of("peace-lily") == 1


def test_cancelling_a_paid_order_leaves_a_refund_due(shop, customer):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    shop.client.post(f"{ADMIN}/{order['public_id']}/payment", headers=shop.admin, json={"status": "paid"})

    data = admin_move(shop, order["public_id"], "cancelled", reason="Out of stock").json()

    assert (data["status"], data["payment_status"]) == ("cancelled", "paid")
    assert data["events"][-1]["note"] == "Refund due. Out of stock"


def test_the_shop_marks_a_due_order_paid(shop, customer, db_session):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    url = f"{ADMIN}/{order['public_id']}/payment"

    response = shop.client.post(url, headers=shop.admin, json={"status": "paid", "note": "UPI received"})

    assert response.status_code == 200, response.text
    data = response.json()
    assert (data["payment_status"], data["status"], data["can_mark_paid"]) == ("paid", "placed", False)
    assert data["paid_at"]
    assert [(p["provider"], p["status"], p["amount_minor"]) for p in data["payments"]] == [("manual", "succeeded", 39900)]
    assert (data["events"][-1]["actor"], data["events"][-1]["note"], data["events"][-1]["payment_status"]) == (
        "admin", "UPI received", "paid",
    )
    again = shop.client.post(url, headers=shop.admin, json={"status": "paid"})
    assert again.status_code == 409 and detail(again)["code"] == "not_due"
    assert shop.client.post(url, headers=shop.admin, json={"status": "refunded"}).status_code == 422


def test_an_order_awaiting_payment_cannot_be_marked_paid_by_hand(shop, customer, simulated):
    asha, headers = customer()
    order = placed(shop, asha, headers)
    response = shop.client.post(f"{ADMIN}/{order['public_id']}/payment", headers=shop.admin, json={"status": "paid"})
    assert response.status_code == 409 and detail(response)["code"] == "not_due"


def test_the_summary_counts_each_status(shop, customer):
    asha, headers = customer()
    orders = [placed(shop, asha, headers, key=f"attempt-0000000{i}") for i in range(4)]
    admin_move(shop, orders[0]["public_id"], "confirmed")
    admin_move(shop, orders[1]["public_id"], "cancelled", reason="Duplicate")
    shop.client.post(f"{ADMIN}/{orders[2]['public_id']}/payment", headers=shop.admin, json={"status": "paid"})

    response = shop.client.get(f"{ADMIN}/summary", headers=shop.admin)

    assert response.status_code == 200
    assert response.json() == {
        "counts": {
            "awaiting_payment": 0, "placed": 2, "confirmed": 1, "packed": 0,
            "shipped": 0, "delivered": 0, "cancelled": 1,
        },
        "total": 4,
        "payment_due": 2,
        # Unseen is placed and not yet Noted: marking one paid doesn't note it.
        "unseen": 2,
        "awaiting_today": 0,
    }


def test_the_dashboard_lists_filters_searches_and_pages(shop, customer):
    asha, asha_headers = customer()
    ravi, ravi_headers = customer(email="ravi@example.com", phone="+919812345678", name="Ravi Kumar")
    a1 = placed(shop, asha, asha_headers, key="attempt-00000001")
    r1 = placed(shop, ravi, ravi_headers, "zz-plant", key="attempt-00000002")
    a2 = placed(shop, asha, asha_headers, key="attempt-00000003")
    admin_move(shop, r1["public_id"], "confirmed")

    def numbers(**params):
        response = shop.client.get(ADMIN, headers=shop.admin, params=params)
        assert response.status_code == 200, response.text
        return [row["number"] for row in response.json()["items"]]

    assert numbers() == [a2["number"], r1["number"], a1["number"]]
    assert numbers(status="placed") == [a2["number"], a1["number"]]
    assert numbers(status="confirmed") == [r1["number"]]
    assert numbers(q="ravi") == [r1["number"]]
    assert numbers(q="98123 45678") == [r1["number"]]
    assert numbers(q=r1["number"].lower()) == [r1["number"]]
    assert numbers(q=a1["number"][-4:]) == [a1["number"]]
    assert numbers(q="nobody") == []
    assert numbers(q="100%") == []
    # ...and by a plant in it, the email, the number without its dashes, or its id.
    assert numbers(q="zz pl") == [r1["number"]]
    assert numbers(q="PEACE") == [a2["number"], a1["number"]]
    assert numbers(q="ravi@example") == [r1["number"]]
    assert numbers(q=r1["number"].replace("-", " ")) == [r1["number"]]
    assert numbers(q=r1["number"].replace("SW-", "").replace("-", "")) == [r1["number"]]
    assert numbers(q=r1["public_id"]) == [r1["number"]]

    row = shop.client.get(ADMIN, headers=shop.admin, params={"q": "ravi"}).json()["items"][0]
    assert (row["contact_name"], row["contact_phone"], row["city"], row["total_minor"], row["item_count"], row["status"]) == (
        "Ravi Kumar", "+919812345678", "Chennai", 29900, 1, "confirmed",
    )

    page = shop.client.get(ADMIN, headers=shop.admin, params={"limit": 2}).json()
    rest = shop.client.get(ADMIN, headers=shop.admin, params={"limit": 2, "cursor": page["next_cursor"]}).json()
    assert [r["number"] for r in page["items"] + rest["items"]] == [a2["number"], r1["number"], a1["number"]]
    assert rest["next_cursor"] is None
    assert shop.client.get(ADMIN, headers=shop.admin, params={"status": "lost"}).status_code == 422


def test_the_dashboard_cancels_stale_unpaid_orders_too(shop, customer, simulated, db_session):
    asha, headers = customer()
    placed(shop, asha, headers)
    db_session.execute(update(Order).values(placed_at=datetime.now(timezone.utc) - timedelta(hours=2)))
    db_session.commit()

    counts = shop.client.get(f"{ADMIN}/summary", headers=shop.admin).json()["counts"]

    assert (counts["awaiting_payment"], counts["cancelled"]) == (0, 1)
    [event] = db_session.scalars(select(OrderEvent).where(OrderEvent.to_status == "cancelled")).all()
    assert event.actor == "system"


# ---------------------------------------------------------------- the email


def test_order_received_is_emailed_to_a_verified_email(shop, customer, outbox):
    asha, headers = customer()
    order = placed(shop, asha, headers, quantity=2)

    [email] = outbox.emails
    assert email["to"] == "asha@example.com"
    assert email["subject"] == f"Order received: {order['number']}"
    assert "2 x Peace Lily: ₹798" in email["text"]
    assert "Total: ₹798" in email["text"]
    assert "Flat 4B, Lotus Apartments" in email["text"]
    assert f"/orders/{order['public_id']}" in email["text"]
    assert "<script" not in email["html"].lower() and order["number"] in email["html"]


def test_no_email_without_a_verified_one(shop, customer, outbox, make_customer, account_client):
    asha, headers = customer(email=None)
    placed(shop, asha, headers)
    assert outbox.emails == []

    ravi, ravi_headers = customer(email="ravi@example.com", phone="+919812345678", email_verified_at=None)
    placed(shop, ravi, ravi_headers, key="attempt-00000002")
    assert outbox.emails == []


def test_an_email_that_fails_never_fails_the_order(shop, customer, outbox, caplog):
    outbox.fail = True
    asha, headers = customer()

    order = placed(shop, asha, headers)

    assert order["status"] == "placed"
    assert "Order received" in caplog.text


def test_rupees_are_written_the_indian_way():
    assert order_emails.rupees(39900) == "₹399"
    assert order_emails.rupees(39950) == "₹399.50"
    assert order_emails.rupees(12345600) == "₹1,23,456"
    assert order_emails.rupees(1234567800) == "₹1,23,45,678"
    assert order_emails.rupees(0) == "₹0"


def test_the_order_email_escapes_what_it_is_given(shop, customer, outbox, db_session):
    asha, headers = customer(name="<b>Asha</b>")
    placed(shop, asha, headers)
    [email] = outbox.emails
    assert "<b>Asha</b>" not in email["html"]
    assert "&lt;b&gt;Asha&lt;/b&gt;" in email["html"]


# ---------------------------------------------------------------- the account going


def test_an_order_on_its_way_stops_the_account_being_deleted(shop, customer, db_session):
    asha, headers = customer()
    order = placed(shop, asha, headers)

    response = shop.client.request("DELETE", f"{ACCOUNT}/me", headers=headers, json={"confirm": "DELETE"})

    assert response.status_code == 409
    assert detail(response)["code"] == "orders_in_progress"
    assert detail(response)["orders"] == [order["number"]]
    db_session.refresh(asha)
    assert asha.status == "active"


def test_deleting_an_account_keeps_its_orders_for_the_books(shop, customer, db_session):
    asha, headers = customer()
    delivered = placed(shop, asha, headers, quantity=2, note="Leave it with the guard")
    admin_move(shop, delivered["public_id"], "delivered")
    cancelled = placed(shop, asha, headers, key="attempt-00000002")
    shop.client.post(f"{ORDERS}/{cancelled['public_id']}/cancel", headers=headers)

    response = shop.client.request("DELETE", f"{ACCOUNT}/me", headers=headers, json={"confirm": "DELETE"})
    assert response.status_code == 204

    db_session.expire_all()
    orders = db_session.scalars(select(Order).order_by(Order.id)).all()
    assert len(orders) == 2
    kept = orders[0]
    assert kept.user_id is None
    # What tax records need stays: the name, city, state, pincode and totals.
    assert (kept.contact_name, kept.recipient_name, kept.city, kept.state, kept.pincode) == (
        "Asha", "Asha Raman", "Chennai", "Tamil Nadu", "600017",
    )
    assert (kept.total_minor, kept.subtotal_minor, kept.item_count, kept.number) == (
        79800, 79800, 2, delivered["number"],
    )
    # Everything else that named them goes.
    assert (kept.contact_phone, kept.contact_email, kept.recipient_phone) == ("", None, "")
    assert (kept.line1, kept.line2, kept.landmark, kept.district, kept.latitude, kept.longitude, kept.customer_note) == (
        "", "", "", "", None, None, "",
    )
    # The dashboard still shows it.
    data = shop.client.get(f"{ADMIN}/{delivered['public_id']}", headers=shop.admin).json()
    assert data["account_deleted"] is True and len(data["items"]) == 1


def test_deleting_an_account_cancels_an_unpaid_order(shop, customer, simulated, db_session):
    asha, headers = customer()
    shop.stock("peace-lily", 1)
    placed(shop, asha, headers)

    response = shop.client.request("DELETE", f"{ACCOUNT}/me", headers=headers, json={"confirm": "DELETE"})

    assert response.status_code == 204
    db_session.expire_all()
    order = db_session.scalar(select(Order))
    assert (order.status, order.cancelled_by, order.user_id) == ("cancelled", "system", None)
    assert shop.stock_of("peace-lily") == 1


def test_the_data_export_holds_the_orders(shop, customer):
    asha, headers = customer()
    order = placed(shop, asha, headers, quantity=2)

    data = shop.client.get(f"{ACCOUNT}/me/export", headers=headers).json()

    [mine] = data["orders"]
    assert (mine["number"], mine["status"], mine["payment_status"], mine["total_minor"], mine["item_count"]) == (
        order["number"], "placed", "due", 79800, 2,
    )
    assert mine["placed_at"]
    assert mine["items"] == [
        {"plant_name": "Peace Lily", "variant_label": "", "quantity": 2, "unit_price_minor": 39900, "line_total_minor": 79800}
    ]
    assert mine["address"]["line1"] == "Flat 4B, Lotus Apartments"
    assert mine["address"]["pincode"] == "600017"
    text = str(data)
    assert "idempotency" not in text and order["public_id"] not in text


def test_losing_the_last_one_to_another_order_mid_checkout_is_refused(shop, customer, db_session, monkeypatch):
    """Two customers racing for the last one: the second's stock update changes no row."""
    from app.services.orders import stock

    asha, headers = customer()
    shop.stock("peace-lily", 1)
    cart = add(shop, headers, "peace-lily")
    # The other order takes it between the checks and the update.
    def lost(db, variant_id, quantity):
        db.execute(update(PlantVariant).where(PlantVariant.id == variant_id).values(stock_quantity=0))
        return False

    monkeypatch.setattr(stock, "take", lost)

    response = place(shop, asha, headers, cart["subtotal_minor"])

    assert response.status_code == 409
    assert detail(response)["code"] == "cart_problems"
    assert db_session.scalar(select(func.count()).select_from(Order)) == 0
    # Nothing was half-done: the cart is as it was.
    assert len(shop.client.get(f"{ACCOUNT}/cart", headers=headers).json()["lines"]) == 1
