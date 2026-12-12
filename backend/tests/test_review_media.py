"""
A review's photos and video: what may be uploaded, that it is private, how it is
attached and taken out, and that nothing is left behind in storage.
"""

import io
from datetime import datetime, timedelta, timezone

import pytest
from PIL import Image
from sqlalchemy import select

from app.core.config import settings
from app.models.review import ReviewMedia
from app.services.reviews import media as review_media
from app.services.reviews import storage
from app.services.storage import StorageError
from tests.test_media import photo
from tests.test_orders import (  # noqa: F401 - fixtures
    ACCOUNT,
    customer,
    detail,
    pay_on_confirmation,
    shop,
)
from tests.test_reviews import LILY, REVIEWS, asha, decide, listed, post, posted  # noqa: F401

MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 200
MOV = b"\x00\x00\x00\x14ftypqt  " + b"\x00" * 200
WEBM = b"\x1a\x45\xdf\xa3" + b"\x00" * 200


def upload_photo(shop, headers, content=None, content_type="image/jpeg", url=LILY):
    return shop.client.post(
        f"{url}/photos",
        headers=headers,
        files={"file": ("plant.jpg", content or photo(400, 300), content_type)},
    )


def photo_id(shop, headers):
    response = upload_photo(shop, headers)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def start_video(shop, headers, content_type="video/mp4", size=len(MP4)):
    return shop.client.post(
        f"{LILY}/videos", headers=headers, json={"content_type": content_type, "size_bytes": size}
    )


def send(shop, ticket, content):
    return shop.client.post(
        ticket["url"], data=ticket["fields"], files={"file": ("v.mp4", content, "video/mp4")}
    )


def video_id(shop, headers, content=MP4):
    ticket = start_video(shop, headers).json()
    assert send(shop, ticket, content).status_code == 204
    done = shop.client.post(f"{REVIEWS}/uploads/{ticket['id']}/done", headers=headers)
    assert done.status_code == 200, done.text
    return ticket["id"]


def stored(folder):
    return sorted(p for p in folder.rglob("*") if p.is_file())


# ---------------------------------------------------------------- photos


def test_a_photo_is_shrunk_and_stored_privately(shop, asha, private_media):
    _, headers, _ = asha

    response = upload_photo(shop, headers, photo(4000, 3000))

    assert response.status_code == 201, response.text
    body = response.json()
    assert (body["kind"], body["content_type"], body["width"]) == ("photo", "image/webp", 1600)
    [file] = stored(private_media)
    assert file.suffix == ".webp" and file.parts[-4] == "photos"
    # Not where the site's own photos are served from.
    assert not str(body["url"]).startswith(settings.MEDIA_URL + "/")


def test_where_a_photo_was_taken_is_dropped(shop, asha, private_media):
    _, headers, _ = asha
    exif = Image.Exif()
    exif[0x8825] = {1: "N", 2: (13.0, 4.0, 57.0)}
    exif[0x010F] = "Phone"
    buffer = io.BytesIO()
    Image.new("RGB", (60, 60), "green").save(buffer, format="JPEG", exif=exif)
    assert Image.open(io.BytesIO(buffer.getvalue())).getexif()

    assert upload_photo(shop, headers, buffer.getvalue()).status_code == 201

    [file] = stored(private_media)
    assert not Image.open(file).getexif()


@pytest.mark.parametrize(
    "content, content_type, status, code",
    [
        (b"not a photo", "image/jpeg", 422, "not_a_photo"),
        (b"%PDF-1.4", "application/pdf", 415, "not_a_photo"),
        (b"<svg/>", "image/svg+xml", 415, "not_a_photo"),
    ],
)
def test_only_photos(shop, asha, private_media, content, content_type, status, code):
    _, headers, _ = asha
    refused = upload_photo(shop, headers, content, content_type)
    assert (refused.status_code, detail(refused)["code"]) == (status, code)
    assert stored(private_media) == [] and shop.db.query(ReviewMedia).count() == 0


def test_only_for_a_plant_they_have(shop, asha, customer, private_media):
    _, headers, _ = asha
    _, other = customer(email="ravi@example.com", phone="+919812345678")
    assert upload_photo(shop, headers, url=f"{REVIEWS}/plants/zz-plant").status_code == 409
    assert upload_photo(shop, other).status_code == 409
    assert start_video(shop, other).status_code == 409
    assert upload_photo(shop, {}).status_code == 401
    assert stored(private_media) == []


