"""Signing in with a one-time code sent to an email or a phone."""

import logging
import re
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.config import settings
from app.main import create_app
from app.models.customer import OtpChallenge, User, UserConsent, UserSession
from app.services.accounts import otp
from app.services.providers.errors import DeliveryFailed

SEND = "/api/v1/account/auth/otp/send"
VERIFY = "/api/v1/account/auth/otp/verify"
EMAIL = "asha@example.com"
PHONE = "+919876543210"


class Outbox:
    """Stands in for both senders and keeps the last code sent to each destination."""

    def __init__(self):
        self.codes: dict[str, str] = {}
        self.emails: list[tuple[str, str, str, str | None]] = []
        self.fail = False

    def send(self, to, subject, text, html=None):
        if self.fail:
            raise DeliveryFailed("provider said no")
        self.emails.append((to, subject, text, html))
        self.codes[to] = re.search(r"code is: (\d+)$", text, re.MULTILINE).group(1)

    def send_code(self, phone_e164, code):
        if self.fail:
            raise DeliveryFailed("provider said no")
        self.codes[phone_e164] = code


@pytest.fixture
def outbox(monkeypatch):
    box = Outbox()
    monkeypatch.setattr(otp, "get_email_sender", lambda: box)
    monkeypatch.setattr(otp, "get_phone_otp_sender", lambda: box)
    return box


def send(client, destination=EMAIL, channel="email"):
    return client.post(SEND, json={"channel": channel, "destination": destination})


def verify(client, code, destination=EMAIL, channel="email", **extra):
    return client.post(
        VERIFY, json={"channel": channel, "destination": destination, "code": code, **extra}
    )


def wrong(code: str) -> str:
    return str((int(code) + 1) % 10**len(code)).zfill(len(code))


def challenge(db_session, destination=EMAIL) -> OtpChallenge:
    return db_session.scalars(
        select(OtpChallenge)
        .where(OtpChallenge.destination == destination)
        .order_by(OtpChallenge.id.desc())
    ).first()


def count(db_session, model) -> int:
    return db_session.scalar(select(func.count()).select_from(model))


# ---------------------------------------------------------------- sending


def test_a_code_is_sent_and_only_its_hmac_is_kept(account_client, outbox, db_session):
    response = send(account_client, " Asha@Example.com ")

    assert response.status_code == 202
    assert response.json() == {"sent": True, "resend_after": settings.OTP_RESEND_SECONDS}
    code = outbox.codes[EMAIL]
    assert len(code) == settings.OTP_LENGTH and code.isdigit()

    row = challenge(db_session)
    assert row.channel == "email" and row.purpose == "sign_in"
    assert row.code_hash != code and code not in row.code_hash
    assert len(row.code_hash) == 64


def test_the_email_is_short_and_says_what_to_do_if_unexpected(account_client, outbox):
    send(account_client)
    to, subject, text, html = outbox.emails[0]
    code = outbox.codes[EMAIL]
    assert to == EMAIL
    assert subject == f"{code} is your StomatalWorld code"
    assert text.startswith(f"Your StomatalWorld sign-in code is: {code}\n")
    assert f"{settings.OTP_TTL_MINUTES} minutes" in text
    assert "If you didn't ask for this, you can ignore this email." in text
    # The HTML goes with the text, not instead of it.
    assert html is not None and code in html and "Your sign-in code" in html


def test_the_console_sender_prints_the_code(account_client, caplog, db_session):
    with caplog.at_level(logging.WARNING, logger="stomatalworld.console_sender"):
        assert send(account_client, "98765 43210", channel="phone").status_code == 202

    code = re.search(r"code=(\d+)", caplog.text).group(1)
    assert challenge(db_session, PHONE).channel == "sms"
    response = verify(account_client, code, "098765-43210", "phone", accept_terms=True)
    assert response.status_code == 200, response.text
    assert response.json()["user"]["phone"] == PHONE


def test_a_phone_code_is_recorded_as_whatsapp_when_whatsapp_sends_it(
    account_client, outbox, db_session, monkeypatch
):
    monkeypatch.setattr(settings, "PHONE_OTP_PROVIDER", "whatsapp")
    send(account_client, PHONE, "phone")
    assert challenge(db_session, PHONE).channel == "whatsapp"
    # The code still checks out: the hash is made with the channel it was sent on.
    response = verify(account_client, outbox.codes[PHONE], PHONE, "phone", accept_terms=True)
    assert response.status_code == 200


