"""A customer's saved delivery addresses (/api/v1/account/addresses)."""

import pytest

from app.models.customer import Address

URL = "/api/v1/account/addresses"

ADDRESS = {
    "recipient_name": "Asha Raman",
    "recipient_phone": "98765 43210",
    "line1": "Flat 4B, Lotus Apartments",
    "line2": "12 Lake Road, T. Nagar",
    "landmark": "Opposite the temple",
    "city": "Chennai",
    "district": "Chennai",
    "state": "Tamil Nadu",
    "pincode": "600017",
}


@pytest.fixture
def asha(make_customer):
    _, headers = make_customer(email="asha@example.com")
    return headers


def _create(client, headers, **changes):
    response = client.post(URL, headers=headers, json={**ADDRESS, **changes})
    assert response.status_code == 201, response.text
    return response.json()


def _defaults(client, headers):
    return [a["id"] for a in client.get(URL, headers=headers).json() if a["is_default"]]


# ------------------------------------------------------------------ access


def test_every_route_needs_a_signed_in_customer(account_client):
    for method, path in [
        ("GET", URL),
        ("POST", URL),
        ("PATCH", f"{URL}/1"),
        ("DELETE", f"{URL}/1"),
        ("POST", f"{URL}/1/default"),
        ("GET", f"{URL}/pincode/600017"),
    ]:
        assert account_client.request(method, path).status_code == 401, path


def test_someone_elses_address_is_not_found(account_client, asha, make_customer):
    mine = _create(account_client, asha)
    _, ravi = make_customer(email="ravi@example.com")

    assert account_client.get(URL, headers=ravi).json() == []
    assert account_client.patch(
        f"{URL}/{mine['id']}", headers=ravi, json={"city": "Madurai"}
    ).status_code == 404
    assert account_client.delete(f"{URL}/{mine['id']}", headers=ravi).status_code == 404
    assert account_client.post(f"{URL}/{mine['id']}/default", headers=ravi).status_code == 404
    assert account_client.get(URL, headers=asha).json()[0]["city"] == "Chennai"


def test_an_unknown_id_is_not_found(account_client, asha):
    assert account_client.patch(f"{URL}/999", headers=asha, json={"city": "x"}).status_code == 404
    assert account_client.delete(f"{URL}/999", headers=asha).status_code == 404


# ------------------------------------------------------------------ CRUD


def test_create_read_update_delete(account_client, asha):
    created = _create(account_client, asha)
    assert created["label"] == "Home"
    assert created["recipient_phone"] == "+919876543210"
    assert created["country"] == "IN"
    assert created["latitude"] is None and created["longitude"] is None
    assert created["is_default"] is True
    assert created["delivery"] == {"region": "near", "estimate": "1–3 working days"}

    listed = account_client.get(URL, headers=asha)
    assert listed.status_code == 200
    assert listed.headers["cache-control"] == "private, no-store"
    assert [a["id"] for a in listed.json()] == [created["id"]]

    updated = account_client.patch(
        f"{URL}/{created['id']}",
        headers=asha,
        json={"label": "Work", "line2": "", "city": "Coimbatore", "pincode": "641 001"},
    )
    assert updated.status_code == 200
    body = updated.json()
    assert (body["label"], body["line2"], body["city"], body["pincode"]) == (
        "Work",
        "",
        "Coimbatore",
        "641001",
    )
    # What was not sent is unchanged.
    assert body["line1"] == ADDRESS["line1"]

    assert account_client.delete(f"{URL}/{created['id']}", headers=asha).status_code == 204
    assert account_client.get(URL, headers=asha).json() == []
    assert account_client.patch(
        f"{URL}/{created['id']}", headers=asha, json={"city": "x"}
    ).status_code == 404


def test_delete_is_soft(account_client, asha, db_session):
    created = _create(account_client, asha)
    account_client.delete(f"{URL}/{created['id']}", headers=asha)
    row = db_session.get(Address, created["id"])
    db_session.refresh(row)
    assert row.deleted_at is not None
    assert row.line1 == ADDRESS["line1"]


def test_patch_cannot_empty_a_required_field(account_client, asha):
    created = _create(account_client, asha)
    for field in ("recipient_name", "line1", "city", "state", "pincode", "recipient_phone"):
        response = account_client.patch(f"{URL}/{created['id']}", headers=asha, json={field: ""})
        assert response.status_code == 422, field
    # A null is "leave it as it is".
    response = account_client.patch(f"{URL}/{created['id']}", headers=asha, json={"city": None})
    assert response.json()["city"] == "Chennai"


