"""Plants a customer saved for later."""

import pytest
from sqlalchemy import select

from app.models.cart import WishlistItem
from tests.test_variants import make_plant

WISHLIST = "/api/v1/account/wishlist"


@pytest.fixture
def plants(account_client, admin_headers):
    make_plant(account_client, admin_headers, slug="peace-lily", price_minor=39900)
    make_plant(account_client, admin_headers, slug="zz-plant", price_minor=29900)
    return account_client


@pytest.fixture
def asha(make_customer):
    return make_customer(email="asha@example.com")[1]


def slugs(client, headers):
    return [item["slug"] for item in client.get(WISHLIST, headers=headers).json()]


def test_saving_a_plant_and_reading_the_list(plants, asha):
    response = plants.put(f"{WISHLIST}/peace-lily", headers=asha)

    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    saved = response.json()
    assert saved["slug"] == "peace-lily"
    assert (saved["price_minor"], saved["currency"], saved["availability"]) == (39900, "INR", "in_stock")
    assert set(saved["image"]) == {"url", "alt", "background"}

    listed = plants.get(WISHLIST, headers=asha)
    assert listed.headers["cache-control"] == "private, no-store"
    assert listed.json() == [saved]


def test_newest_first(plants, asha):
    plants.put(f"{WISHLIST}/peace-lily", headers=asha)
    plants.put(f"{WISHLIST}/zz-plant", headers=asha)
    assert slugs(plants, asha) == ["zz-plant", "peace-lily"]


def test_saving_twice_is_saving_once(plants, asha, db_session):
    first = plants.put(f"{WISHLIST}/peace-lily", headers=asha).json()
    plants.put(f"{WISHLIST}/zz-plant", headers=asha)
    again = plants.put(f"{WISHLIST}/peace-lily", headers=asha)

    assert again.status_code == 200
    assert again.json() == first
    assert len(db_session.scalars(select(WishlistItem)).all()) == 2
    # It keeps its place.
    assert slugs(plants, asha) == ["zz-plant", "peace-lily"]


def test_the_list_shows_availability_now(plants, asha, admin_headers):
    plants.put(f"{WISHLIST}/peace-lily", headers=asha)
    plants.patch("/api/v1/plants/peace-lily", headers=admin_headers, json={"availability": "sold_out"})

    assert plants.get(WISHLIST, headers=asha).json()[0]["availability"] == "sold_out"


def test_an_unknown_plant_cannot_be_saved(plants, asha):
    response = plants.put(f"{WISHLIST}/no-such-plant", headers=asha)
    assert response.status_code == 404
    assert response.headers["cache-control"] == "private, no-store"


def test_unsaving_is_idempotent(plants, asha):
    plants.put(f"{WISHLIST}/peace-lily", headers=asha)

    for slug in ("peace-lily", "peace-lily", "no-such-plant"):
        response = plants.delete(f"{WISHLIST}/{slug}", headers=asha)
        assert response.status_code == 204
        assert response.headers["cache-control"] == "private, no-store"
    assert slugs(plants, asha) == []


def test_at_most_a_hundred(plants, asha, db_session, monkeypatch):
    monkeypatch.setattr("app.services.wishlist.MAX_WISHLIST", 1)
    plants.put(f"{WISHLIST}/peace-lily", headers=asha)

    refused = plants.put(f"{WISHLIST}/zz-plant", headers=asha)

    assert refused.status_code == 422
    assert "up to 1 plants" in refused.json()["detail"]
    # Saving one already there is still fine at the limit.
    assert plants.put(f"{WISHLIST}/peace-lily", headers=asha).status_code == 200


def test_each_customer_has_their_own(plants, asha, make_customer):
    _, ravi = make_customer(email="ravi@example.com")
    plants.put(f"{WISHLIST}/peace-lily", headers=asha)
    plants.put(f"{WISHLIST}/zz-plant", headers=ravi)
    plants.delete(f"{WISHLIST}/zz-plant", headers=asha)

    assert slugs(plants, asha) == ["peace-lily"]
    assert slugs(plants, ravi) == ["zz-plant"]


def test_the_wishlist_needs_a_signed_in_customer(plants, admin_headers):
    assert plants.get(WISHLIST).status_code == 401
    assert plants.put(f"{WISHLIST}/peace-lily", headers=admin_headers).status_code == 401


