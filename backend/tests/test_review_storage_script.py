"""scripts/review_storage.py: it looks before it touches, and the bucket it makes is private."""

import pytest
from botocore.exceptions import ClientError

from app.core.config import settings
from scripts import review_storage


class Bucket:
    """S3, as far as the script can tell."""

    def __init__(self):
        self.made = False
        self.set = {}

    def _need(self, name, code):
        if name not in self.set:
            raise ClientError({"Error": {"Code": code}}, name)
        return self.set[name]

    def head_bucket(self, Bucket):
        if not self.made:
            raise ClientError({"Error": {"Code": "404"}}, "HeadBucket")
        return {}

    def create_bucket(self, Bucket, **extra):
        self.made = True
        self.set["region"] = extra

    def get_public_access_block(self, Bucket):
        return {"PublicAccessBlockConfiguration": self._need("access", "NoSuchPublicAccessBlockConfiguration")}

    def put_public_access_block(self, Bucket, PublicAccessBlockConfiguration):
        self.set["access"] = PublicAccessBlockConfiguration

    def get_bucket_cors(self, Bucket):
        return {"CORSRules": self._need("cors", "NoSuchCORSConfiguration")}

    def put_bucket_cors(self, Bucket, CORSConfiguration):
        self.set["cors"] = CORSConfiguration["CORSRules"]

    def get_bucket_lifecycle_configuration(self, Bucket):
        return {"Rules": self._need("rules", "NoSuchLifecycleConfiguration")}

    def put_bucket_lifecycle_configuration(self, Bucket, LifecycleConfiguration):
        self.set["rules"] = LifecycleConfiguration["Rules"]


@pytest.fixture
def s3(monkeypatch):
    monkeypatch.setattr(settings, "REVIEW_S3_BUCKET", "shop-reviews")
    monkeypatch.setattr(settings, "S3_BUCKET", "shop-photos")
    monkeypatch.setattr(settings, "AWS_REGION", "ap-south-1")
    return Bucket()


def test_looking_changes_nothing(s3):
    assert review_storage.main([], s3) == 1
    assert not s3.made and s3.set == {}


def test_applying_makes_a_private_bucket(s3):
    assert review_storage.main(["--apply"], s3) == 0
    assert all(s3.set["access"].values()) and len(s3.set["access"]) == 4
    [rule] = s3.set["cors"]
    assert rule["AllowedMethods"] == ["POST"]
    assert "*" not in rule["AllowedOrigins"]
    assert s3.set["region"] == {"CreateBucketConfiguration": {"LocationConstraint": "ap-south-1"}}
    # And then there is nothing left to do.
    assert review_storage.main([], s3) == 0


def test_never_the_public_bucket(s3, monkeypatch):
    monkeypatch.setattr(settings, "REVIEW_S3_BUCKET", "shop-photos")
    assert review_storage.main(["--apply"], s3) == 1
    monkeypatch.setattr(settings, "REVIEW_S3_BUCKET", "")
    assert review_storage.main(["--apply"], s3) == 1
    assert not s3.made