def test_coordinates_are_range_checked_and_can_be_cleared(account_client, asha):
    created = _create(account_client, asha, latitude=13.04, longitude=80.23)
    assert (created["latitude"], created["longitude"]) == (13.04, 80.23)
    for bad in ({"latitude": 91}, {"latitude": -90.5}, {"longitude": 180.1}):
        assert account_client.post(URL, headers=asha, json={**ADDRESS, **bad}).status_code == 422
    cleared = account_client.patch(
        f"{URL}/{created['id']}", headers=asha, json={"latitude": None, "longitude": None}
    ).json()
    assert (cleared["latitude"], cleared["longitude"]) == (None, None)


# ------------------------------------------------------------------ validation


def test_required_fields(account_client, asha):
    for field in ("recipient_name", "recipient_phone", "line1", "city", "state", "pincode"):
        partial = {k: v for k, v in ADDRESS.items() if k != field}
        assert account_client.post(URL, headers=asha, json=partial).status_code == 422, field
        assert account_client.post(
            URL, headers=asha, json={**ADDRESS, field: "   "}
        ).status_code == 422, field


@pytest.mark.parametrize(
    "field, limit",
    [
        ("recipient_name", 120),
        ("line1", 200),
        ("line2", 200),
        ("landmark", 120),
        ("city", 100),
        ("district", 100),
    ],
)
def test_lengths_are_limited(account_client, asha, field, limit):
    assert account_client.post(
        URL, headers=asha, json={**ADDRESS, field: "x" * (limit + 1)}
    ).status_code == 422
    assert account_client.post(
        URL, headers=asha, json={**ADDRESS, field: "x" * limit}
    ).status_code == 201


def test_label_is_one_of_three(account_client, asha):
    assert _create(account_client, asha, label="Other")["label"] == "Other"
    assert account_client.post(
        URL, headers=asha, json={**ADDRESS, "label": "Holiday"}
    ).status_code == 422


def test_unknown_fields_are_refused(account_client, asha):
    assert account_client.post(
        URL, headers=asha, json={**ADDRESS, "is_default": True}
    ).status_code == 422
    assert account_client.post(
        URL, headers=asha, json={**ADDRESS, "user_id": 99}
    ).status_code == 422


@pytest.mark.parametrize(
    "typed", ["9876543210", "+91 98765 43210", "098765-43210", "919876543210", "(98765) 43210"]
)
def test_phone_is_normalised(account_client, asha, typed):
    assert _create(account_client, asha, recipient_phone=typed)["recipient_phone"] == "+919876543210"


@pytest.mark.parametrize("typed", ["12345", "5876543210", "+1 415 555 0100", "044 2434 5678", "phone"])
def test_a_bad_phone_is_refused_in_plain_words(account_client, asha, typed):
    response = account_client.post(URL, headers=asha, json={**ADDRESS, "recipient_phone": typed})
    assert response.status_code == 422
    assert response.json()["detail"][0]["msg"] == "Enter a 10-digit Indian mobile number"


@pytest.mark.parametrize(
    "typed, stored",
    [
        ("tamil nadu", "Tamil Nadu"),
        ("  TAMIL   NADU ", "Tamil Nadu"),
        ("Jammu & Kashmir", "Jammu and Kashmir"),
        ("delhi", "Delhi"),
        ("Orissa", "Odisha"),
        ("pondicherry", "Puducherry"),
        ("Dadra and Nagar Haveli and Daman and Diu", "Dadra and Nagar Haveli and Daman and Diu"),
    ],
)
def test_state_is_stored_in_its_canonical_spelling(account_client, asha, typed, stored):
    assert _create(account_client, asha, state=typed)["state"] == stored


@pytest.mark.parametrize("typed", ["Tamilnadu Republic", "California", "Madras"])
def test_an_unknown_state_is_refused(account_client, asha, typed):
    assert account_client.post(URL, headers=asha, json={**ADDRESS, "state": typed}).status_code == 422


@pytest.mark.parametrize("typed", ["060001", "60001", "6000171", "60001A", "", "600-017"])
def test_a_bad_pincode_is_refused(account_client, asha, typed):
    assert account_client.post(URL, headers=asha, json={**ADDRESS, "pincode": typed}).status_code == 422


def test_a_state_that_disagrees_with_the_pincode_is_still_saved(account_client, asha):
    # Postal circles cross state borders, so the pincode only ever suggests.
    created = _create(account_client, asha, state="Karnataka", pincode="600017")
    assert created["state"] == "Karnataka"


