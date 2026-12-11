"""
The dashboard login is a short access token plus a refresh session that can be
revoked, so a leaked token no longer means a week or a day of open access.
"""

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.core.config import settings
from app.core.security import create_customer_access_token
from app.models.admin_session import AdminSession
from tests.conftest import TEST_EMAIL, TEST_PASSWORD

COOKIE = "sw_admin"


def sign_in(client):
    response = client.post(
        "/api/v1/auth/login", data={"username": TEST_EMAIL, "password": TEST_PASSWORD}
    )
    assert response.status_code == 200, response.text
    return response


def bearer(response):
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_signing_in_opens_a_session_and_stores_only_a_hash(client, db_session):
    response = sign_in(client)

    token = response.cookies.get(COOKIE)
    session = db_session.scalar(select(AdminSession))
    assert token and session is not None
    assert session.email == TEST_EMAIL
    assert session.token_hash != token
    assert token not in session.token_hash


def test_the_refresh_cookie_is_http_only_lax_and_scoped_to_the_auth_routes(client):
    header = sign_in(client).headers["set-cookie"].lower()

    assert f"{COOKIE}=" in header
    assert "httponly" in header
    assert "samesite=lax" in header
    assert "path=/api/v1/auth" in header
    assert "path=/api/v1/account" not in header


def test_the_cookie_is_secure_in_production_only(client, monkeypatch):
    assert "secure" not in sign_in(client).headers["set-cookie"].lower()

    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    assert "secure" in sign_in(client).headers["set-cookie"].lower()


def test_refreshing_rotates_the_token_and_returns_a_working_access_token(client):
    first = sign_in(client).cookies.get(COOKIE)

    response = client.post("/api/v1/auth/refresh")
    assert response.status_code == 200
    second = response.cookies.get(COOKIE)
    assert second and second != first
    assert client.get("/api/v1/auth/me", headers=bearer(response)).status_code == 200


def test_a_rotated_out_token_no_longer_refreshes(client):
    first = sign_in(client).cookies.get(COOKIE)
    assert client.post("/api/v1/auth/refresh").status_code == 200

    client.cookies.clear()
    client.cookies.set(COOKIE, first, path="/api/v1/auth")
    assert client.post("/api/v1/auth/refresh").status_code == 401


def test_signing_out_revokes_the_session_so_the_next_refresh_fails(client):
    first = sign_in(client).cookies.get(COOKIE)

    assert client.post("/api/v1/auth/logout").status_code == 204

    client.cookies.set(COOKIE, first, path="/api/v1/auth")
    assert client.post("/api/v1/auth/refresh").status_code == 401


def test_signing_out_with_no_cookie_is_not_an_error(client):
    assert client.post("/api/v1/auth/logout").status_code == 204


def test_an_expired_session_cannot_refresh(client, db_session):
    sign_in(client)
    session = db_session.scalar(select(AdminSession))
    session.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db_session.commit()

    assert client.post("/api/v1/auth/refresh").status_code == 401


def test_refreshing_does_not_push_the_expiry_out(client, db_session):
    sign_in(client)
    before = db_session.scalar(select(AdminSession)).expires_at

    assert client.post("/api/v1/auth/refresh").status_code == 200
    db_session.expire_all()
    assert db_session.scalar(select(AdminSession)).expires_at == before


def test_a_session_for_a_changed_admin_email_is_ended(client, monkeypatch):
    sign_in(client)
    monkeypatch.setattr(settings, "ADMIN_EMAIL", "someone.else@example.com")

    assert client.post("/api/v1/auth/refresh").status_code == 401
    monkeypatch.setattr(settings, "ADMIN_EMAIL", TEST_EMAIL)
    assert client.post("/api/v1/auth/refresh").status_code == 401


def test_signing_out_everywhere_revokes_every_browser(client, db_session):
    other = sign_in(client).cookies.get(COOKIE)
    response = sign_in(client)

    assert client.post("/api/v1/auth/logout-all", headers=bearer(response)).status_code == 204

    client.cookies.set(COOKIE, other, path="/api/v1/auth")
    assert client.post("/api/v1/auth/refresh").status_code == 401
    db_session.expire_all()
    assert all(s.revoked_at for s in db_session.scalars(select(AdminSession)))


def test_signing_out_everywhere_needs_an_admin_token(client):
    assert client.post("/api/v1/auth/logout-all").status_code == 401


def test_a_customer_token_is_refused_on_an_admin_route(client):
    token = create_customer_access_token("somecustomer")
    response = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_an_admin_token_is_refused_on_a_customer_route(client):
    response = client.get("/api/v1/account/me", headers=bearer(sign_in(client)))
    assert response.status_code == 401


def test_the_admin_cookie_is_not_the_customers(client):
    assert COOKIE != "sw_refresh"
    assert client.post("/api/v1/account/auth/refresh").status_code == 401


def test_the_lockout_still_trips_after_five_wrong_passwords(client):
    for _ in range(5):
        bad = client.post(
            "/api/v1/auth/login", data={"username": TEST_EMAIL, "password": "wrong"}
        )
        assert bad.status_code == 401

    locked = client.post(
        "/api/v1/auth/login", data={"username": TEST_EMAIL, "password": TEST_PASSWORD}
    )
    assert locked.status_code == 429