def test_a_deleted_plant_leaves_every_wishlist(plants, asha, admin_headers):
    plants.put(f"{WISHLIST}/peace-lily", headers=asha)
    plants.put(f"{WISHLIST}/zz-plant", headers=asha)

    plants.delete("/api/v1/plants/peace-lily", headers=admin_headers)

    assert slugs(plants, asha) == ["zz-plant"]


def test_deleting_the_account_empties_the_wishlist(plants, asha, db_session):
    from app.models.customer import User
    from app.services.accounts.deletion import delete_account

    plants.put(f"{WISHLIST}/peace-lily", headers=asha)
    delete_account(db_session, db_session.scalar(select(User).where(User.email == "asha@example.com")))

    assert db_session.scalars(select(WishlistItem)).all() == []


# ---------------------------------------------------------------- the merge at sign-in


def merge(client, headers, slugs):
    return client.post(f"{WISHLIST}/merge", headers=headers, json={"slugs": slugs})


def test_the_phones_saved_plants_land_on_the_account_in_the_phones_order(plants, asha):
    response = merge(plants, asha, ["zz-plant", "peace-lily"])

    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "private, no-store"
    body = response.json()
    assert [item["slug"] for item in body["items"]] == ["zz-plant", "peace-lily"]
    assert body["skipped"] == []
    assert slugs(plants, asha) == ["zz-plant", "peace-lily"]


def test_merged_plants_are_newer_than_those_already_saved(plants, asha, admin_headers):
    make_plant(plants, admin_headers, slug="snake-plant", price_minor=19900)
    plants.put(f"{WISHLIST}/peace-lily", headers=asha)

    body = merge(plants, asha, ["zz-plant", "snake-plant"]).json()

    assert [item["slug"] for item in body["items"]] == ["zz-plant", "snake-plant", "peace-lily"]


def test_merging_is_safe_to_repeat(plants, asha, db_session):
    """Unlike the cart's merge, which adds quantities: a saved plant stays saved once."""
    plants.put(f"{WISHLIST}/peace-lily", headers=asha)
    merge(plants, asha, ["peace-lily", "zz-plant"])
    body = merge(plants, asha, ["peace-lily", "zz-plant", "zz-plant"]).json()

    assert [item["slug"] for item in body["items"]] == ["zz-plant", "peace-lily"]
    assert len(db_session.scalars(select(WishlistItem)).all()) == 2


def test_plants_not_in_the_shop_are_skipped_and_listed(plants, asha):
    body = merge(plants, asha, ["no-such-plant", "zz-plant", "no-such-plant"]).json()

    assert [item["slug"] for item in body["items"]] == ["zz-plant"]
    assert body["skipped"] == [{"slug": "no-such-plant", "reason": "not_found"}]


def test_a_merge_stops_at_the_limit(plants, asha, monkeypatch):
    monkeypatch.setattr("app.services.wishlist.MAX_WISHLIST", 1)
    plants.put(f"{WISHLIST}/peace-lily", headers=asha)

    body = merge(plants, asha, ["peace-lily", "zz-plant"]).json()

    assert [item["slug"] for item in body["items"]] == ["peace-lily"]
    assert body["skipped"] == [{"slug": "zz-plant", "reason": "list_full"}]


def test_an_empty_merge_is_just_the_list(plants, asha):
    plants.put(f"{WISHLIST}/peace-lily", headers=asha)
    body = merge(plants, asha, []).json()
    assert ([item["slug"] for item in body["items"]], body["skipped"]) == (["peace-lily"], [])


def test_a_merge_takes_at_most_a_hundred_slugs_and_nothing_else(plants, asha):
    assert merge(plants, asha, ["zz-plant"] * 101).status_code == 422
    assert merge(plants, asha, ["x" * 161]).status_code == 422
    extra = plants.post(f"{WISHLIST}/merge", headers=asha, json={"slugs": [], "items": []})
    assert extra.status_code == 422


def test_a_merge_goes_onto_your_own_list_only(plants, asha, make_customer):
    _, ravi = make_customer(email="ravi@example.com")
    merge(plants, asha, ["zz-plant"])

    assert slugs(plants, ravi) == []
    assert merge(plants, {}, ["zz-plant"]).status_code == 401
