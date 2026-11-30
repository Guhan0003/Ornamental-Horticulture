"""
A plant's sizes: the default kept in step with the plant, and the admin API that
sets the list. With accounts off, nothing about plants changes at all.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import settings
from app.main import create_app
from app.models.plant import Plant
from app.models.plant_variant import PlantVariant
from app.services import variants as variants_service
from tests.test_plants import plant_data

URL = "/api/v1/plants/peace-lily/variants"


def sizes(db_session, slug="peace-lily"):
    db_session.expire_all()
    plant_id = db_session.scalar(select(Plant.id).where(Plant.slug == slug))
    return variants_service.for_plant(db_session, plant_id)


def default_of(db_session, slug="peace-lily"):
    return next(v for v in sizes(db_session, slug) if v.is_default)


def make_plant(client, admin_headers, **fields):
    response = client.post("/api/v1/plants", headers=admin_headers, json=plant_data(**fields))
    assert response.status_code == 201, response.text
    return response.json()


# ---------------------------------------------------------------- the default follows the plant


def test_creating_a_plant_makes_its_default_size(client, admin_headers, db_session):
    make_plant(
        client, admin_headers, price_minor=39900, original_price_minor=49900,
        price_note="with white decor pot", availability="ask",
    )

    [only] = sizes(db_session)
    assert only.is_default
    assert (only.label, only.sku, only.stock_quantity, only.sort_order) == ("", None, None, 0)
    assert (
        only.price_minor, only.original_price_minor, only.currency, only.price_note, only.availability
    ) == (39900, 49900, "INR", "with white decor pot", "ask")


def test_a_plant_without_a_price_has_a_default_without_one(client, admin_headers, db_session):
    make_plant(client, admin_headers)
    assert default_of(db_session).price_minor is None


@pytest.mark.parametrize(
    "change",
    [
        {"price_minor": 45000},
        {"price_minor": 45000, "original_price_minor": 55000},
        {"price_note": "6-inch pot"},
        {"availability": "sold_out"},
        {"price_minor": None},
    ],
)
def test_editing_the_price_moves_the_default_with_it(client, admin_headers, db_session, change):
    make_plant(client, admin_headers, price_minor=39900)

    response = client.patch("/api/v1/plants/peace-lily", headers=admin_headers, json=change)
    assert response.status_code == 200, response.text

    default = default_of(db_session)
    for field, value in change.items():
        assert getattr(default, field) == value
    assert len(sizes(db_session)) == 1


def test_editing_something_else_leaves_the_default_alone(client, admin_headers, db_session):
    make_plant(client, admin_headers, price_minor=39900)
    before = default_of(db_session).updated_at

    client.patch("/api/v1/plants/peace-lily", headers=admin_headers, json={"snap": "New words."})

    assert default_of(db_session).updated_at == before


def test_a_refused_edit_changes_neither(client, admin_headers, db_session):
    make_plant(client, admin_headers, price_minor=39900)

    response = client.patch(
        "/api/v1/plants/peace-lily", headers=admin_headers, json={"original_price_minor": 100}
    )

    assert response.status_code == 422
    assert default_of(db_session).original_price_minor is None


def test_deleting_a_plant_deletes_its_sizes(client, admin_headers, db_session):
    make_plant(client, admin_headers, price_minor=39900)
    make_plant(client, admin_headers, slug="zz-plant", price_minor=29900)

    assert client.delete("/api/v1/plants/peace-lily", headers=admin_headers).status_code == 204

    db_session.expire_all()
    remaining = db_session.scalars(select(PlantVariant)).all()
    assert [v.price_minor for v in remaining] == [29900]


def test_the_plant_form_never_touches_a_sizes_own_fields(account_client, admin_headers, db_session):
    """Label, SKU and stock belong to the sizes API; the plant form has no such fields."""
    make_plant(account_client, admin_headers, price_minor=39900)
    default_id = default_of(db_session).id
    account_client.put(URL, headers=admin_headers, json={"variants": [
        {"id": default_id, "label": "6-inch pot", "sku": "PL-6", "price_minor": 39900,
         "stock_quantity": 4, "is_default": True},
    ]})

    account_client.patch("/api/v1/plants/peace-lily", headers=admin_headers, json={"price_minor": 41000})

    default = default_of(db_session)
    assert (default.label, default.sku, default.stock_quantity, default.price_minor) == (
        "6-inch pot", "PL-6", 4, 41000,
    )


# ---------------------------------------------------------------- reading the sizes


def test_anyone_can_read_a_plants_sizes_in_order(account_client, admin_headers, db_session):
    make_plant(account_client, admin_headers, price_minor=39900)
    default_id = default_of(db_session).id
    account_client.put(URL, headers=admin_headers, json={"variants": [
        {"label": "4-inch pot", "price_minor": 24900},
        {"id": default_id, "label": "6-inch pot", "price_minor": 39900, "is_default": True},
        {"label": "8-inch pot", "price_minor": 59900, "stock_quantity": 0},
    ]})

    response = account_client.get(URL)

    assert response.status_code == 200
    body = response.json()
    assert [v["label"] for v in body] == ["4-inch pot", "6-inch pot", "8-inch pot"]
    assert [v["is_default"] for v in body] == [False, True, False]
    # Counted, and none left: sold out, whatever the shop typed.
    assert body[2]["availability"] == "sold_out"
    assert set(body[0]) == {
        "id", "label", "sku", "price_minor", "original_price_minor", "currency", "price_note",
        "availability", "stock_quantity", "sort_order", "is_default",
    }
    assert "s-maxage" in response.headers["cache-control"]
    assert account_client.get(URL + "?fresh=1").headers["cache-control"] == "no-store"


def test_sizes_of_a_plant_that_does_not_exist(account_client):
    assert account_client.get("/api/v1/plants/no-such-plant/variants").status_code == 404


# ---------------------------------------------------------------- setting the sizes


def put(client, headers, variants):
    return client.put(URL, headers=headers, json={"variants": variants})


@pytest.fixture
def lily(account_client, admin_headers, db_session):
    make_plant(account_client, admin_headers, price_minor=39900, price_note="with pot")
    return default_of(db_session).id


def test_setting_sizes_needs_the_admin(account_client, lily, make_customer):
    _, customer = make_customer(email="asha@example.com")
    body = [{"id": lily, "price_minor": 1, "is_default": True}]
    assert put(account_client, {}, body).status_code == 401
    assert put(account_client, customer, body).status_code == 401


def test_a_new_default_is_mirrored_onto_the_plant(account_client, admin_headers, db_session, lily):
    response = put(account_client, admin_headers, [
        {"id": lily, "label": "6-inch pot", "price_minor": 39900, "price_note": "with pot"},
        {"label": "8-inch pot", "price_minor": 59900, "original_price_minor": 69900,
         "price_note": "8-inch, with pot", "availability": "ask", "is_default": True},
    ])
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"

    plant = account_client.get("/api/v1/plants/peace-lily?fresh=1").json()
    assert (plant["price_minor"], plant["original_price_minor"], plant["price_note"], plant["availability"]) == (
        59900, 69900, "8-inch, with pot", "ask",
    )
    # The old default is kept, as an ordinary size, with the same id.
    kept = next(v for v in response.json() if v["id"] == lily)
    assert kept["is_default"] is False


def test_a_default_with_none_left_shows_the_plant_sold_out(account_client, admin_headers, lily):
    put(account_client, admin_headers, [
        {"id": lily, "price_minor": 39900, "stock_quantity": 0, "is_default": True},
    ])
    assert account_client.get("/api/v1/plants/peace-lily?fresh=1").json()["availability"] == "sold_out"


def test_a_size_left_out_is_removed(account_client, admin_headers, db_session, lily):
    put(account_client, admin_headers, [
        {"id": lily, "label": "6-inch pot", "price_minor": 39900, "is_default": True},
        {"label": "8-inch pot", "price_minor": 59900},
    ])

    response = put(account_client, admin_headers, [
        {"id": lily, "label": "6-inch pot", "price_minor": 39900, "is_default": True},
    ])

    assert [v["id"] for v in response.json()] == [lily]
    assert len(sizes(db_session)) == 1


def test_the_default_can_move_and_skus_can_swap_in_one_save(account_client, admin_headers, db_session, lily):
    """Both would clash half-way through if written in one pass."""
    first = put(account_client, admin_headers, [
        {"id": lily, "label": "6-inch pot", "sku": "A", "price_minor": 39900, "is_default": True},
        {"label": "8-inch pot", "sku": "B", "price_minor": 59900},
    ]).json()
    other = first[1]["id"]

    response = put(account_client, admin_headers, [
        {"id": lily, "label": "6-inch pot", "sku": "B", "price_minor": 39900},
        {"id": other, "label": "8-inch pot", "sku": "A", "price_minor": 59900, "is_default": True},
    ])

    assert response.status_code == 200, response.text
    assert [(v["sku"], v["is_default"]) for v in response.json()] == [("B", False), ("A", True)]


def test_an_unchanged_default_does_not_rebuild_the_shop(account_client, admin_headers, lily, monkeypatch):
    asked = []
    monkeypatch.setattr("app.services.rebuild.request_rebuild", lambda reason="": asked.append(reason))

    put(account_client, admin_headers, [
        {"id": lily, "price_minor": 39900, "price_note": "with pot", "is_default": True},
        {"label": "Large", "price_minor": 59900},
    ])
    assert asked == []

    put(account_client, admin_headers, [
        {"id": lily, "price_minor": 41000, "price_note": "with pot", "is_default": True},
    ])
    assert asked == ["resizing peace-lily"]


@pytest.mark.parametrize(
    "variants, message",
    [
        ([{"label": "A", "price_minor": 100}, {"label": "B", "price_minor": 200}], "exactly one"),
        ([{"label": "A", "is_default": True}, {"label": "B", "is_default": True}], "exactly one"),
        ([{"label": "6-inch", "is_default": True}, {"label": "6-INCH"}], "same name"),
        ([{"label": "", "is_default": True}, {"label": "Large"}], "Give each size a name"),
        ([{"label": "A", "sku": "X", "is_default": True}, {"label": "B", "sku": "X"}], "same SKU"),
        ([{"id": 999, "is_default": True}], "no longer exists"),
    ],
)
def test_a_list_that_makes_no_sense_is_refused(account_client, admin_headers, db_session, lily, variants, message):
    response = put(account_client, admin_headers, variants)

    assert response.status_code == 422
    assert message in response.json()["detail"]
    assert [v.id for v in sizes(db_session)] == [lily]


@pytest.mark.parametrize(
    "variant",
    [
        {"price_minor": -1},
        {"price_minor": 0},
        {"price_minor": 500, "original_price_minor": 500},
        {"original_price_minor": 500},
        {"stock_quantity": -1},
        {"availability": "maybe"},
        {"label": "x" * 81},
        {"colour": "green"},
    ],
)
def test_a_size_that_makes_no_sense_is_refused(account_client, admin_headers, lily, variant):
    response = put(account_client, admin_headers, [{"id": lily, "is_default": True, **variant}])
    assert response.status_code == 422


def test_the_same_size_twice_is_refused(account_client, admin_headers, lily):
    response = put(account_client, admin_headers, [
        {"id": lily, "label": "A", "is_default": True}, {"id": lily, "label": "B"},
    ])
    assert response.status_code == 422


def test_an_empty_or_huge_list_is_refused(account_client, admin_headers, lily):
    assert put(account_client, admin_headers, []).status_code == 422
    many = [{"label": f"Size {n}", "is_default": n == 0} for n in range(11)]
    assert put(account_client, admin_headers, many).status_code == 422


def test_another_plants_size_cannot_be_taken(account_client, admin_headers, db_session, lily):
    make_plant(account_client, admin_headers, slug="zz-plant", price_minor=29900)
    theirs = default_of(db_session, "zz-plant").id

    response = put(account_client, admin_headers, [{"id": theirs, "is_default": True}])

    assert response.status_code == 422
    assert default_of(db_session, "zz-plant").plant_id != default_of(db_session).plant_id


def test_another_plants_sku_cannot_be_reused(account_client, admin_headers, db_session, lily):
    make_plant(account_client, admin_headers, slug="zz-plant", price_minor=29900)
    account_client.put("/api/v1/plants/zz-plant/variants", headers=admin_headers, json={
        "variants": [{"id": default_of(db_session, "zz-plant").id, "sku": "ZZ-1", "is_default": True}],
    })

    response = put(account_client, admin_headers, [{"id": lily, "sku": "ZZ-1", "is_default": True}])

    assert response.status_code == 409
    assert "ZZ-1" in response.json()["detail"]


def test_empty_skus_are_no_skus(account_client, admin_headers, lily):
    response = put(account_client, admin_headers, [
        {"id": lily, "label": "A", "sku": "", "is_default": True}, {"label": "B", "sku": "  "},
    ])
    assert response.status_code == 200, response.text
    assert [v["sku"] for v in response.json()] == [None, None]


# ---------------------------------------------------------------- accounts off


def test_with_accounts_off_the_sizes_routes_do_not_exist(db_session, admin_headers, monkeypatch):
    from app.db.session import get_db

    # Built here, not taken from `client`, whose routes follow the developer's .env.
    monkeypatch.setattr(settings, "ACCOUNTS_ENABLED", False)
    shop = create_app()
    shop.dependency_overrides[get_db] = lambda: db_session
    with TestClient(shop) as client:
        make_plant(client, admin_headers)
        assert client.get(URL).status_code == 404
        assert client.put(URL, headers=admin_headers, json={"variants": []}).status_code == 404
        # The sizes are still kept in step underneath, ready for the day accounts go on.
        assert default_of(db_session).is_default


SUMMARY_KEYS = {
    "slug", "common_name", "scientific_name", "image", "price_minor", "original_price_minor",
    "currency", "price_note", "availability", "updated_at",
}
PAGE_KEYS = {
    "id", "slug", "common_name", "scientific_name", "image", "gallery", "profile", "snap",
    "deep_dive", "price_minor", "original_price_minor", "currency", "price_note",
    "availability", "created_at", "updated_at", "related",
}


def comparable(body):
    """A plant's answer without what differs between any two saves of it."""
    return {k: v for k, v in body.items() if k not in {"id", "slug", "created_at", "updated_at", "related"}}


