"""
Reviews: who may write one, what posting and changing one does, that nobody but
the shop ever sees it, the shop publishing and hiding, and what becomes of a
customer's reviews when they leave.
"""

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.models.order import Order
from app.models.review import Review, ReviewMedia
from tests.test_orders import (  # noqa: F401 - fixtures
    ACCOUNT,
    admin_move,
    customer,
    detail,
    pay_on_confirmation,
    placed,
    shop,
)

REVIEWS = f"{ACCOUNT}/reviews"
ADMIN_REVIEWS = "/api/v1/reviews"
LILY = f"{REVIEWS}/plants/peace-lily"


def deliver(shop, order):
    response = admin_move(shop, order["public_id"], "delivered")
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture
def asha(shop, customer):
    """A customer with a delivered Peace Lily: (user, headers, order)."""
    user, headers = customer(name="Asha Raman")
    order = placed(shop, user, headers)
    deliver(shop, order)
    return user, headers, order


def post(shop, headers, url=LILY, **fields):
    data = {"rating": 5, "body": "Arrived healthy.", **fields}
    return shop.client.put(url, headers=headers, json=data)


def posted(shop, headers, **fields):
    response = post(shop, headers, **fields)
    assert response.status_code == 200, response.text
    return response.json()


def listed(shop, **params):
    response = shop.client.get(ADMIN_REVIEWS, headers=shop.admin, params=params)
    assert response.status_code == 200, response.text
    return response.json()["items"]


def decide(shop, review, to):
    return shop.client.post(
        f"{ADMIN_REVIEWS}/{review['id']}/decision",
        headers=shop.admin,
        json={"to": to, "revision": review["revision"]},
    )


# ---------------------------------------------------------------- who may write one


def test_a_delivered_plant_can_be_reviewed(shop, asha):
    _, headers, order = asha

    [plant] = shop.client.get(REVIEWS, headers=headers).json()

    assert (plant["plant_slug"], plant["plant_name"], plant["rating"]) == ("peace-lily", "Peace Lily", None)
    assert (plant["order_id"], plant["order_number"]) == (order["public_id"], order["number"])
    assert plant["delivered_at"]


@pytest.mark.parametrize("status", ["placed", "confirmed", "packed", "shipped", "cancelled"])
def test_a_plant_not_delivered_yet_cannot(shop, customer, status):
    user, headers = customer()
    order = placed(shop, user, headers)
    if status != "placed":
        admin_move(shop, order["public_id"], status, reason="Out of stock")

    assert shop.client.get(REVIEWS, headers=headers).json() == []
    assert shop.client.get(LILY, headers=headers).status_code == 404
    refused = post(shop, headers)
    assert refused.status_code == 409
    assert detail(refused)["code"] == "not_delivered"


def test_a_plant_they_never_ordered_cannot(shop, asha):
    _, headers, _ = asha
    refused = post(shop, headers, url=f"{REVIEWS}/plants/zz-plant")
    assert refused.status_code == 409
    assert shop.db.query(Review).count() == 0


def test_somebody_elses_delivery_does_not_count(shop, asha, customer):
    _, other = customer(email="ravi@example.com", phone="+919812345678")
    assert post(shop, other).status_code == 409


def test_only_a_signed_in_customer(shop, asha):
    for headers in ({}, shop.admin):
        assert shop.client.get(REVIEWS, headers=headers).status_code == 401
        assert post(shop, headers).status_code == 401


def test_moved_back_from_delivered_takes_it_away(shop, asha):
    """The shop pressed Delivered by mistake and pressed back."""
    _, headers, order = asha
    admin_move(shop, order["public_id"], "shipped")
    assert post(shop, headers).status_code == 409


def test_a_plant_taken_off_the_site_is_not_asked_about(shop, asha):
    _, headers, _ = asha
    shop.client.delete("/api/v1/plants/peace-lily", headers=shop.admin)
    assert shop.client.get(REVIEWS, headers=headers).json() == []


# ---------------------------------------------------------------- writing one


def test_posting_a_review(shop, asha):
    _, headers, _ = asha

    form = posted(shop, headers, rating=4, body="  Arrived healthy.  ")

    assert form["review"]["rating"] == 4
    assert form["review"]["body"] == "Arrived healthy."
    assert form["review"]["media"] == []
    # Shown as a first name and a city, if it is ever shown.
    assert (form["author_name"], form["author_city"]) == ("Asha", "Chennai")
    assert [p["rating"] for p in shop.client.get(REVIEWS, headers=headers).json()] == [4]


