import re
import uuid
from pathlib import Path
from urllib.parse import quote

import boto3
import httpx
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import settings

# What save() writes: uuid4().hex, then the extension.
_OBJECT_NAME = re.compile(r"[0-9a-f]{32}\.[A-Za-z0-9]{1,8}")

# Supabase returns at most this many objects per listing request.
_LIST_PAGE = 100


class StorageError(RuntimeError):
    pass


class S3Storage:
    """Plant photos in an S3 bucket. The public address is S3_PUBLIC_BASE_URL."""

    def __init__(self) -> None:
        self.bucket = settings.S3_BUCKET
        self.public_base = settings.S3_PUBLIC_BASE_URL.rstrip("/")
        self.prefix = settings.S3_PREFIX.strip("/")
        kwargs: dict[str, str] = {"region_name": settings.AWS_REGION}
        # Empty keys mean "use the machine role" (an EC2 instance profile).
        # A laptop has no role, so the keys from .env are passed through.
        if settings.AWS_ACCESS_KEY_ID and settings.AWS_SECRET_ACCESS_KEY:
            kwargs["aws_access_key_id"] = settings.AWS_ACCESS_KEY_ID
            kwargs["aws_secret_access_key"] = settings.AWS_SECRET_ACCESS_KEY
        self.client = boto3.client("s3", **kwargs)

    def _object_key(self, name: str) -> str:
        return f"{self.prefix}/{name}" if self.prefix else name

    def save(self, data: bytes, extension: str, content_type: str) -> str:
        name = f"{uuid.uuid4().hex}{extension}"
        key = self._object_key(name)
        try:
            self.client.put_object(
                Bucket=self.bucket,
                Key=key,
                Body=data,
                ContentType=content_type,
                CacheControl="public, max-age=31536000, immutable",
            )
        except (BotoCoreError, ClientError) as exc:
            raise StorageError(f"Could not store the photo on S3: {exc}") from exc
        return f"{self.public_base}/{key}"

    def delete(self, url: str) -> None:
        name = _own_object_name(url, f"{self.public_base}/{self._object_key('')}")
        if name is None:
            return
        try:
            self.client.delete_object(Bucket=self.bucket, Key=self._object_key(name))
        except (BotoCoreError, ClientError) as exc:
            raise StorageError(f"Could not delete {name} from S3: {exc}") from exc


class LocalStorage:
    """Development only — most hosts wipe the container disk on redeploy."""

    def save(self, data: bytes, extension: str, content_type: str) -> str:
        name = f"{uuid.uuid4().hex}{extension}"
        root = Path(settings.MEDIA_ROOT)
        root.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(data)
        return f"{settings.MEDIA_URL}/{name}"

    def delete(self, url: str) -> None:
        name = _own_object_name(url, f"{settings.MEDIA_URL}/")
        if name is None:
            return
        Path(settings.MEDIA_ROOT, name).unlink(missing_ok=True)


