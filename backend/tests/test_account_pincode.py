"""What a pincode says about where it is (services/accounts/pincode.py and its endpoint)."""

import re
from pathlib import Path

import pytest

from app.services.accounts import pincode

URL = "/api/v1/account/addresses/pincode"

DELIVERY_JS = Path(__file__).resolve().parents[2] / "frontend" / "src" / "lib" / "delivery.js"


def test_there_are_28_states_and_8_union_territories():
    assert len(pincode.STATES) == 28
    assert len(pincode.UNION_TERRITORIES) == 8
    assert len(set(pincode.STATES_AND_UNION_TERRITORIES)) == 36


def test_every_suggested_state_is_a_real_one():
    for states in pincode._CIRCLES.values():
        for state in states:
            assert state in pincode.STATES_AND_UNION_TERRITORIES, state


def test_every_state_can_be_suggested():
    suggested = {state for states in pincode._CIRCLES.values() for state in states}
    assert suggested == set(pincode.STATES_AND_UNION_TERRITORIES)


def test_the_near_states_match_the_frontend():
    """The plant page and the address book must promise the same window."""
    if not DELIVERY_JS.exists():
        pytest.skip("frontend not checked out")
    source = DELIVERY_JS.read_text(encoding="utf-8")
    block = source[source.index("NEAR_STATES = [") : source.index("]\n", source.index("NEAR_STATES = ["))]
    names = set(re.findall(r"name: '([^']+)'", block))
    prefixes = set(re.findall(r"'(\d\d)'", block))
    # Puducherry is near on the frontend by its pincodes, so near here by its state.
    assert pincode.NEAR_STATES == names | {"Puducherry"}
    assert pincode.NEAR_PREFIXES == prefixes


@pytest.mark.parametrize(
    "pin, first",
    [
        ("600017", "Tamil Nadu"),
        ("641001", "Tamil Nadu"),
        ("605001", "Puducherry"),
        ("560001", "Karnataka"),
        ("682001", "Kerala"),
        ("500001", "Telangana"),
        ("520001", "Andhra Pradesh"),
        ("110001", "Delhi"),
        ("400001", "Maharashtra"),
        ("403001", "Maharashtra"),
        ("700001", "West Bengal"),
        ("781001", "Assam"),
        ("160017", "Punjab"),
    ],
)
def test_likely_states(pin, first):
    assert pincode.likely_states(pin)[0] == first


def test_a_shared_circle_suggests_both():
    assert "Goa" in pincode.likely_states("403001")
    assert "Chandigarh" in pincode.likely_states("160017")
    assert "Sikkim" in pincode.likely_states("737101")
    assert "Tamil Nadu" in pincode.likely_states("605001")


def test_unused_prefixes_and_the_army_post_suggest_nothing():
    assert pincode.likely_states("999001") == []
    assert pincode.likely_states("350001") == []


def test_endpoint_for_a_near_pincode(account_client, make_customer):
    _, headers = make_customer(email="asha@example.com")
    response = account_client.get(f"{URL}/600017", headers=headers)
    assert response.status_code == 200
    assert response.json() == {
        "pincode": "600017",
        "valid": True,
        "likely_states": ["Tamil Nadu", "Puducherry"],
        "delivery": {"region": "near", "estimate": "1–3 working days"},
    }


def test_endpoint_for_a_far_pincode(account_client, make_customer):
    _, headers = make_customer(email="asha@example.com")
    body = account_client.get(f"{URL}/500001", headers=headers).json()
    # Hyderabad: Telangana is not one of the near states.
    assert body["likely_states"] == ["Telangana"]
    assert body["delivery"] == {"region": "far", "estimate": "2–5 working days"}


def test_endpoint_for_a_pincode_with_no_suggestion(account_client, make_customer):
    _, headers = make_customer(email="asha@example.com")
    body = account_client.get(f"{URL}/999001", headers=headers).json()
    assert body["valid"] is True
    assert body["likely_states"] == []
    assert body["delivery"]["region"] == "far"


@pytest.mark.parametrize("pin", ["060001", "60001", "6000171", "abcdef"])
def test_endpoint_for_something_that_is_not_a_pincode(account_client, make_customer, pin):
    _, headers = make_customer(email="asha@example.com")
    response = account_client.get(f"{URL}/{pin}", headers=headers)
    assert response.status_code == 200
    assert response.json() == {
        "pincode": pin,
        "valid": False,
        "likely_states": [],
        "delivery": None,
    }


def test_endpoint_needs_a_signed_in_customer(account_client):
    assert account_client.get(f"{URL}/600017").status_code == 401