# ------------------------------------------------------------------ the default


def test_the_first_address_is_the_default_and_later_ones_are_not(account_client, asha):
    first = _create(account_client, asha)
    second = _create(account_client, asha, label="Work")
    assert first["is_default"] is True
    assert second["is_default"] is False
    assert _defaults(account_client, asha) == [first["id"]]


def test_list_puts_the_default_first_then_the_newest(account_client, asha):
    first = _create(account_client, asha)
    second = _create(account_client, asha, label="Work")
    third = _create(account_client, asha, label="Other")
    ids = [a["id"] for a in account_client.get(URL, headers=asha).json()]
    assert ids == [first["id"], third["id"], second["id"]]


def test_making_another_the_default(account_client, asha):
    first = _create(account_client, asha)
    second = _create(account_client, asha, label="Work")
    response = account_client.post(f"{URL}/{second['id']}/default", headers=asha)
    assert response.status_code == 200
    assert response.json()["is_default"] is True
    assert _defaults(account_client, asha) == [second["id"]]
    assert account_client.get(URL, headers=asha).json()[0]["id"] == second["id"]
    # Asking again changes nothing.
    account_client.post(f"{URL}/{second['id']}/default", headers=asha)
    assert _defaults(account_client, asha) == [second["id"]]
    assert first["id"] != second["id"]


def test_deleting_the_default_promotes_the_newest_other(account_client, asha):
    first = _create(account_client, asha)
    second = _create(account_client, asha, label="Work")
    third = _create(account_client, asha, label="Other")
    account_client.delete(f"{URL}/{first['id']}", headers=asha)
    assert _defaults(account_client, asha) == [third["id"]]

    account_client.delete(f"{URL}/{third['id']}", headers=asha)
    assert _defaults(account_client, asha) == [second["id"]]

    account_client.delete(f"{URL}/{second['id']}", headers=asha)
    assert account_client.get(URL, headers=asha).json() == []

    # Starting again, the new first one is the default.
    assert _create(account_client, asha)["is_default"] is True


def test_deleting_another_leaves_the_default_alone(account_client, asha):
    first = _create(account_client, asha)
    second = _create(account_client, asha, label="Work")
    account_client.delete(f"{URL}/{second['id']}", headers=asha)
    assert _defaults(account_client, asha) == [first["id"]]


def test_each_customer_has_their_own_default(account_client, asha, make_customer):
    mine = _create(account_client, asha)
    _, ravi = make_customer(email="ravi@example.com")
    theirs = _create(account_client, ravi)
    assert theirs["is_default"] is True
    account_client.post(f"{URL}/{theirs['id']}/default", headers=ravi)
    assert _defaults(account_client, asha) == [mine["id"]]


# ------------------------------------------------------------------ the limit


def test_at_most_ten_live_addresses(account_client, asha):
    created = [_create(account_client, asha) for _ in range(10)]
    response = account_client.post(URL, headers=asha, json=ADDRESS)
    assert response.status_code == 422
    assert "10" in response.json()["detail"]

    # Deleting one makes room again.
    account_client.delete(f"{URL}/{created[3]['id']}", headers=asha)
    assert account_client.post(URL, headers=asha, json=ADDRESS).status_code == 201


# ------------------------------------------------------------------ delivery


@pytest.mark.parametrize(
    "state, pin, region",
    [
        ("Tamil Nadu", "600017", "near"),
        ("Karnataka", "560001", "near"),
        ("Kerala", "682001", "near"),
        ("Andhra Pradesh", "520001", "near"),
        ("Puducherry", "605001", "near"),
        ("Telangana", "500001", "far"),
        ("Maharashtra", "400001", "far"),
        ("Delhi", "110001", "far"),
    ],
)
def test_the_delivery_window_follows_the_state(account_client, asha, state, pin, region):
    estimate = {"near": "1–3 working days", "far": "2–5 working days"}[region]
    created = _create(account_client, asha, state=state, pincode=pin)
    assert created["delivery"] == {"region": region, "estimate": estimate}


def test_changing_the_state_changes_the_window(account_client, asha):
    created = _create(account_client, asha)
    moved = account_client.patch(
        f"{URL}/{created['id']}", headers=asha, json={"state": "maharashtra", "pincode": "411001"}
    ).json()
    assert moved["state"] == "Maharashtra"
    assert moved["delivery"]["region"] == "far"
