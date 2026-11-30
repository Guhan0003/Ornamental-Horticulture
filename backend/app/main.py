from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware

from app.api.v1.router import build_api_router
from app.core.config import settings

# The schema is managed by Alembic: run `alembic upgrade head` before starting.

# Nothing this API serves is meant to be framed, content-type sniffed, or used
# as a referrer source.
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
}


class SecurityHeaders(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        response = await call_next(request)
        for header, value in SECURITY_HEADERS.items():
            response.headers.setdefault(header, value)
        return response


def create_app() -> FastAPI:
    # The interactive docs are a map of the admin API. Useful while building,
    # nothing a visitor needs, so they are development-only.
    hidden_docs = (
        {"docs_url": None, "redoc_url": None, "openapi_url": None}
        if settings.is_production
        else {}
    )

    app = FastAPI(
        title=settings.PROJECT_NAME,
        version="0.1.0",
        description="Backend for the QR-code plant pages.",
        **hidden_docs,
    )

    app.add_middleware(SecurityHeaders)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        # Preview deployments get a fresh hostname each push, so they are
        # matched by pattern rather than listed.
        allow_origin_regex=settings.CORS_ORIGIN_REGEX or None,
        # Credentialed requests only with customer accounts on: a customer's
        # refresh token is an HttpOnly cookie, and the browser sends it, and lets
        # the shop read the answer, only if CORS allows credentials. That is safe
        # because the origins above are an explicit list and a pattern for our
        # own previews, never "*". The admin dashboard is untouched: it still
        # signs in with a bearer token it keeps itself and sends no cookie.
        # With accounts off this stays False, so the live shop is unchanged.
        allow_credentials=settings.ACCOUNTS_ENABLED,
        # PUT only with accounts on: the cart and a plant's sizes are set with it,
        # and nothing else is. Off, the answer is exactly what it always was.
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"]
        + (["PUT"] if settings.ACCOUNTS_ENABLED else []),
        # The only two the site ever sets. A photo upload sends multipart, whose
        # content type the browser counts as simple and does not ask about.
        allow_headers=["Authorization", "Content-Type"],
        # Headers the account pages read from an answer: how long to wait after
        # too many codes, and the file name of a data download. A browser hides
        # every other header of a cross-site answer unless it is listed here.
        # Accounts only, so with them off the live shop's answers are unchanged.
        expose_headers=(
            ["Retry-After", "Content-Disposition"] if settings.ACCOUNTS_ENABLED else []
        ),
    )

    app.include_router(build_api_router(settings), prefix=settings.API_V1_PREFIX)

    # Local development stores uploads on disk and serves them from here. With
    # Supabase Storage the photos have their own public URLs, and on Vercel the
    # disk is read-only, so creating the folder would crash the app at startup.
    if not settings.uses_supabase_storage:
        media_root = Path(settings.MEDIA_ROOT)
        media_root.mkdir(parents=True, exist_ok=True)
        app.mount(settings.MEDIA_URL, StaticFiles(directory=media_root), name="media")

    @app.get("/health", tags=["meta"])
    def health():
        return {"status": "ok"}

    return app


# Vercel and uvicorn both import this name.
app = create_app()
