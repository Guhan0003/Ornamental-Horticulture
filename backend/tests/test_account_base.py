"""The shared base every account module stands on: the switch, and the two kinds of token."""

from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.security import create_access_token, create_customer_access_token
from app.main import create_app


def test_account_routes_do_not_exist_with_accounts_off(monkeypatch):
    monkeypatch.setattr(settings, "ACCOUNTS_ENABLED", False)
    with TestClient(create_app()) as client:
        # Anything under /account would answer 401 or 405 if it were registered.
        assert client.post("/api/v1/account/auth/otp/send", json={}).status_code == 404
        assert client.get("/api/v1/account/me").status_code == 404


def test_a_customer_token_is_not_an_admin_token(client, make_customer):
    user, headers = make_customer(email="asha@example.com")
    # Even a customer whose public id happened to equal the admin email is refused.
    forged = create_customer_access_token(settings.ADMIN_EMAIL)
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {forged}"}).status_code
        == 401
    )


def test_an_admin_token_is_not_a_customer_token(db_session, make_customer):
    from app.api.deps import get_current_customer
    from fastapi import HTTPException
    from fastapi.security import HTTPAuthorizationCredentials
    import pytest

    user, _ = make_customer(email="asha@example.com")
    admin = create_access_token(user.public_id)
    with pytest.raises(HTTPException) as refused:
        get_current_customer(db_session, HTTPAuthorizationCredentials(scheme="Bearer", credentials=admin))
    assert refused.value.status_code == 401


def test_a_blocked_customer_is_refused_at_once(db_session, make_customer):
    from app.api.deps import get_current_customer
    from fastapi import HTTPException
    from fastapi.security import HTTPAuthorizationCredentials
    import pytest

    user, headers = make_customer(email="asha@example.com")
    token = headers["Authorization"].split()[1]
    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
    assert get_current_customer(db_session, creds).id == user.id

    user.status = "blocked"
    db_session.commit()
    with pytest.raises(HTTPException):
        get_current_customer(db_session, creds)


def test_the_account_pages_can_read_retry_after_and_the_download_name(account_client):
    response = account_client.post(
        "/api/v1/account/auth/otp/send",
        json={"channel": "email", "destination": "asha@example.com"},
        headers={"Origin": "http://localhost:5173"},
    )
    exposed = response.headers.get("access-control-expose-headers", "").lower()
    assert "retry-after" in exposed and "content-disposition" in exposed


def test_with_accounts_off_no_headers_are_exposed(monkeypatch):
    monkeypatch.setattr(settings, "ACCOUNTS_ENABLED", False)
    with TestClient(create_app()) as client:
        response = client.get("/health", headers={"Origin": "http://localhost:5173"})
    assert "access-control-expose-headers" not in response.headers
