"""Refresh sessions, signing out, and adding a verified email or phone."""

import re
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import settings
from app.main import create_app
from app.models.customer import OtpChallenge, User, UserSession
from app.services.accounts import otp, sessions

AUTH = "/api/v1/account/auth"
EMAIL = "asha@example.com"
PHONE = "+919876543210"


class Outbox:
    def __init__(self):
        self.codes: dict[str, str] = {}
        self.subjects: dict[str, str] = {}

    def send(self, to, subject, text, html=None):
        self.subjects[to] = subject
        self.codes[to] = re.search(r"code is: (\d+)$", text, re.MULTILINE).group(1)

    def send_code(self, phone_e164, code):
        self.codes[phone_e164] = code


@pytest.fixture
def outbox(monkeypatch):
    box = Outbox()
    monkeypatch.setattr(otp, "get_email_sender", lambda: box)
    monkeypatch.setattr(otp, "get_phone_otp_sender", lambda: box)
    return box


@pytest.fixture
def asha(make_customer):
    """A customer to sign in as: a code only ever signs in to an account that exists."""
    user, _ = make_customer(email=EMAIL)
    return user


def sign_in(client, outbox, email=EMAIL) -> dict:
    """Sign in with an email code, as a real customer would. Returns the body."""
    client.post(f"{AUTH}/otp/send", json={"channel": "email", "destination": email})
    response = client.post(
        f"{AUTH}/otp/verify",
        json={"channel": "email", "destination": email, "code": outbox.codes[email]},
    )
    assert response.status_code == 200, response.text
    return response.json()


def bearer(body: dict) -> dict:
    return {"Authorization": f"Bearer {body['access_token']}"}


# ---------------------------------------------------------------- the cookie


def test_the_refresh_cookie_is_httponly_lax_and_scoped(asha, account_client, outbox):
    account_client.post(f"{AUTH}/otp/send", json={"channel": "email", "destination": EMAIL})
    response = account_client.post(
        f"{AUTH}/otp/verify",
        json={"channel": "email", "destination": EMAIL, "code": outbox.codes[EMAIL]},
    )
    cookie = response.headers["set-cookie"]

    assert cookie.startswith("sw_refresh=")
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie
    assert "Path=/api/v1/account/auth" in cookie
    assert f"Max-Age={settings.CUSTOMER_SESSION_DAYS * 86400}" in cookie
    # Development is plain http, where a Secure cookie would never come back.
    assert "Secure" not in cookie


def test_the_cookie_is_secure_in_production(monkeypatch):
    from starlette.responses import Response

    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    response = Response()
    sessions.set_cookie(response, "token")
    assert "Secure" in response.headers["set-cookie"]


def test_only_a_hash_of_the_refresh_token_is_stored(asha, account_client, outbox, db_session):
    sign_in(account_client, outbox)
    token = account_client.cookies["sw_refresh"]
    row = db_session.scalar(select(UserSession))

    assert row.token_hash != token and len(row.token_hash) == 64
    assert row.user_agent == "testclient"
    assert row.ip == "testclient"


# ---------------------------------------------------------------- refresh


def test_refresh_hands_out_a_new_token_and_retires_the_old_one(
    asha, account_client, outbox, db_session
):
    signed_in = sign_in(account_client, outbox)
    old = account_client.cookies["sw_refresh"]

    response = account_client.post(f"{AUTH}/refresh")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["user"]["public_id"] == signed_in["user"]["public_id"]
    assert body["user"]["is_new"] is False
    new = response.cookies["sw_refresh"]
    assert new and new != old
    # Still the one session row, its hash swapped.
    assert len(db_session.scalars(select(UserSession)).all()) == 1

    # The new access token works.
    assert account_client.post(f"{AUTH}/logout-all", headers=bearer(body)).status_code == 204


def test_an_old_refresh_token_stops_working(asha, account_client, outbox):
    sign_in(account_client, outbox)
    old = account_client.cookies["sw_refresh"]
    assert account_client.post(f"{AUTH}/refresh").status_code == 200

    account_client.cookies.clear()
    account_client.cookies.set("sw_refresh", old)
    stale = account_client.post(f"{AUTH}/refresh")
    assert stale.status_code == 401
    assert stale.json()["detail"] == "Please sign in again"
    # The dead cookie is cleared, so the shop stops sending it.
    assert 'sw_refresh=""' in stale.headers["set-cookie"]


def test_refresh_without_a_cookie_is_refused(account_client):
    assert account_client.post(f"{AUTH}/refresh").status_code == 401


def test_an_expired_session_is_refused(asha, account_client, outbox, db_session):
    sign_in(account_client, outbox)
    row = db_session.scalar(select(UserSession))
    row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db_session.commit()

    assert account_client.post(f"{AUTH}/refresh").status_code == 401


def test_refresh_is_refused_for_a_blocked_customer(asha, account_client, outbox, db_session):
    sign_in(account_client, outbox)
    user = db_session.scalar(select(User))
    user.status = "blocked"
    db_session.commit()

    response = account_client.post(f"{AUTH}/refresh")
    assert response.status_code == 403
    assert response.json()["detail"] == "This account can't sign in"
    db_session.expire_all()
    assert db_session.scalar(select(UserSession)).revoked_at is not None


# ---------------------------------------------------------------- signing out


def test_logout_signs_this_device_out(asha, account_client, outbox, db_session):
    sign_in(account_client, outbox)
    token = account_client.cookies["sw_refresh"]

    response = account_client.post(f"{AUTH}/logout")
    assert response.status_code == 204
    assert 'sw_refresh=""' in response.headers["set-cookie"]
    db_session.expire_all()
    assert db_session.scalar(select(UserSession)).revoked_at is not None

    account_client.cookies.clear()
    account_client.cookies.set("sw_refresh", token)
    assert account_client.post(f"{AUTH}/refresh").status_code == 401


