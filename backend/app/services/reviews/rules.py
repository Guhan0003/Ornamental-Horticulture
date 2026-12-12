"""
The words and the limits reviews are held to, in one place.

Limits the shop may want to change without a deploy (how many photos, how long a
video) are settings (app/core/config.py); the rest are here. The customer's form
is told both by the API (`limits`), so the numbers are never written twice.
"""

from fastapi import HTTPException

from app.core.config import settings
from app.services.images import ACCEPTED_TYPES

# A review's status. Nobody but the shop sees one that isn't PUBLISHED.
PENDING = "pending"
PUBLISHED = "published"
HIDDEN = "hidden"

FROM_ORDER = "order"

PHOTO = "photo"
VIDEO = "video"

UPLOADING = "uploading"
READY = "ready"

MAX_BODY = 2000
MAX_VIDEOS = 1

PHOTO_TYPES = frozenset(ACCEPTED_TYPES)
# Before it is shrunk. The phone shrinks it first, so this is rarely reached.
MAX_PHOTO_BYTES = 15 * 1024 * 1024

# What phones record, and the ending each is stored with.
VIDEO_TYPES = {
    "video/mp4": ".mp4",
    "video/quicktime": ".mov",
    "video/webm": ".webm",
}


def max_video_bytes() -> int:
    return settings.REVIEW_MAX_VIDEO_MB * 1024 * 1024


def looks_like_video(head: bytes) -> bool:
    """
    Whether a file's first bytes are a video's, whatever it claims to be.

    MP4 and MOV name their first box four bytes in; WebM starts with the EBML
    mark. It is a check that the file is a video at all, not that it will play.
    """
    if head[:4] == b"\x1a\x45\xdf\xa3":
        return True
    return head[4:8] in (b"ftyp", b"moov", b"mdat", b"wide", b"free", b"skip")


def refuse(status_code: int, code: str, message: str) -> HTTPException:
    """A refusal the shop's pages can act on (`code`) and show (`message`)."""
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})
