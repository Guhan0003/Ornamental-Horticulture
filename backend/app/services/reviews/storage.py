"""
Where customers' photos and videos are kept: private, until the shop says otherwise.

A plant's photo is public the moment it is uploaded, and lives in S3_BUCKET,
where anyone may read any file (app/services/storage.py). A customer's is not:
it waits for the shop to read the review, and may never be published at all. So
it goes to a bucket of its own, REVIEW_S3_BUCKET, that answers only signed links
that run out. In development it goes to a folder that isn't served.

    photos/2026/12/<32 hex>.webp
    videos/2026/12/<32 hex>.mp4

The path holds the kind and the month, never a name, an order or a customer.

A photo comes through this server, to be shrunk and have its location removed.
A video is far too big for that: the phone sends it straight to the bucket, with
a ticket from here that says exactly which file, what type and how large.
"""

import re
import uuid
from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import NamedTuple

import boto3
import jwt
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import settings
from app.core.security import ALGORITHM
from app.services.storage import StorageError

# How long the shop's screen may show a file before it must ask for a new link.
VIEW_FOR = timedelta(hours=1)
# How long a phone has to start sending a video.
UPLOAD_WITHIN = timedelta(minutes=30)

_KEY = re.compile(r"(photos|videos)/\d{4}/\d{2}/[0-9a-f]{32}\.[a-z0-9]{2,5}")

# Kept apart from the sign-in tokens by "typ": the admin's has none and the
# customer's says "customer" (app/core/security.py), so none can stand in for
# another.
UPLOAD_TOKEN = "review_upload"
VIEW_TOKEN = "review_view"


class StorageUnavailable(StorageError):
    """There is nowhere private to keep the file, so it must not be taken."""


class Ticket(NamedTuple):
    """How a phone sends a file: POST these fields, then the file, to this address."""

    url: str
    fields: dict[str, str]