def test_logout_twice_or_without_a_cookie_is_fine(asha, account_client, outbox):
    sign_in(account_client, outbox)
    assert account_client.post(f"{AUTH}/logout").status_code == 204
    assert account_client.post(f"{AUTH}/logout").status_code == 204
    account_client.cookies.clear()
    assert account_client.post(f"{AUTH}/logout").status_code == 204


def test_logout_all_signs_out_every_device(asha, db_session, outbox, monkeypatch):
    from app.db.session import get_db

    monkeypatch.setattr(settings, "ACCOUNTS_ENABLED", True)
    monkeypatch.setattr(settings, "OTP_HASH_KEY", "test-otp-hash-key-" + "x" * 32)
    monkeypatch.setattr(settings, "OTP_RESEND_SECONDS", 0)
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db_session

    with TestClient(app) as phone, TestClient(app) as laptop:
        on_phone = sign_in(phone, outbox)
        sign_in(laptop, outbox)
        assert len(db_session.scalars(select(UserSession)).all()) == 2

        assert phone.post(f"{AUTH}/logout-all", headers=bearer(on_phone)).status_code == 204
        assert laptop.post(f"{AUTH}/refresh").status_code == 401
        assert phone.post(f"{AUTH}/refresh").status_code == 401


def test_logout_all_needs_a_signed_in_customer(account_client):
    assert account_client.post(f"{AUTH}/logout-all").status_code == 401


# ---------------------------------------------------------------- adding an email or phone


def test_a_customer_adds_a_phone(account_client, outbox, make_customer, db_session):
    user, headers = make_customer(email=EMAIL)
    sent = account_client.post(
        f"{AUTH}/verify/send", json={"channel": "phone", "destination": "98765 43210"},
        headers=headers,
    )
    assert sent.status_code == 202, sent.text
    row = db_session.scalar(select(OtpChallenge))
    assert row.purpose == "verify_phone" and row.user_id == user.id

    confirmed = account_client.post(
        f"{AUTH}/verify/confirm",
        json={"channel": "phone", "destination": PHONE, "code": outbox.codes[PHONE]},
        headers=headers,
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["phone"] == PHONE
    db_session.refresh(user)
    assert user.phone_e164 == PHONE and user.phone_verified_at is not None


def test_a_customer_changes_their_email(account_client, outbox, make_customer, db_session):
    user, headers = make_customer(phone_e164=PHONE)
    account_client.post(
        f"{AUTH}/verify/send", json={"channel": "email", "destination": "New@Example.com"},
        headers=headers,
    )
    response = account_client.post(
        f"{AUTH}/verify/confirm",
        json={"channel": "email", "destination": "new@example.com",
              "code": outbox.codes["new@example.com"]},
        headers=headers,
    )
    assert response.status_code == 200
    code = outbox.codes["new@example.com"]
    assert outbox.subjects["new@example.com"] == f"{code} is your StomatalWorld confirmation code"
    db_session.refresh(user)
    assert user.email == "new@example.com" and user.email_verified_at is not None


def test_a_sign_in_code_cannot_verify_a_contact(account_client, outbox, make_customer):
    # A sign-in code goes only to a phone with an account behind it.
    make_customer(email="ravi@example.com", phone_e164=PHONE)
    _, headers = make_customer(email=EMAIL)
    account_client.post(f"{AUTH}/otp/send", json={"channel": "phone", "destination": PHONE})
    response = account_client.post(
        f"{AUTH}/verify/confirm",
        json={"channel": "phone", "destination": PHONE, "code": outbox.codes[PHONE]},
        headers=headers,
    )
    assert response.status_code == 400


def test_another_customers_code_does_not_verify_mine(account_client, outbox, make_customer):
    _, asha = make_customer(email=EMAIL)
    _, ravi = make_customer(email="ravi@example.com")
    account_client.post(
        f"{AUTH}/verify/send", json={"channel": "phone", "destination": PHONE}, headers=ravi
    )
    response = account_client.post(
        f"{AUTH}/verify/confirm",
        json={"channel": "phone", "destination": PHONE, "code": outbox.codes[PHONE]},
        headers=asha,
    )
    assert response.status_code == 400


def test_a_phone_on_another_account_is_a_conflict(account_client, outbox, make_customer):
    make_customer(email="ravi@example.com", phone_e164=PHONE)
    _, headers = make_customer(email=EMAIL)

    response = account_client.post(
        f"{AUTH}/verify/send", json={"channel": "phone", "destination": PHONE}, headers=headers
    )
    assert response.status_code == 409
    assert PHONE not in outbox.codes


def test_a_phone_claimed_after_the_code_was_sent_is_a_conflict(
    account_client, outbox, make_customer, db_session
):
    _, headers = make_customer(email=EMAIL)
    account_client.post(
        f"{AUTH}/verify/send", json={"channel": "phone", "destination": PHONE}, headers=headers
    )
    make_customer(email="ravi@example.com", phone_e164=PHONE)

    response = account_client.post(
        f"{AUTH}/verify/confirm",
        json={"channel": "phone", "destination": PHONE, "code": outbox.codes[PHONE]},
        headers=headers,
    )
    assert response.status_code == 409


def test_verifying_needs_a_signed_in_customer(account_client):
    response = account_client.post(
        f"{AUTH}/verify/send", json={"channel": "phone", "destination": PHONE}
    )
    assert response.status_code == 401