def test_nobody_can_fill_the_storage(shop, asha, monkeypatch):
    _, headers, _ = asha
    monkeypatch.setattr(review_media, "MAX_UNPOSTED", 2)
    photo_id(shop, headers), photo_id(shop, headers)
    refused = upload_photo(shop, headers)
    assert (refused.status_code, detail(refused)["code"]) == (409, "too_many_uploads")


def test_live_without_a_private_bucket_takes_no_files(shop, asha, monkeypatch, private_media):
    """The shop's other bucket is public, so there would be nowhere safe to put one."""
    _, headers, _ = asha
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "S3_BUCKET", "public-photos")
    monkeypatch.setattr(settings, "S3_PUBLIC_BASE_URL", "https://public.example.com")
    for refused in (upload_photo(shop, headers), start_video(shop, headers)):
        assert (refused.status_code, detail(refused)["code"]) == (503, "media_unavailable")
    assert stored(private_media) == []
    # The stars and the words still get through.
    posted(shop, headers)


# ---------------------------------------------------------------- video


@pytest.mark.parametrize("content", [MP4, MOV, WEBM])
def test_a_video_goes_straight_to_storage(shop, asha, private_media, content):
    _, headers, _ = asha
    media_id = video_id(shop, headers, content)
    form = posted(shop, headers, media=[media_id])
    assert [m["kind"] for m in form["review"]["media"]] == ["video"]
    [file] = stored(private_media)
    assert file.read_bytes() == content and file.parts[-4] == "videos"


def test_something_that_is_not_a_video_is_refused(shop, asha):
    _, headers, _ = asha
    ticket = start_video(shop, headers).json()
    send(shop, ticket, b"<html>hello</html>")
    refused = shop.client.post(f"{REVIEWS}/uploads/{ticket['id']}/done", headers=headers)
    assert (refused.status_code, detail(refused)["code"]) == (422, "not_a_video")
    assert post(shop, headers, media=[ticket["id"]]).status_code == 409


def test_a_video_that_never_arrived_is_refused(shop, asha):
    _, headers, _ = asha
    ticket = start_video(shop, headers).json()
    refused = shop.client.post(f"{REVIEWS}/uploads/{ticket['id']}/done", headers=headers)
    assert (refused.status_code, detail(refused)["code"]) == (409, "not_uploaded")


def test_a_video_too_large_or_of_another_kind(shop, asha, monkeypatch):
    _, headers, _ = asha
    monkeypatch.setattr(settings, "REVIEW_MAX_VIDEO_MB", 1)
    refused = start_video(shop, headers, size=2 * 1024 * 1024)
    assert (refused.status_code, detail(refused)["code"]) == (413, "video_too_large")
    assert "1 MB" in detail(refused)["message"]
    assert start_video(shop, headers, content_type="video/x-msvideo").status_code == 415
    # Saying it is small and sending a large one doesn't work either.
    ticket = start_video(shop, headers, size=10).json()
    assert send(shop, ticket, MP4 + b"0" * (1024 * 1024)).status_code == 413


def test_a_ticket_is_for_one_file_only(shop, asha):
    _, headers, _ = asha
    ticket = start_video(shop, headers).json()
    for token in ("", "nonsense", ticket["fields"]["token"] + "x"):
        refused = shop.client.post(
            ticket["url"], data={"token": token}, files={"file": ("v.mp4", MP4, "video/mp4")}
        )
        assert refused.status_code in (403, 422)


def test_the_local_links_are_not_there_once_files_are_in_s3(shop, asha, monkeypatch):
    _, headers, _ = asha
    ticket = start_video(shop, headers).json()
    monkeypatch.setattr(settings, "REVIEW_S3_BUCKET", "private-reviews")
    monkeypatch.setattr(storage, "S3MediaStore", lambda: object())
    assert send(shop, ticket, MP4).status_code == 404
    assert shop.client.get("/api/v1/review-files?token=x").status_code == 404


def test_finishing_somebody_elses_video(shop, asha, customer):
    _, headers, _ = asha
    ticket = start_video(shop, headers).json()
    send(shop, ticket, MP4)
    _, other = customer(email="ravi@example.com", phone="+919812345678")
    assert shop.client.post(f"{REVIEWS}/uploads/{ticket['id']}/done", headers=other).status_code == 404
    assert shop.client.delete(f"{REVIEWS}/uploads/{ticket['id']}", headers=other).status_code == 404


# ---------------------------------------------------------------- private