def new_key(kind: str, extension: str, now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    return f"{kind}s/{now:%Y/%m}/{uuid.uuid4().hex}{extension}"


def is_key(key: str) -> bool:
    return bool(_KEY.fullmatch(key))


class MediaStore(ABC):
    """Every method names a file by its key. StorageError when it can't be done."""

    @abstractmethod
    def save(self, key: str, data: bytes, content_type: str) -> None: ...

    @abstractmethod
    def ticket(self, key: str, content_type: str, max_bytes: int) -> Ticket:
        """Leave for a phone to upload this one file, of this type, up to this size."""

    @abstractmethod
    def size(self, key: str) -> int | None:
        """How big the file is, or None when it isn't there."""

    @abstractmethod
    def head(self, key: str, count: int) -> bytes:
        """The file's first `count` bytes."""

    @abstractmethod
    def view_url(self, key: str, content_type: str) -> str:
        """A link that shows the file to whoever holds it, until VIEW_FOR is up."""

    @abstractmethod
    def delete(self, key: str) -> None:
        """Delete it. Already gone is not an error."""


class S3MediaStore(MediaStore):
    def __init__(self) -> None:
        self.bucket = settings.REVIEW_S3_BUCKET
        region = settings.AWS_REGION
        kwargs: dict = {
            "region_name": region,
            # The bucket's own regional address. Left to itself, boto3 signs links
            # for the global one, which redirects, and a browser's upload doesn't
            # survive the redirect.
            "endpoint_url": f"https://s3.{region}.amazonaws.com",
            "config": Config(signature_version="s3v4", s3={"addressing_style": "virtual"}),
        }
        # Empty keys mean the machine's own role, as in app/services/storage.py.
        if settings.AWS_ACCESS_KEY_ID and settings.AWS_SECRET_ACCESS_KEY:
            kwargs["aws_access_key_id"] = settings.AWS_ACCESS_KEY_ID
            kwargs["aws_secret_access_key"] = settings.AWS_SECRET_ACCESS_KEY
        self.client = boto3.client("s3", **kwargs)

    def save(self, key: str, data: bytes, content_type: str) -> None:
        try:
            self.client.put_object(
                Bucket=self.bucket, Key=key, Body=data, ContentType=content_type
            )
        except (BotoCoreError, ClientError) as exc:
            raise StorageError(f"Could not store {key} on S3: {exc}") from exc

    def ticket(self, key: str, content_type: str, max_bytes: int) -> Ticket:
        # S3 itself refuses a file that isn't this key, this type and this small.
        try:
            post = self.client.generate_presigned_post(
                Bucket=self.bucket,
                Key=key,
                Fields={"Content-Type": content_type},
                Conditions=[
                    {"Content-Type": content_type},
                    ["content-length-range", 1, max_bytes],
                ],
                ExpiresIn=int(UPLOAD_WITHIN.total_seconds()),
            )
        except (BotoCoreError, ClientError) as exc:
            raise StorageError(f"Could not sign an upload for {key}: {exc}") from exc
        return Ticket(post["url"], post["fields"])

    def size(self, key: str) -> int | None:
        try:
            return self.client.head_object(Bucket=self.bucket, Key=key)["ContentLength"]
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"):
                return None
            raise StorageError(f"Could not look at {key} on S3: {exc}") from exc
        except BotoCoreError as exc:
            raise StorageError(f"Could not look at {key} on S3: {exc}") from exc

    def head(self, key: str, count: int) -> bytes:
        try:
            answer = self.client.get_object(
                Bucket=self.bucket, Key=key, Range=f"bytes=0-{count - 1}"
            )
            return answer["Body"].read()
        except (BotoCoreError, ClientError) as exc:
            raise StorageError(f"Could not read {key} from S3: {exc}") from exc

    def view_url(self, key: str, content_type: str) -> str:
        try:
            return self.client.generate_presigned_url(
                "get_object",
                Params={
                    "Bucket": self.bucket,
                    "Key": key,
                    # What we know it to be, whatever it was uploaded as.
                    "ResponseContentType": content_type,
                    "ResponseContentDisposition": "inline",
                },
                ExpiresIn=int(VIEW_FOR.total_seconds()),
            )
        except (BotoCoreError, ClientError) as exc:
            raise StorageError(f"Could not sign a link to {key}: {exc}") from exc

    def delete(self, key: str) -> None:
        try:
            self.client.delete_object(Bucket=self.bucket, Key=key)
        except (BotoCoreError, ClientError) as exc:
            raise StorageError(f"Could not delete {key} from S3: {exc}") from exc


class LocalMediaStore(MediaStore):
    """
    Development only: a folder on this machine, reached through this API's own
    /review-files routes (endpoints/review_files.py) with a signed token, so the
    shop's pages upload and show files exactly as they do with S3.
    """

    def path(self, key: str) -> Path:
        # Keys are only ever ones new_key made, so nothing can climb out of the folder.
        if not is_key(key):
            raise StorageError(f"{key!r} is not a file of ours")
        return Path(settings.PRIVATE_MEDIA_ROOT) / key

    def save(self, key: str, data: bytes, content_type: str) -> None:
        path = self.path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def ticket(self, key: str, content_type: str, max_bytes: int) -> Ticket:
        token = _sign({"typ": UPLOAD_TOKEN, "key": key, "max": max_bytes}, UPLOAD_WITHIN)
        return Ticket(f"{settings.API_V1_PREFIX}/review-files", {"token": token})

    def size(self, key: str) -> int | None:
        path = self.path(key)
        return path.stat().st_size if path.is_file() else None

    def head(self, key: str, count: int) -> bytes:
        with self.path(key).open("rb") as file:
            return file.read(count)

    def view_url(self, key: str, content_type: str) -> str:
        token = _sign({"typ": VIEW_TOKEN, "key": key, "ct": content_type}, VIEW_FOR)
        return f"{settings.API_V1_PREFIX}/review-files?token={token}"

    def delete(self, key: str) -> None:
        self.path(key).unlink(missing_ok=True)


def _sign(claims: dict, good_for: timedelta) -> str:
    return jwt.encode(
        {**claims, "exp": datetime.now(timezone.utc) + good_for},
        settings.SECRET_KEY,
        algorithm=ALGORITHM,
    )


def read_token(token: str, kind: str) -> dict | None:
    """A local upload or view token's claims, or None for anything else or expired."""
    try:
        claims = jwt.decode(token, settings.SECRET_KEY, algorithms=[ALGORITHM])
    except jwt.PyJWTError:
        return None
    return claims if claims.get("typ") == kind and is_key(claims.get("key", "")) else None


def get_media_store() -> MediaStore:
    """
    The private bucket when there is one. Without it, this machine's disk in
    development and nothing in production: the shop's other bucket is public, and
    a file that has to stay private is refused rather than put there.
    """
    if settings.REVIEW_S3_BUCKET:
        return S3MediaStore()
    if settings.is_production:
        raise StorageUnavailable("REVIEW_S3_BUCKET is not set, so there is nowhere private.")
    return LocalMediaStore()


def media_available() -> bool:
    """Whether a review may have photos and a video at all."""
    return bool(settings.REVIEW_S3_BUCKET) or not settings.is_production