def test_the_words_are_optional_but_the_stars_are_not(shop, asha):
    _, headers, _ = asha
    assert shop.client.put(LILY, headers=headers, json={"rating": 3}).status_code == 200
    for wrong in ({}, {"rating": 0}, {"rating": 6}, {"rating": None}, {"rating": 3, "body": "x" * 2001}):
        assert shop.client.put(LILY, headers=headers, json=wrong).status_code == 422


def test_it_starts_where_only_the_shop_can_see_it(shop, asha):
    _, headers, _ = asha
    posted(shop, headers)
    [review] = listed(shop)
    assert review["status"] == "pending"
    # Nothing public mentions it: not the plant's page, nor the shop's list.
    page = shop.client.get("/api/v1/plants/peace-lily").text
    assert "Arrived healthy" not in page and "review" not in page
    assert "Arrived healthy" not in shop.client.get("/api/v1/plants").text


def test_the_same_review_twice_changes_nothing(shop, asha):
    """A double tap, or a retry after the connection dropped."""
    _, headers, _ = asha
    posted(shop, headers)
    [first] = listed(shop)
    assert decide(shop, first, "published").status_code == 200
    posted(shop, headers)
    [again] = listed(shop)
    assert (again["revision"], again["status"]) == (first["revision"], "published")


def test_a_second_order_edits_the_review_they_have(shop, asha):
    user, headers, _ = asha
    posted(shop, headers, rating=5)
    deliver(shop, placed(shop, user, headers, key="1c2d3e4f-0000-4000-8000-000000000002"))
    posted(shop, headers, rating=2)
    [review] = listed(shop)
    assert review["rating"] == 2


def test_changing_a_published_review_hides_it_until_it_is_read_again(shop, asha):
    _, headers, _ = asha
    posted(shop, headers)
    [review] = listed(shop)
    assert decide(shop, review, "published").json()["status"] == "published"

    posted(shop, headers, body="Actually, buy my book.")

    [changed] = listed(shop)
    assert changed["status"] == "pending"
    assert changed["decided_at"] is None
    assert changed["revision"] == review["revision"] + 1


def test_the_customer_is_not_told_what_the_shop_decided(shop, asha):
    _, headers, _ = asha
    posted(shop, headers)
    [review] = listed(shop)
    decide(shop, review, "hidden")
    answer = shop.client.get(LILY, headers=headers)
    assert "hidden" not in answer.text and "status" not in answer.json()["review"]


def test_their_answers_are_private(shop, asha):
    _, headers, _ = asha
    posted(shop, headers)
    for url, who in ((REVIEWS, headers), (LILY, headers), (ADMIN_REVIEWS, shop.admin)):
        assert shop.client.get(url, headers=who).headers["cache-control"] == "private, no-store"


def test_a_review_outlives_its_plant(shop, asha):
    _, headers, _ = asha
    posted(shop, headers)
    shop.client.delete("/api/v1/plants/peace-lily", headers=shop.admin)
    [review] = listed(shop)
    assert review["plant_name"] == "Peace Lily"


# ---------------------------------------------------------------- the shop


def test_the_shop_sees_who_wrote_it(shop, asha):
    _, headers, order = asha
    posted(shop, headers)
    [review] = listed(shop)
    assert review["customer_name"] == "Asha Raman"
    assert (review["order_id"], review["order_number"]) == (order["public_id"], order["number"])
    assert (review["author_name"], review["author_city"]) == ("Asha", "Chennai")


def test_publishing_and_hiding(shop, asha):
    _, headers, _ = asha
    posted(shop, headers)
    counts = lambda: shop.client.get(f"{ADMIN_REVIEWS}/summary", headers=shop.admin).json()  # noqa: E731
    assert counts() == {"pending": 1, "published": 0, "hidden": 0}

    [review] = listed(shop, status="pending")
    published = decide(shop, review, "published")
    assert published.status_code == 200
    assert published.json()["status"] == "published" and published.json()["decided_at"]
    assert counts() == {"pending": 0, "published": 1, "hidden": 0}

    # Changing their mind, both ways.
    assert decide(shop, review, "hidden").json()["status"] == "hidden"
    assert counts() == {"pending": 0, "published": 0, "hidden": 1}
    assert listed(shop, status="pending") == [] and len(listed(shop, status="hidden")) == 1