@pytest.mark.parametrize("accounts", [False, True])
def test_the_public_plant_answers_are_what_they_were(db_session, admin_headers, monkeypatch, accounts):
    """
    The list and the page have exactly the keys they had before sizes existed, and
    the same values as a plant saved with the sizes code switched off entirely,
    whichever way the accounts switch is set.
    """
    from app.db.session import get_db

    monkeypatch.setattr(settings, "ACCOUNTS_ENABLED", accounts)
    shop = create_app()
    shop.dependency_overrides[get_db] = lambda: db_session
    fields = {"price_minor": 39900, "original_price_minor": 49900, "price_note": "with pot"}

    with TestClient(shop) as client:
        make_plant(client, admin_headers, slug="with-sizes", **fields)
        with monkeypatch.context() as off:
            off.setattr(variants_service, "sync_default_from_plant", lambda db, plant: None)
            make_plant(client, admin_headers, slug="without-sizes", **fields)

        listed = client.get("/api/v1/plants")
        pages = {slug: client.get(f"/api/v1/plants/{slug}") for slug in ("with-sizes", "without-sizes")}

    assert listed.status_code == 200
    with_sizes, without_sizes = sorted(listed.json(), key=lambda p: p["slug"] != "with-sizes")
    assert set(with_sizes) == SUMMARY_KEYS
    assert comparable(with_sizes) == comparable(without_sizes)

    assert set(pages["with-sizes"].json()) == PAGE_KEYS
    assert comparable(pages["with-sizes"].json()) == comparable(pages["without-sizes"].json())
    assert pages["with-sizes"].headers["cache-control"] == pages["without-sizes"].headers["cache-control"]