@pytest.mark.parametrize(
    "channel, destination",
    [("email", "not-an-email"), ("phone", "12345"), ("phone", "+14155550100")],
)
def test_a_bad_destination_gets_a_plain_sentence(account_client, outbox, channel, destination):
    response = send(account_client, destination, channel)
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)


def test_the_answer_is_the_same_whether_or_not_an_account_exists(
    account_client, outbox, make_customer
):
    make_customer(email=EMAIL)
    known = send(account_client, EMAIL)
    unknown = send(account_client, "nobody@example.com")

    assert known.status_code == unknown.status_code == 202
    assert known.json() == unknown.json()
    assert set(outbox.codes) == {EMAIL, "nobody@example.com"}


def test_a_failed_send_is_a_503_and_leaves_no_code_behind(account_client, outbox, db_session):
    outbox.fail = True
    response = send(account_client)

    assert response.status_code == 503
    assert response.json()["detail"] == "We couldn't send the code just now. Please try again."
    assert count(db_session, OtpChallenge) == 0

    # And it did not use up the cooldown either.
    outbox.fail = False
    assert send(account_client).status_code == 202


# ---------------------------------------------------------------- limits


def test_a_second_code_inside_the_cooldown_is_refused(account_client, outbox):
    assert send(account_client).status_code == 202
    response = send(account_client)

    assert response.status_code == 429
    assert response.json()["detail"] == "Too many codes asked for. Try again in 1 minute."
    assert int(response.headers["Retry-After"]) <= settings.OTP_RESEND_SECONDS


def test_the_cooldown_passes(account_client, outbox, db_session):
    send(account_client)
    row = challenge(db_session)
    row.created_at = datetime.now(timezone.utc) - timedelta(seconds=settings.OTP_RESEND_SECONDS + 1)
    db_session.commit()
    assert send(account_client).status_code == 202


def test_five_codes_an_hour_per_destination(account_client, outbox, monkeypatch):
    monkeypatch.setattr(settings, "OTP_RESEND_SECONDS", 0)
    for _ in range(otp.MAX_CODES_PER_DESTINATION_PER_HOUR):
        assert send(account_client).status_code == 202

    response = send(account_client)
    assert response.status_code == 429
    assert "Try again in 60 minutes." in response.json()["detail"]
    # Someone else's inbox is unaffected.
    assert send(account_client, "ravi@example.com").status_code == 202


def test_twenty_codes_an_hour_per_client(account_client, outbox, monkeypatch):
    monkeypatch.setattr(settings, "OTP_RESEND_SECONDS", 0)
    for n in range(otp.MAX_CODES_PER_IP_PER_HOUR):
        assert send(account_client, f"shopper{n}@example.com").status_code == 202

    response = send(account_client, "one-more@example.com")
    assert response.status_code == 429
    assert "Try again in" in response.json()["detail"]


def test_the_hourly_allowance_comes_back(account_client, outbox, db_session, monkeypatch):
    monkeypatch.setattr(settings, "OTP_RESEND_SECONDS", 0)
    for _ in range(otp.MAX_CODES_PER_DESTINATION_PER_HOUR):
        send(account_client)
    for row in db_session.scalars(select(OtpChallenge)):
        row.created_at -= timedelta(minutes=61)
    db_session.commit()

    assert send(account_client).status_code == 202


def test_old_rows_are_cleared_as_codes_are_sent(account_client, outbox, db_session):
    send(account_client)
    challenge(db_session).created_at -= timedelta(days=2)
    db_session.commit()

    send(account_client, "ravi@example.com")
    assert [row.destination for row in db_session.scalars(select(OtpChallenge))] == [
        "ravi@example.com"
    ]


# ---------------------------------------------------------------- verifying


def test_a_new_customer_signs_up_with_a_code(account_client, outbox, db_session):
    send(account_client)
    response = verify(account_client, outbox.codes[EMAIL], accept_terms=True, name=" Asha ")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == settings.CUSTOMER_ACCESS_TOKEN_MINUTES * 60
    assert body["user"]["is_new"] is True
    assert body["user"]["email"] == EMAIL and body["user"]["phone"] is None
    assert body["user"]["name"] == "Asha"
    assert "sw_refresh" in response.cookies

    user = db_session.scalar(select(User))
    assert user.email_verified_at is not None and user.last_login_at is not None
    assert {c.document for c in db_session.scalars(select(UserConsent))} == {"terms", "privacy"}
    assert count(db_session, UserSession) == 1
    assert challenge(db_session).consumed_at is not None

    # The access token works on a customer route.
    me = account_client.post(
        "/api/v1/account/auth/logout-all",
        headers={"Authorization": f"Bearer {body['access_token']}"},
    )
    assert me.status_code == 204