def test_the_shop_never_publishes_words_it_has_not_read(shop, asha):
    """The customer changes it while the shop has the old one on screen."""
    _, headers, _ = asha
    posted(shop, headers)
    [on_screen] = listed(shop)
    posted(shop, headers, body="Something else entirely.")

    refused = decide(shop, on_screen, "published")

    assert refused.status_code == 409
    assert detail(refused)["code"] == "review_changed"
    [review] = listed(shop)
    assert review["status"] == "pending"


def test_a_decision_must_be_one(shop, asha):
    _, headers, _ = asha
    posted(shop, headers)
    [review] = listed(shop)
    assert decide(shop, review, "pending").status_code == 422
    assert decide(shop, {**review, "id": "nope"}, "published").status_code == 404


def test_only_the_shop_decides(shop, asha):
    _, headers, _ = asha
    posted(shop, headers)
    [review] = listed(shop)
    for who in ({}, headers):
        assert shop.client.get(ADMIN_REVIEWS, headers=who).status_code == 401
        assert shop.client.get(f"{ADMIN_REVIEWS}/summary", headers=who).status_code == 401
        assert shop.client.post(
            f"{ADMIN_REVIEWS}/{review['id']}/decision",
            headers=who,
            json={"to": "published", "revision": 1},
        ).status_code == 401


def test_the_list_comes_a_page_at_a_time(shop, customer):
    user, headers = customer()
    for n, slug in enumerate(("peace-lily", "zz-plant")):
        order = placed(shop, user, headers, slug=slug, key=f"1c2d3e4f-0000-4000-8000-00000000000{n}")
        deliver(shop, order)
        post(shop, headers, url=f"{REVIEWS}/plants/{slug}")

    first = shop.client.get(ADMIN_REVIEWS, headers=shop.admin, params={"limit": 1}).json()
    second = shop.client.get(
        ADMIN_REVIEWS, headers=shop.admin, params={"limit": 1, "cursor": first["next_cursor"]}
    ).json()

    assert [r["plant_slug"] for r in first["items"] + second["items"]] == ["zz-plant", "peace-lily"]
    assert second["next_cursor"] is None
    assert shop.client.get(ADMIN_REVIEWS, headers=shop.admin, params={"cursor": "junk"}).status_code == 422


# ---------------------------------------------------------------- leaving


def test_their_reviews_are_in_their_data(shop, asha):
    _, headers, _ = asha
    posted(shop, headers)
    [review] = shop.client.get(f"{ACCOUNT}/me/export", headers=headers).json()["reviews"]
    assert (review["plant_name"], review["rating"], review["body"]) == ("Peace Lily", 5, "Arrived healthy.")


def test_deleting_the_account_deletes_their_reviews(shop, asha):
    user, headers, _ = asha
    posted(shop, headers)
    [review] = shop.db.scalars(select(Review)).all()
    shop.db.add(
        ReviewMedia(review_id=review.id, user_id=user.id, plant_slug="peace-lily", kind="photo",
                    status="ready", storage_key="photos/2026/12/" + "a" * 32 + ".webp",
                    content_type="image/webp", size_bytes=10)
    )
    shop.db.commit()

    gone = shop.client.request("DELETE", f"{ACCOUNT}/me", headers=headers, json={"confirm": "DELETE"})

    assert gone.status_code == 204, gone.text
    shop.db.expire_all()
    assert shop.db.query(Review).count() == 0
    # The row stays, naming nobody, until the housekeeping has deleted the file.
    [media] = shop.db.scalars(select(ReviewMedia)).all()
    assert media.user_id is None and media.review_id is None and media.discarded_at is not None
    assert shop.db.query(Order).count() == 1


def test_the_form_says_what_it_will_take(shop, asha, monkeypatch):
    _, headers, _ = asha
    limits = shop.client.get(LILY, headers=headers).json()["limits"]
    assert (limits["max_photos"], limits["max_videos"], limits["max_body"]) == (5, 1, 2000)
    assert limits["max_video_bytes"] == 50 * 1024 * 1024

    # Live, with no private bucket: stars and words only, never the public bucket.
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    limits = shop.client.get(LILY, headers=headers).json()["limits"]
    assert (limits["max_photos"], limits["max_videos"]) == (0, 0)
