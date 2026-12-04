"""
The contact a customer proves to order, for now.

The rule is a mobile proved with a code. While the live shop cannot send mobile
codes (production with PHONE_OTP_PROVIDER still `console`), a verified email will
do instead, and the order takes its phone from the delivery address. Once a real
mobile sender is set, the mobile rule is back by itself.
"""

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.models.order import Order
from tests.test_orders import (  # noqa: F401  (fixtures, used by name)
    ACCOUNT,
    ADDRESS,
    ORDERS,
    PREVIEW,
    add,
    detail,
    pay_on_confirmation,  # checkout on, whatever the developer's .env says
    shop,
)

ME = f"{ACCOUNT}/me"


@pytest.fixture
def no_mobile_codes(monkeypatch):
    """The live shop as it is today: production, mobile codes not set up."""
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "PHONE_OTP_PROVIDER", "console")


def emailer(make_customer, account_client, **fields):
    """A customer who proved only an email (Google, or an email code), with an address."""
    user, headers = make_customer(email="meena@example.com", **fields)
    response = account_client.post(f"{ACCOUNT}/addresses", headers=headers, json=ADDRESS)
    assert response.status_code == 201, response.text
    user.address_id = response.json()["id"]
    return user, headers


def order_body(user, total):
    return {
        "address_id": user.address_id,
        "expected_total_minor": total,
        "idempotency_key": "attempt-email-000001",
    }


def test_a_verified_email_is_enough_while_mobile_codes_are_off(
    shop, make_customer, account_client, db_session, no_mobile_codes
):
    user, headers = emailer(make_customer, account_client)
    me = account_client.get(ME, headers=headers).json()
    assert (me["ready_to_order"], me["missing"], me["order_contact"]) == (True, [], "email")

    cart = add(shop, headers, "peace-lily")
    preview = account_client.post(PREVIEW, headers=headers, json={}).json()
    assert (preview["blockers"], preview["contact_channel"], preview["ready"]) == ([], "email", True)

    response = account_client.post(ORDERS, headers=headers, json=order_body(user, cart["subtotal_minor"]))

    assert response.status_code == 201, response.text
    order = db_session.scalar(select(Order).where(Order.public_id == response.json()["public_id"]))
    # The courier rings the delivery address's phone.
    assert order.contact_phone == order.recipient_phone
    assert order.contact_phone
    assert order.contact_email == "meena@example.com"


def test_without_a_verified_email_it_asks_for_one(shop, make_customer, account_client, no_mobile_codes):
    user, headers = emailer(make_customer, account_client, email_verified_at=None)
    me = account_client.get(ME, headers=headers).json()
    assert (me["ready_to_order"], me["missing"]) == (False, ["email"])

    cart = add(shop, headers, "peace-lily")
    preview = account_client.post(PREVIEW, headers=headers, json={}).json()
    assert preview["blockers"] == ["email_required"]

    response = account_client.post(ORDERS, headers=headers, json=order_body(user, cart["subtotal_minor"]))
    assert response.status_code == 409
    assert detail(response)["code"] == "email_required"


def test_a_verified_mobile_still_counts_while_mobile_codes_are_off(
    shop, make_customer, account_client, db_session, no_mobile_codes
):
    user, headers = make_customer(email=None, phone_e164="+919812345678")
    response = account_client.post(f"{ACCOUNT}/addresses", headers=headers, json=ADDRESS)
    user.address_id = response.json()["id"]
    cart = add(shop, headers, "peace-lily")

    response = account_client.post(ORDERS, headers=headers, json=order_body(user, cart["subtotal_minor"]))

    assert response.status_code == 201, response.text
    order = db_session.scalar(select(Order).where(Order.public_id == response.json()["public_id"]))
    assert order.contact_phone == "+919812345678"


def test_once_mobile_codes_work_the_mobile_is_needed_again(shop, make_customer, account_client, monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "PHONE_OTP_PROVIDER", "whatsapp")
    user, headers = emailer(make_customer, account_client)
    me = account_client.get(ME, headers=headers).json()
    assert (me["missing"], me["order_contact"]) == (["phone"], "phone")

    cart = add(shop, headers, "peace-lily")
    assert account_client.post(PREVIEW, headers=headers, json={}).json()["contact_channel"] == "phone"
    response = account_client.post(ORDERS, headers=headers, json=order_body(user, cart["subtotal_minor"]))
    assert response.status_code == 409
    assert detail(response)["code"] == "phone_required"