def test_an_existing_customer_signs_in_without_agreeing_again(
    account_client, outbox, make_customer, db_session
):
    user, _ = make_customer(phone_e164=PHONE)
    send(account_client, PHONE, "phone")
    response = verify(account_client, outbox.codes[PHONE], PHONE, "phone")

    assert response.status_code == 200, response.text
    assert response.json()["user"]["is_new"] is False
    assert response.json()["user"]["public_id"] == user.public_id
    assert count(db_session, User) == 1
    assert count(db_session, UserConsent) == 0
    db_session.refresh(user)
    assert user.last_login_at is not None


def test_a_new_account_needs_the_terms_and_keeps_the_code(account_client, outbox, db_session):
    send(account_client)
    code = outbox.codes[EMAIL]

    refused = verify(account_client, code)
    assert refused.status_code == 400
    assert refused.json()["detail"]["code"] == "terms_required"
    assert count(db_session, User) == 0
    db_session.expire_all()
    assert challenge(db_session).consumed_at is None
    assert challenge(db_session).attempts == 0

    # The shop asks, and the same code goes through.
    assert verify(account_client, code, accept_terms=True).status_code == 200


def test_a_wrong_code_is_refused_and_counted(account_client, outbox, db_session):
    send(account_client)
    response = verify(account_client, wrong(outbox.codes[EMAIL]), accept_terms=True)

    assert response.status_code == 400
    assert response.json()["detail"] == otp.WRONG_CODE
    db_session.expire_all()
    assert challenge(db_session).attempts == 1
    assert count(db_session, User) == 0


def test_the_code_dies_after_the_last_attempt(account_client, outbox, db_session):
    send(account_client)
    code = outbox.codes[EMAIL]
    for _ in range(settings.OTP_MAX_ATTEMPTS):
        assert verify(account_client, wrong(code), accept_terms=True).status_code == 400

    # Even the right code is no good now, and the answer is the same.
    response = verify(account_client, code, accept_terms=True)
    assert response.status_code == 400
    assert response.json()["detail"] == otp.WRONG_CODE


def test_an_expired_code_is_refused(account_client, outbox, db_session):
    send(account_client)
    challenge(db_session).expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db_session.commit()

    response = verify(account_client, outbox.codes[EMAIL], accept_terms=True)
    assert response.status_code == 400
    assert response.json()["detail"] == otp.WRONG_CODE


def test_a_code_works_once(account_client, outbox):
    send(account_client)
    code = outbox.codes[EMAIL]
    assert verify(account_client, code, accept_terms=True).status_code == 200

    again = verify(account_client, code)
    assert again.status_code == 400
    assert again.json()["detail"] == otp.WRONG_CODE


def test_only_the_newest_code_counts(account_client, outbox, db_session, monkeypatch):
    monkeypatch.setattr(settings, "OTP_RESEND_SECONDS", 0)
    send(account_client)
    first = outbox.codes[EMAIL]
    send(account_client)
    second = outbox.codes[EMAIL]
    if first == second:
        pytest.skip("the two random codes happened to match")

    assert verify(account_client, first, accept_terms=True).status_code == 400
    assert verify(account_client, second, accept_terms=True).status_code == 200


def test_a_sign_in_code_cannot_be_used_for_another_destination(account_client, outbox):
    send(account_client)
    response = verify(account_client, outbox.codes[EMAIL], "ravi@example.com", accept_terms=True)
    assert response.status_code == 400


@pytest.mark.parametrize("status_", ["blocked", "deleted"])
def test_a_blocked_or_deleted_account_cannot_sign_in(
    account_client, outbox, make_customer, status_
):
    make_customer(email=EMAIL, status=status_)
    send(account_client)
    response = verify(account_client, outbox.codes[EMAIL])

    assert response.status_code == 403
    assert response.json()["detail"] == "This account can't sign in"
    assert "sw_refresh" not in response.cookies


def test_routes_are_gone_with_accounts_off(monkeypatch):
    monkeypatch.setattr(settings, "ACCOUNTS_ENABLED", False)
    with TestClient(create_app()) as client:
        for path in (
            SEND,
            VERIFY,
            "/api/v1/account/auth/google",
            "/api/v1/account/auth/refresh",
            "/api/v1/account/auth/logout",
            "/api/v1/account/auth/logout-all",
            "/api/v1/account/auth/verify/send",
            "/api/v1/account/auth/verify/confirm",
        ):
            assert client.post(path, json={}).status_code == 404, path
