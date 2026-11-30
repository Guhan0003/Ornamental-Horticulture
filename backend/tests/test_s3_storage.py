from app.core.config import settings
from app.services.storage import S3Storage, get_storage


class _FakeS3:
    def __init__(self):
        self.puts = []
        self.deletes = []

    def put_object(self, **kwargs):
        self.puts.append(kwargs)

    def delete_object(self, **kwargs):
        self.deletes.append(kwargs)


def test_a_new_photo_is_stored_on_s3_and_the_public_url_is_returned(monkeypatch):
    fake = _FakeS3()
    monkeypatch.setattr(settings, "S3_BUCKET", "photos")
    monkeypatch.setattr(settings, "S3_PREFIX", "images")
    monkeypatch.setattr(settings, "S3_PUBLIC_BASE_URL", "https://photos.s3.ap-south-1.amazonaws.com/")
    monkeypatch.setattr(settings, "AWS_REGION", "ap-south-1")
    monkeypatch.setattr(settings, "AWS_ACCESS_KEY_ID", "")
    monkeypatch.setattr(settings, "AWS_SECRET_ACCESS_KEY", "")
    monkeypatch.setattr("app.services.storage.boto3.client", lambda *args, **kwargs: fake)

    url = S3Storage().save(b"data", ".webp", "image/webp")

    assert url.startswith("https://photos.s3.ap-south-1.amazonaws.com/")
    assert url.endswith(".webp")
    stored = fake.puts[0]
    assert stored["Bucket"] == "photos"
    assert stored["Key"] == "images/" + url.rsplit("/", 1)[-1]
    assert stored["ContentType"] == "image/webp"
    assert stored["Body"] == b"data"


def test_only_a_photo_we_stored_is_deleted(monkeypatch):
    fake = _FakeS3()
    monkeypatch.setattr(settings, "S3_BUCKET", "photos")
    monkeypatch.setattr(settings, "S3_PREFIX", "images")
    monkeypatch.setattr(settings, "S3_PUBLIC_BASE_URL", "https://photos.s3.ap-south-1.amazonaws.com")
    monkeypatch.setattr(settings, "AWS_ACCESS_KEY_ID", "")
    monkeypatch.setattr(settings, "AWS_SECRET_ACCESS_KEY", "")
    monkeypatch.setattr("app.services.storage.boto3.client", lambda *args, **kwargs: fake)
    storage = S3Storage()

    storage.delete("https://photos.s3.ap-south-1.amazonaws.com/images/" + "a" * 32 + ".webp")
    storage.delete("https://example.com/someone-elses.webp")

    assert len(fake.deletes) == 1
    assert fake.deletes[0]["Key"] == "images/" + "a" * 32 + ".webp"


def test_s3_is_chosen_ahead_of_supabase(monkeypatch):
    monkeypatch.setattr(settings, "S3_BUCKET", "photos")
    monkeypatch.setattr(settings, "S3_PUBLIC_BASE_URL", "https://photos.s3.ap-south-1.amazonaws.com")
    monkeypatch.setattr(settings, "SUPABASE_URL", "https://x.supabase.co")
    monkeypatch.setattr(settings, "SUPABASE_SERVICE_KEY", "sb_secret_example")
    monkeypatch.setattr(settings, "AWS_ACCESS_KEY_ID", "")
    monkeypatch.setattr(settings, "AWS_SECRET_ACCESS_KEY", "")
    monkeypatch.setattr("app.services.storage.boto3.client", lambda *args, **kwargs: _FakeS3())

    assert isinstance(get_storage(), S3Storage)