def test_a_file_opens_only_with_its_link(shop, asha):
    _, headers, _ = asha
    posted(shop, headers, media=[photo_id(shop, headers)])
    [review] = listed(shop)
    url = review["media"][0]["url"]

    shown = shop.client.get(url)
    assert shown.status_code == 200
    assert shown.headers["content-type"] == "image/webp"
    assert shown.headers["cache-control"] == "private, no-store"

    assert shop.client.get(url + "x").status_code == 403
    assert shop.client.get("/api/v1/review-files").status_code == 422
    media = shop.db.scalar(select(ReviewMedia))
    assert media.storage_key not in shown.headers.get("content-disposition", "")
    # Publishing the review doesn't put the file anywhere public.
    decide(shop, review, "published")
    assert shop.client.get(f"/media/{media.storage_key}").status_code == 404


def test_a_link_runs_out(shop, asha, monkeypatch):
    _, headers, _ = asha
    monkeypatch.setattr(storage, "VIEW_FOR", timedelta(seconds=-1))
    posted(shop, headers, media=[photo_id(shop, headers)])
    [review] = listed(shop)
    assert shop.client.get(review["media"][0]["url"]).status_code == 403


def test_a_link_is_not_a_sign_in(shop, asha):
    _, headers, _ = asha
    posted(shop, headers, media=[photo_id(shop, headers)])
    [review] = listed(shop)
    token = review["media"][0]["url"].split("token=")[1]
    bearer = {"Authorization": f"Bearer {token}"}
    assert shop.client.get("/api/v1/reviews", headers=bearer).status_code == 401
    assert shop.client.get(REVIEWS, headers=bearer).status_code == 401


def test_a_sign_in_is_not_a_link(shop, asha):
    _, headers, _ = asha
    for who in (headers, shop.admin):
        token = who["Authorization"].split()[1]
        assert shop.client.get(f"/api/v1/review-files?token={token}").status_code == 403


# ---------------------------------------------------------------- attaching


def test_photos_keep_the_order_they_were_put_in(shop, asha):
    _, headers, _ = asha
    a, b, c = (photo_id(shop, headers) for _ in range(3))
    form = posted(shop, headers, media=[c, a, b])
    assert [m["id"] for m in form["review"]["media"]] == [c, a, b]
    form = posted(shop, headers, media=[a, b, c])
    assert [m["id"] for m in form["review"]["media"]] == [a, b, c]


def test_no_more_than_a_review_holds(shop, asha, monkeypatch):
    _, headers, _ = asha
    monkeypatch.setattr(settings, "REVIEW_MAX_PHOTOS", 1)
    two = [photo_id(shop, headers) for _ in range(2)]
    assert detail(post(shop, headers, media=two))["code"] == "too_many_photos"
    videos = [video_id(shop, headers) for _ in range(2)]
    assert detail(post(shop, headers, media=videos))["code"] == "too_many_videos"
    posted(shop, headers, media=[two[0], videos[0]])


def test_only_their_own_files(shop, asha, customer):
    _, headers, _ = asha
    user, other = customer(email="ravi@example.com", phone="+919812345678")
    mine = photo_id(shop, headers)
    from tests.test_orders import placed
    from tests.test_reviews import deliver

    deliver(shop, placed(shop, user, other))
    refused = post(shop, other, media=[mine])
    assert (refused.status_code, detail(refused)["code"]) == (409, "media_missing")
    assert post(shop, headers, media=["made-up"]).status_code == 409
    # And one still uploading isn't there yet.
    ticket = start_video(shop, headers).json()
    assert post(shop, headers, media=[ticket["id"]]).status_code == 409


def test_a_changed_photo_goes_back_to_the_shop(shop, asha):
    _, headers, _ = asha
    posted(shop, headers, media=[photo_id(shop, headers)])
    [review] = listed(shop)
    decide(shop, review, "published")
    posted(shop, headers, media=[photo_id(shop, headers)])
    assert listed(shop)[0]["status"] == "pending"


def test_taking_one_out_before_posting(shop, asha):
    _, headers, _ = asha
    media_id = photo_id(shop, headers)
    assert shop.client.delete(f"{REVIEWS}/uploads/{media_id}", headers=headers).status_code == 204
    assert post(shop, headers, media=[media_id]).status_code == 409


def test_one_already_posted_stays_until_the_review_is_saved_without_it(shop, asha):
    _, headers, _ = asha
    media_id = photo_id(shop, headers)
    posted(shop, headers, media=[media_id])
    refused = shop.client.delete(f"{REVIEWS}/uploads/{media_id}", headers=headers)
    assert (refused.status_code, detail(refused)["code"]) == (409, "already_posted")
    assert posted(shop, headers, media=[])["review"]["media"] == []


# ---------------------------------------------------------------- nothing left behind


