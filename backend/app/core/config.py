import os
from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Obvious placeholder, and long enough not to trip HS256 key-length warnings
# in development. Refused outright when ENVIRONMENT=production.
DEV_SECRET_KEY = "dev-only-insecure-key-do-not-use-in-production"
MIN_SECRET_KEY_LENGTH = 32


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    PROJECT_NAME: str = "StomatalWorld API"
    API_V1_PREFIX: str = "/api/v1"
    ENVIRONMENT: str = "development"

    # SQLite for local development; point this at Postgres in production.
    DATABASE_URL: str = "sqlite:///./ornamental.db"

    SECRET_KEY: str = DEV_SECRET_KEY
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24

    # Failed-login lockout. One password guards the whole dashboard, so a
    # client that keeps guessing is made to wait instead of being allowed to
    # work through a wordlist. The same span is both the lockout and the
    # window a failure is remembered for.
    LOGIN_MAX_FAILURES: int = 5
    LOGIN_LOCKOUT_MINUTES: int = 15
    # Whether to believe X-Forwarded-For when deciding who a failed attempt
    # belongs to. Only true behind a proxy that sets it — Vercel does; a
    # server reached directly does not, and there the header is a forgery
    # waiting to hand a guesser a fresh allowance per request.
    TRUST_PROXY_HEADERS: bool = bool(os.environ.get("VERCEL"))

    # The single admin login. There is no users table and no signup.
    ADMIN_EMAIL: str = "admin@stomatalworld.local"
    # Plaintext fallback for convenience. Prefer ADMIN_PASSWORD_HASH: set that
    # and the plaintext one is ignored, so no readable password sits in the
    # hosting dashboard. Generate with scripts/hash_password.py
    ADMIN_PASSWORD: str = "changeme123"
    ADMIN_PASSWORD_HASH: str = ""

    # Supabase Storage. When unset, uploads fall back to local disk (dev only).
    SUPABASE_URL: str = ""
    SUPABASE_SERVICE_KEY: str = ""
    SUPABASE_BUCKET: str = "plant-images"

    # Uploaded photos are resized and re-encoded before storage; a 4MB phone
    # photo is unusable on store Wi-Fi.
    IMAGE_MAX_DIMENSION: int = 1600
    IMAGE_QUALITY: int = 80

    # The shop bakes its plants in at build time rather than fetching them, so a
    # save here has to ask it to rebuild. This is a Vercel deploy hook, from the
    # frontend project's Settings -> Git -> Deploy Hooks. Unset locally, where
    # there is nothing to rebuild. See app/services/rebuild.py.
    VERCEL_DEPLOY_HOOK_URL: str = ""

    # Origins allowed to call this API (the shop, plus local dev).
    # Override with a JSON list to add another domain without a code change.
    CORS_ORIGINS: list[str] = [
        "http://localhost:5173",
        # `npm run preview` — a production build, checked locally.
        "http://localhost:4173",
        # The shop's own domain. `www` is where it answers; the apex redirects
        # there, but a browser sends the origin it started on, so both are listed.
        "https://www.stomatalworld.app",
        "https://stomatalworld.app",
        # The Vercel addresses still answer, so a link shared or a label printed
        # before the domain moved keeps working — and must keep being allowed.
        "https://stomatalworld.vercel.app",
        "https://ornamental-horticulture.vercel.app",
    ]
    # Preview deployments get a new hostname every push, so they are matched
    # by pattern instead of being listed one by one.
    CORS_ORIGIN_REGEX: str = r"https://.*-stomatalworld\.vercel\.app"

    # Local-disk uploads, used only when Supabase Storage isn't configured.
    MEDIA_ROOT: str = "./media"
    MEDIA_URL: str = "/media"

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT.lower() == "production"

    @model_validator(mode="after")
    def _reject_weak_secret_in_production(self) -> "Settings":
        """
        Fail loudly at startup rather than quietly signing tokens with a key
        anyone can read in the source.
        """
        if not self.is_production:
            return self

        if self.SECRET_KEY == DEV_SECRET_KEY:
            raise ValueError(
                "SECRET_KEY is still the development default. Set a real one:\n"
                '  python -c "import secrets; print(secrets.token_urlsafe(32))"'
            )

        if len(self.SECRET_KEY) < MIN_SECRET_KEY_LENGTH:
            raise ValueError(
                f"SECRET_KEY must be at least {MIN_SECRET_KEY_LENGTH} characters "
                f"in production (got {len(self.SECRET_KEY)})."
            )

        if not self.ADMIN_PASSWORD_HASH and self.ADMIN_PASSWORD == "changeme123":
            raise ValueError(
                "Set ADMIN_PASSWORD (or better, ADMIN_PASSWORD_HASH) before "
                "running in production."
            )

        if not self.uses_supabase_storage:
            # Local disk is wiped on redeploy, and read-only on Vercel.
            raise ValueError(
                "Set SUPABASE_URL and SUPABASE_SERVICE_KEY in production; "
                "photos can't be stored on the server's own disk."
            )

        if self.DATABASE_URL.startswith("sqlite"):
            raise ValueError(
                "Set DATABASE_URL to the Supabase Postgres connection string in production."
            )

        return self

    @property
    def uses_supabase_storage(self) -> bool:
        return bool(self.SUPABASE_URL and self.SUPABASE_SERVICE_KEY)


def load_settings() -> Settings:
    # ENV_FILE picks a different file for one-off commands, e.g. running the
    # migrations against Supabase with `ENV_FILE=.env.production alembic upgrade head`,
    # so production keys never have to be typed into the shell.
    return Settings(_env_file=os.environ.get("ENV_FILE", ".env"))


@lru_cache
def get_settings() -> Settings:
    return load_settings()


settings = get_settings()
