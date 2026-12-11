import pytest

from app.core.config import DEV_SECRET_KEY, Settings, load_settings

STRONG_KEY = "x" * 43


def production(**overrides):
    defaults = {
        "ENVIRONMENT": "production",
        "SECRET_KEY": STRONG_KEY,
        "ADMIN_PASSWORD": "a-real-password",
        "DATABASE_URL": "postgresql+psycopg://user:pw@pooler.supabase.com:6543/postgres",
        "SUPABASE_URL": "https://x.supabase.co",
        "SUPABASE_SERVICE_KEY": "sb_secret_example",
        # Customer sign-in, which production always needs (test_accounts_config).
        "GOOGLE_CLIENT_ID": "1234-abc.apps.googleusercontent.com",
        "OTP_HASH_KEY": "o" * 43,
    }
    # Not the developer's .env, whose values would otherwise leak into every case.
    return Settings(_env_file=None, **{**defaults, **overrides})


def test_development_allows_the_defaults():
    # Every Settings(...) in this file passes _env_file=None. Without it the class
    # quietly reads the developer's real backend/.env, so a test passes on CI (no
    # .env) yet can pass or fail on a laptop depending on what happens to be in it.
    settings = Settings(_env_file=None, ENVIRONMENT="development", SECRET_KEY=DEV_SECRET_KEY)
    assert settings.SECRET_KEY == DEV_SECRET_KEY


def test_production_refuses_the_default_secret_key():
    with pytest.raises(ValueError, match="development default"):
        production(SECRET_KEY=DEV_SECRET_KEY)


def test_production_refuses_a_short_secret_key():
    with pytest.raises(ValueError, match="at least"):
        production(SECRET_KEY="tooshort")


def test_production_refuses_the_default_admin_password():
    with pytest.raises(ValueError, match="ADMIN_PASSWORD"):
        production(ADMIN_PASSWORD="changeme123")


def test_production_accepts_a_password_hash_instead_of_plaintext():
    settings = production(ADMIN_PASSWORD="changeme123", ADMIN_PASSWORD_HASH="$2b$12$fake")
    assert settings.is_production


def test_production_accepts_strong_settings():
    assert production().is_production


def test_supabase_storage_is_off_until_both_values_are_set():
    # _env_file=None: a SUPABASE_SERVICE_KEY in the developer's .env would make the
    # first assertion fail for a reason that has nothing to do with the code.
    assert not Settings(
        _env_file=None, SUPABASE_URL="https://x.supabase.co"
    ).uses_supabase_storage
    assert Settings(
        _env_file=None, SUPABASE_URL="https://x.supabase.co", SUPABASE_SERVICE_KEY="key"
    ).uses_supabase_storage


def test_production_refuses_local_disk_storage():
    """The server's own disk is wiped on redeploy, so photos would be lost."""
    with pytest.raises(ValueError, match="S3_BUCKET"):
        production(SUPABASE_URL="", SUPABASE_SERVICE_KEY="")


def test_production_accepts_s3_without_supabase():
    settings = production(
        SUPABASE_URL="",
        SUPABASE_SERVICE_KEY="",
        S3_BUCKET="photos",
        S3_PUBLIC_BASE_URL="https://photos.s3.ap-south-1.amazonaws.com",
    )
    assert settings.uses_s3_storage
    assert settings.is_production


def test_production_refuses_sqlite():
    with pytest.raises(ValueError, match="DATABASE_URL"):
        production(DATABASE_URL="sqlite:///./ornamental.db")


def test_env_file_can_be_chosen_for_one_off_commands(tmp_path, monkeypatch):
    env_file = tmp_path / ".env.production"
    env_file.write_text("ADMIN_EMAIL=owner@example.com\n")
    monkeypatch.delenv("ADMIN_EMAIL", raising=False)
    monkeypatch.setenv("ENV_FILE", str(env_file))

    assert load_settings().ADMIN_EMAIL == "owner@example.com"