def test_unwanted_files_are_deleted(shop, asha, private_media):
    _, headers, _ = asha
    kept, taken_out, abandoned = (photo_id(shop, headers) for _ in range(3))
    posted(shop, headers, media=[kept, taken_out])
    posted(shop, headers, media=[kept])
    assert len(stored(private_media)) == 3

    # Taken out: at once. Uploaded and not posted: it may still be, for a day.
    assert review_media.sweep(shop.db) == 1
    assert len(stored(private_media)) == 2
    tomorrow = datetime.now(timezone.utc) + timedelta(hours=25)
    assert review_media.sweep(shop.db, tomorrow) == 1

    [left] = shop.db.scalars(select(ReviewMedia)).all()
    assert left.public_id == kept
    [file] = stored(private_media)
    assert file.name in left.storage_key
    assert review_media.sweep(shop.db, tomorrow) == 0


def test_deleting_the_account_deletes_the_files(shop, asha, private_media):
    _, headers, _ = asha
    posted(shop, headers, media=[photo_id(shop, headers), video_id(shop, headers)])
    photo_id(shop, headers)
    shop.client.request("DELETE", f"{ACCOUNT}/me", headers=headers, json={"confirm": "DELETE"})
    assert review_media.sweep(shop.db) == 3
    assert stored(private_media) == [] and shop.db.query(ReviewMedia).count() == 0


def test_a_file_storage_will_not_delete_is_tried_again(shop, asha, monkeypatch, private_media):
    _, headers, _ = asha
    shop.client.delete(f"{REVIEWS}/uploads/{photo_id(shop, headers)}", headers=headers)

    def refuse(self, key):
        raise StorageError("no")

    with monkeypatch.context() as patched:
        patched.setattr(storage.LocalMediaStore, "delete", refuse)
        assert review_media.sweep(shop.db) == 0
    # Its row is still there to say which file, so it isn't lost.
    assert shop.db.query(ReviewMedia).count() == 1
    assert review_media.sweep(shop.db) == 1
    assert stored(private_media) == []


def test_a_photo_storage_would_not_take(shop, asha, monkeypatch):
    _, headers, _ = asha

    def refuse(self, key, data, content_type):
        raise StorageError("no")

    monkeypatch.setattr(storage.LocalMediaStore, "save", refuse)
    refused = upload_photo(shop, headers)
    assert (refused.status_code, detail(refused)["code"]) == (502, "storage_failed")


# ---------------------------------------------------------------- the private bucket


class FakeS3:
    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        def call(*args, **kwargs):
            self.calls.append((name, args, kwargs))
            if name == "generate_presigned_post":
                return {"url": "https://b.s3.example/", "fields": {"key": kwargs["Key"]}}
            return "https://b.s3.example/signed"

        return call


@pytest.fixture
def s3(monkeypatch):
    fake = FakeS3()
    monkeypatch.setattr(settings, "REVIEW_S3_BUCKET", "private-reviews")
    monkeypatch.setattr(settings, "S3_BUCKET", "public-photos")
    monkeypatch.setattr("app.services.reviews.storage.boto3.client", lambda *a, **k: fake)
    return fake


def test_s3_takes_only_the_file_it_was_told_to(s3):
    key = storage.new_key("video", ".mp4")
    storage.get_media_store().ticket(key, "video/mp4", 1000)
    [(_, _, call)] = s3.calls
    assert (call["Bucket"], call["Key"]) == ("private-reviews", key)
    assert ["content-length-range", 1, 1000] in call["Conditions"]
    assert {"Content-Type": "video/mp4"} in call["Conditions"]


def test_everything_goes_to_the_private_bucket(s3):
    store = storage.get_media_store()
    key = storage.new_key("photo", ".webp")
    store.save(key, b"x", "image/webp")
    store.view_url(key, "image/webp")
    store.delete(key)
    buckets = [kw.get("Bucket") or kw["Params"]["Bucket"] for _, _, kw in s3.calls]
    assert buckets == ["private-reviews"] * 3
    # And never marked readable by anyone.
    assert all("ACL" not in kw for _, _, kw in s3.calls)


def test_live_without_a_private_bucket_there_is_no_store(monkeypatch):
    """Not the public bucket, and not the server's own disk."""
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "S3_BUCKET", "public-photos")
    monkeypatch.setattr(settings, "S3_PUBLIC_BASE_URL", "https://public.example.com")
    with pytest.raises(storage.StorageUnavailable):
        storage.get_media_store()


@pytest.mark.parametrize("key", ["../secrets", "photos/2026/12/../../x.webp", "/etc/passwd", "photos/x.webp"])
def test_a_key_cannot_climb_out_of_the_folder(key):
    with pytest.raises(StorageError):
        storage.LocalMediaStore().path(key)