class SupabaseStorage:
    """
    Supabase Storage over its REST API.

    Deliberately not using the supabase client library — this is one HTTP POST
    and one URL to build, and the library pulls in a large dependency tree.
    """

    def __init__(self) -> None:
        self.base = settings.SUPABASE_URL.rstrip("/")
        self.bucket = settings.SUPABASE_BUCKET
        self.key = settings.SUPABASE_SERVICE_KEY

    def _check_key(self) -> None:
        # Supabase hands out two keys. The publishable one is meant for
        # browsers and is blocked by row-level security, so an upload fails
        # with "new row violates row-level security policy". Name the real
        # problem instead of passing that through.
        if self.key.startswith("sb_publishable_"):
            raise StorageError(
                "SUPABASE_SERVICE_KEY is Supabase's publishable key, which cannot "
                "write to storage. Use a secret key (sb_secret_...) from "
                "Project Settings -> API Keys."
            )

    def _auth_headers(self) -> dict[str, str]:
        # New secret keys (sb_secret_...) aren't JWTs and belong only in `apikey`;
        # sending one as a Bearer token fails JWT verification. The legacy
        # service_role key is a JWT and is sent both ways.
        headers = {"apikey": self.key}
        if self.key.startswith("eyJ"):
            headers["Authorization"] = f"Bearer {self.key}"
        return headers

    def save(self, data: bytes, extension: str, content_type: str) -> str:
        self._check_key()
        name = f"{uuid.uuid4().hex}{extension}"
        url = f"{self.base}/storage/v1/object/{self.bucket}/{name}"

        try:
            response = httpx.post(
                url,
                content=data,
                headers={
                    **self._auth_headers(),
                    "Content-Type": content_type,
                    "cache-control": "public, max-age=31536000, immutable",
                },
                timeout=30,
            )
        except httpx.HTTPError as exc:
            raise StorageError(f"Could not reach Supabase Storage: {exc}") from exc

        if response.status_code >= 400:
            raise StorageError(
                f"Supabase Storage rejected the upload ({response.status_code}): "
                f"{response.text[:200]}"
            )

        # Bucket must be public for these URLs to resolve.
        return f"{self.base}/storage/v1/object/public/{self.bucket}/{name}"

    def delete(self, url: str) -> None:
        name = _own_object_name(
            url, f"{self.base}/storage/v1/object/public/{self.bucket}/"
        )
        if name is None:
            return

        self._check_key()
        try:
            response = httpx.delete(
                f"{self.base}/storage/v1/object/{self.bucket}/{name}",
                headers=self._auth_headers(),
                timeout=30,
            )
        except httpx.HTTPError as exc:
            raise StorageError(f"Could not reach Supabase Storage: {exc}") from exc

        # 404 means it is already gone, which is the outcome we wanted.
        if response.status_code >= 400 and response.status_code != 404:
            raise StorageError(
                f"Supabase Storage refused to delete {name} "
                f"({response.status_code}): {response.text[:200]}"
            )

    def list_objects(self, prefix: str = "") -> dict[str, int | None]:
        """
        Every object in the bucket, as {name: size in bytes}. Used by the backup.

        Uploads are flat, but the dashboard lets anyone create folders, so
        those are followed rather than silently left out of the copy.
        """
        self._check_key()
        found: dict[str, int | None] = {}
        offset = 0

        while True:
            try:
                response = httpx.post(
                    f"{self.base}/storage/v1/object/list/{self.bucket}",
                    json={
                        "prefix": prefix,
                        "limit": _LIST_PAGE,
                        "offset": offset,
                        "sortBy": {"column": "name", "order": "asc"},
                    },
                    headers=self._auth_headers(),
                    timeout=30,
                )
            except httpx.HTTPError as exc:
                raise StorageError(f"Could not reach Supabase Storage: {exc}") from exc

            if response.status_code >= 400:
                raise StorageError(
                    f"Supabase Storage refused to list the bucket "
                    f"({response.status_code}): {response.text[:200]}"
                )

            page = response.json()
            for entry in page:
                name = f"{prefix}{entry['name']}"
                if entry.get("id") is None:
                    # A folder has no id of its own.
                    found.update(self.list_objects(f"{name}/"))
                else:
                    found[name] = (entry.get("metadata") or {}).get("size")

            if len(page) < _LIST_PAGE:
                return found
            offset += _LIST_PAGE

    def download(self, name: str) -> bytes:
        self._check_key()
        try:
            response = httpx.get(
                f"{self.base}/storage/v1/object/{self.bucket}/{quote(name)}",
                headers=self._auth_headers(),
                timeout=60,
            )
        except httpx.HTTPError as exc:
            raise StorageError(f"Could not reach Supabase Storage: {exc}") from exc

        if response.status_code >= 400:
            raise StorageError(
                f"Supabase Storage refused to send {name} "
                f"({response.status_code}): {response.text[:200]}"
            )
        return response.content


def _own_object_name(url: str, prefix: str) -> str | None:
    """
    The object this URL names, but only if we are the ones who stored it.

    A plant's image URL is whatever was saved on it, and an admin can paste
    any address into that field, so this matches the exact shape `save()`
    writes — a uuid4 and an extension — instead of trying to guess which
    stray characters would be dangerous in a path. Anything else is left
    alone, which at worst leaves a file nobody reads.
    """
    if not url.startswith(prefix):
        return None

    name = url[len(prefix) :]
    return name if _OBJECT_NAME.fullmatch(name) else None


def get_storage():
    if settings.uses_s3_storage:
        return S3Storage()
    if settings.uses_supabase_storage:
        return SupabaseStorage()
    return LocalStorage()
