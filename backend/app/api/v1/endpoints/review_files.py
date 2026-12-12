"""
Development's stand-in for the private bucket, under /api/v1/review-files.

With S3 a phone uploads a video to the bucket and the dashboard shows files from
it, both through signed links, and neither route here exists (404). Without it,
files are in a folder on this machine, and these two routes are the links: the
token in them, signed here, names the one file and runs out.
"""

from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile, status
from fastapi.responses import FileResponse

from app.services.reviews import storage
from app.services.storage import StorageError

router = APIRouter()


def _local_store() -> storage.LocalMediaStore:
    try:
        store = storage.get_media_store()
    except StorageError:
        store = None
    if not isinstance(store, storage.LocalMediaStore):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")
    return store


@router.post("", status_code=status.HTTP_204_NO_CONTENT)
def upload(token: Annotated[str, Form()], file: UploadFile = File(...)):
    store = _local_store()
    claims = storage.read_token(token, storage.UPLOAD_TOKEN)
    if claims is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not allowed")
    content = file.file.read(claims["max"] + 1)
    if len(content) > claims["max"]:
        raise HTTPException(status_code=413, detail="Too large")
    store.save(claims["key"], content, file.content_type or "")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("")
def view(token: str):
    store = _local_store()
    claims = storage.read_token(token, storage.VIEW_TOKEN)
    if claims is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not allowed")
    if store.size(claims["key"]) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")
    return FileResponse(
        store.path(claims["key"]),
        media_type=claims["ct"],
        headers={"Cache-Control": "private, no-store"},
    )
