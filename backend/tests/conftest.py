import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.db.base import Base
from app.db.session import get_db
from app.main import app

TEST_EMAIL = "admin@example.com"
TEST_PASSWORD = "adminpass123"


@pytest.fixture(autouse=True)
def admin_credentials(monkeypatch):
    """Pin the single login so tests don't depend on the developer's .env."""
    monkeypatch.setattr(settings, "ADMIN_EMAIL", TEST_EMAIL)
    monkeypatch.setattr(settings, "ADMIN_PASSWORD", TEST_PASSWORD)
    monkeypatch.setattr(settings, "ADMIN_PASSWORD_HASH", "")
    # A developer's .env may point photo uploads at S3. Tests stay on local disk.
    monkeypatch.setattr(settings, "S3_BUCKET", "")
    monkeypatch.setattr(settings, "S3_PUBLIC_BASE_URL", "")


@pytest.fixture(autouse=True)
def private_media(tmp_path, monkeypatch):
    """Customers' review photos and videos go to a folder of the test's own, never S3."""
    folder = tmp_path / "media-private"
    monkeypatch.setattr(settings, "REVIEW_S3_BUCKET", "")
    monkeypatch.setattr(settings, "PRIVATE_MEDIA_ROOT", str(folder))
    return folder


def _foreign_keys_on(dbapi_connection, _record):
    # SQLite honours foreign keys, and so ON DELETE CASCADE, only when asked, per
    # connection. Postgres always does, so the tests should too.
    dbapi_connection.execute("PRAGMA foreign_keys=ON")


@pytest.fixture
def db_session():
    """A fresh in-memory database per test, so tests cannot leak into each other."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    event.listen(engine, "connect", _foreign_keys_on)
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, autocommit=False, autoflush=False)

    session = TestingSession()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture
def client(db_session):
    app.dependency_overrides[get_db] = lambda: db_session

    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def account_client(db_session, monkeypatch):
    """
    A client for the customer side: the same app as `client`, with the free
    console senders and an OTP key pinned so the developer's .env does not
    change what is sent or how codes are hashed.

    Its own TestClient, so its cookies (the refresh session) are its own.
    """
    monkeypatch.setattr(settings, "OTP_HASH_KEY", "test-otp-hash-key-" + "x" * 32)
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "console")
    monkeypatch.setattr(settings, "PHONE_OTP_PROVIDER", "console")
    app.dependency_overrides[get_db] = lambda: db_session

    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def make_customer(db_session):
    """
    Make a customer and return (user, headers) with a valid access token.

        user, headers = make_customer(email="asha@example.com")
    """
    from datetime import datetime, timezone

    from app.core.security import create_customer_access_token
    from app.models.customer import User

    def make(**fields):
        now = datetime.now(timezone.utc)
        fields.setdefault("name", "Asha")
        if fields.get("email"):
            fields.setdefault("email_verified_at", now)
        if fields.get("phone_e164"):
            fields.setdefault("phone_verified_at", now)
        user = User(**fields)
        db_session.add(user)
        db_session.commit()
        token = create_customer_access_token(user.public_id)
        return user, {"Authorization": f"Bearer {token}"}

    return make


@pytest.fixture
def admin_headers(client):
    response = client.post(
        "/api/v1/auth/login",
        data={"username": TEST_EMAIL, "password": TEST_PASSWORD},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}
