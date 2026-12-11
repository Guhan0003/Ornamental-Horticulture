"""
Signing in with a one-time code sent to an email or a phone.

A code only ever signs in to an account that exists: making one is /signup's job
(test_account_auth_passwords.py).
"""

import logging
import re
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app.core.config import settings
from app.models.customer import OtpChallenge, SignInFailure, User, UserConsent, UserSession
from app.services.accounts import otp, sign_in_guard
from app.services.accounts.otp_email import LIVE_SITE_URL
from app.services.providers.errors import DeliveryFailed

SEND = "/api/v1/account/auth/otp/send"
VERIFY = "/api/v1/account/auth/otp/verify"
EMAIL = "asha@example.com"
PHONE = "+919876543210"
NOBODY = "nobody@example.com"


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
        found = re.search(r"code is: (\d+)$", text, re.MULTILINE)
        if found:  # The email to an address with no account carries no code.
            self.codes[to] = found.group(1)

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


@pytest.fixture
def asha(make_customer):
    """The customer most tests sign in as: a sign-in code goes only to an account."""
    user, _ = make_customer(email=EMAIL, phone_e164=PHONE)
    return user


def send(client, destination=EMAIL, channel="email", **extra):
    return client.post(SEND, json={"channel": channel, "destination": destination, **extra})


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


def test_a_code_is_sent_and_only_its_hmac_is_kept(asha, account_client, outbox, db_session):
    response = send(account_client, " Asha@Example.com ")

    assert response.status_code == 202
    assert response.json() == {"sent": True, "resend_after": settings.OTP_RESEND_SECONDS}
    code = outbox.codes[EMAIL]
    assert len(code) == settings.OTP_LENGTH and code.isdigit()

    row = challenge(db_session)
    assert row.channel == "email" and row.purpose == "sign_in"
    assert row.code_hash != code and code not in row.code_hash
    assert len(row.code_hash) == 64


def test_the_email_is_short_and_says_what_to_do_if_unexpected(asha, account_client, outbox):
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


def test_the_console_sender_prints_the_code(asha, account_client, caplog, db_session):
    with caplog.at_level(logging.WARNING, logger="stomatalworld.console_sender"):
        assert send(account_client, "98765 43210", channel="phone").status_code == 202

    code = re.search(r"code=(\d+)", caplog.text).group(1)
    assert challenge(db_session, PHONE).channel == "sms"
    response = verify(account_client, code, "098765-43210", "phone")
    assert response.status_code == 200, response.text
    assert response.json()["user"]["phone"] == PHONE


def test_a_phone_code_is_recorded_as_whatsapp_when_whatsapp_sends_it(
    asha, account_client, outbox, db_session, monkeypatch
):
    monkeypatch.setattr(settings, "PHONE_OTP_PROVIDER", "whatsapp")
    send(account_client, PHONE, "phone")
    assert challenge(db_session, PHONE).channel == "whatsapp"
    # The code still checks out: the hash is made with the channel it was sent on.
    response = verify(account_client, outbox.codes[PHONE], PHONE, "phone")
    assert response.status_code == 200


@pytest.mark.parametrize(
    "channel, destination",
    [("email", "not-an-email"), ("phone", "12345"), ("phone", "+14155550100")],
)
def test_a_bad_destination_gets_a_plain_sentence(account_client, outbox, channel, destination):
    response = send(account_client, destination, channel)
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)


@pytest.mark.parametrize("purpose", ["sign_in", "reset_password"])
def test_no_account_gets_the_same_answer(asha, account_client, outbox, db_session, purpose):
    known = send(account_client, EMAIL, purpose=purpose)
    unknown = send(account_client, NOBODY, purpose=purpose)
    unknown_phone = send(account_client, "+919000000000", "phone", purpose=purpose)

    assert known.status_code == unknown.status_code == unknown_phone.status_code == 202
    assert known.json() == unknown.json() == unknown_phone.json()
    # Only the real account got a code.
    assert set(outbox.codes) == {EMAIL}
    assert [to for to, *_ in outbox.emails] == [EMAIL, NOBODY]


@pytest.mark.parametrize(
    ("purpose", "asked"),
    [
        ("sign_in", "asked to sign in to StomatalWorld with this email"),
        ("reset_password", "asked to reset the password for a StomatalWorld account"),
    ],
)
def test_an_email_with_no_account_is_told_so_and_pointed_to_signing_up(
    account_client, outbox, db_session, purpose, asked
):
    assert send(account_client, " Nobody@Example.com ", purpose=purpose).status_code == 202

    assert len(outbox.emails) == 1
    to, subject, text, html = outbox.emails[0]
    assert to == NOBODY
    assert subject == "No StomatalWorld account for this email"
    assert text.startswith("No account with this email\n")
    assert asked in text
    assert "If you didn't ask for this, you can ignore this email." in text
    assert ">No account with this email</h1>" in html
    assert ">Create an account</a>" in html and ">Sign in another way</a>" in html

    site = settings.PUBLIC_SITE_URL.rstrip("/")
    assert f"Create an account: {site}/login?mode=signup\n" in text
    assert f"Sign in another way: {site}/login\n" in text
    assert f'href="{site}/login?mode=signup"' in html
    assert f'href="{site}/login"' in html

    # No code anywhere in it, and nothing about the person in its links.
    assert outbox.codes == {}
    assert not re.search(r"\d{%d}" % settings.OTP_LENGTH, subject + text)
    assert 'class="sw-box sw-code"' not in html
    for url in re.findall(r"https?://[^\s\"'<>]+", text + html):
        assert "nobody" not in url.lower() and "@" not in url and "%40" not in url

    # Written down like a code, so it counts against the same limits, under a
    # purpose of its own that no code check ever looks at.
    row = challenge(db_session, NOBODY)
    assert count(db_session, OtpChallenge) == 1
    assert row.purpose == otp.NO_ACCOUNT and row.channel == "email"
    assert len(row.code_hash) == 64
    # Limited by the code limits, not counted as a request that sent nothing.
    assert count(db_session, SignInFailure) == 0


def test_the_no_account_email_waits_out_the_cooldown_like_a_code(asha, account_client, outbox):
    for destination in (EMAIL, NOBODY):
        assert send(account_client, destination).status_code == 202
        again = send(account_client, destination)
        assert again.status_code == 429
        assert again.json()["detail"] == "Too many codes asked for. Try again in 1 minute."
    assert len(outbox.emails) == 2


def test_five_no_account_emails_an_hour_per_inbox(account_client, outbox, monkeypatch):
    monkeypatch.setattr(settings, "OTP_RESEND_SECONDS", 0)
    for n in range(otp.MAX_CODES_PER_DESTINATION_PER_HOUR):
        purpose = "sign_in" if n % 2 else "reset_password"
        assert send(account_client, NOBODY, purpose=purpose).status_code == 202

    response = send(account_client, NOBODY)
    assert response.status_code == 429
    assert "Try again in 60 minutes." in response.json()["detail"]
    assert len(outbox.emails) == otp.MAX_CODES_PER_DESTINATION_PER_HOUR


def test_no_account_emails_count_against_the_client_like_codes(
    asha, account_client, outbox, monkeypatch
):
    monkeypatch.setattr(settings, "OTP_RESEND_SECONDS", 0)
    for n in range(otp.MAX_CODES_PER_IP_PER_HOUR):
        assert send(account_client, f"nobody{n}@example.com").status_code == 202

    # Over the limit, a real account is refused the same way.
    for destination in ("someone@example.com", EMAIL):
        response = send(account_client, destination)
        assert response.status_code == 429
        assert "Try again in" in response.json()["detail"]
    assert outbox.codes == {}


def test_a_failed_no_account_email_is_a_503_and_leaves_no_row(account_client, outbox, db_session):
    outbox.fail = True
    response = send(account_client, NOBODY)

    assert response.status_code == 503
    assert response.json()["detail"] == "We couldn't send the code just now. Please try again."
    assert count(db_session, OtpChallenge) == 0

    outbox.fail = False
    assert send(account_client, NOBODY).status_code == 202


def test_a_no_account_row_never_answers_a_code(account_client, outbox, db_session):
    send(account_client, NOBODY)
    row = challenge(db_session, NOBODY)

    for code in ("000000", "123456", "", row.code_hash):
        with pytest.raises(HTTPException) as refused:
            otp.check_code(db_session, purpose=otp.NO_ACCOUNT, destination=NOBODY, code=code)
        assert refused.value.status_code == 400
    # Nor is it ever taken for a sign-in or reset code.
    for purpose in (otp.SIGN_IN, otp.RESET_PASSWORD):
        with pytest.raises(HTTPException):
            otp.check_code(db_session, purpose=purpose, destination=NOBODY, code="000000")
    assert verify(account_client, "000000", NOBODY).status_code == 400
    assert count(db_session, User) == 0


@pytest.mark.parametrize(
    ("environment", "configured", "expected"),
    [
        ("production", "http://localhost:5173", LIVE_SITE_URL),
        ("production", "https://www.stomatalworld.app/", LIVE_SITE_URL),
        ("development", "http://localhost:5173/", "http://localhost:5173"),
        ("development", "http://127.0.0.1:5173", "http://127.0.0.1:5173"),
    ],
)
def test_the_links_follow_the_environment(
    asha, account_client, outbox, monkeypatch, environment, configured, expected
):
    # A localhost link is fine for the owner trying it out, never for a customer.
    monkeypatch.setattr(settings, "ENVIRONMENT", environment)
    monkeypatch.setattr(settings, "PUBLIC_SITE_URL", configured)
    # A real provider, as production needs before it sends any email at all.
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "resend")
    send(account_client, NOBODY)
    send(account_client, EMAIL)

    no_account, code_email = outbox.emails
    assert f"Create an account: {expected}/login?mode=signup\n" in no_account[2]
    assert f'href="{expected}/login"' in no_account[3]
    assert code_email[2].endswith(f"StomatalWorld\n{expected}\n")
    assert f'href="{expected}"' in code_email[3]


def test_purpose_defaults_to_sign_in(asha, account_client, outbox, db_session):
    send(account_client)
    assert challenge(db_session).purpose == "sign_in"


def test_a_blocked_account_is_sent_nothing(account_client, outbox, make_customer, db_session):
    make_customer(email=EMAIL, status="blocked")
    assert send(account_client).status_code == 202
    assert outbox.emails == []
    assert count(db_session, OtpChallenge) == 0


def test_a_deleted_account_is_told_there_is_no_account(account_client, outbox, make_customer):
    make_customer(email=EMAIL, status="deleted")
    assert send(account_client).status_code == 202
    assert outbox.codes == {}
    assert [subject for _, subject, *_ in outbox.emails] == [
        "No StomatalWorld account for this email"
    ]


def test_a_phone_with_no_account_or_a_blocked_one_is_sent_nothing(
    account_client, outbox, make_customer, db_session
):
    make_customer(phone_e164=PHONE, status="blocked")
    for phone in ("+919000000000", PHONE):
        assert send(account_client, phone, "phone").status_code == 202
    assert outbox.codes == {} and outbox.emails == []
    assert count(db_session, OtpChallenge) == 0


def test_no_account_still_waits_out_the_cooldown(account_client, outbox, db_session):
    # The limits run whether or not a code goes out, so a client over them is
    # told so either way.
    now = datetime.now(timezone.utc)
    db_session.add(
        OtpChallenge(
            channel="sms",
            destination="+919000000000",
            purpose="sign_up",
            code_hash="0" * 64,
            expires_at=now + timedelta(minutes=10),
            ip="testclient",
            created_at=now,
        )
    )
    db_session.commit()
    assert send(account_client, "+919000000000", "phone").status_code == 429


def test_asking_about_too_many_phones_with_no_account_is_capped(
    asha, account_client, outbox, monkeypatch
):
    monkeypatch.setattr(settings, "OTP_RESEND_SECONDS", 0)
    for n in range(sign_in_guard.MAX_EMPTY_CODE_REQUESTS_PER_IP):
        assert send(account_client, f"+9190000000{n:02d}", "phone").status_code == 202

    # Once capped, a real account is refused the same way, so the cap says
    # nothing about who has one.
    for destination in ("someone@example.com", EMAIL):
        response = send(account_client, destination)
        assert response.status_code == 429
        assert response.json()["detail"] == "Too many codes asked for. Try again in 15 minutes."
        assert int(response.headers["Retry-After"]) <= 15 * 60
    assert outbox.codes == {} and outbox.emails == []


def test_a_failed_send_is_a_503_and_leaves_no_code_behind(asha, account_client, outbox, db_session):
    outbox.fail = True
    response = send(account_client)

    assert response.status_code == 503
    assert response.json()["detail"] == "We couldn't send the code just now. Please try again."
    assert count(db_session, OtpChallenge) == 0

    # And it did not use up the cooldown either.
    outbox.fail = False
    assert send(account_client).status_code == 202


# ---------------------------------------------------------------- limits


def test_a_second_code_inside_the_cooldown_is_refused(asha, account_client, outbox):
    assert send(account_client).status_code == 202
    response = send(account_client)

    assert response.status_code == 429
    assert response.json()["detail"] == "Too many codes asked for. Try again in 1 minute."
    assert int(response.headers["Retry-After"]) <= settings.OTP_RESEND_SECONDS


def test_the_cooldown_passes(asha, account_client, outbox, db_session):
    send(account_client)
    row = challenge(db_session)
    row.created_at = datetime.now(timezone.utc) - timedelta(seconds=settings.OTP_RESEND_SECONDS + 1)
    db_session.commit()
    assert send(account_client).status_code == 202


def test_five_codes_an_hour_per_destination(
    asha, account_client, outbox, make_customer, monkeypatch
):
    monkeypatch.setattr(settings, "OTP_RESEND_SECONDS", 0)
    for _ in range(otp.MAX_CODES_PER_DESTINATION_PER_HOUR):
        assert send(account_client).status_code == 202

    response = send(account_client)
    assert response.status_code == 429
    assert "Try again in 60 minutes." in response.json()["detail"]
    # Someone else's inbox is unaffected.
    make_customer(email="ravi@example.com")
    assert send(account_client, "ravi@example.com").status_code == 202


def test_twenty_codes_an_hour_per_client(account_client, outbox, monkeypatch):
    monkeypatch.setattr(settings, "OTP_RESEND_SECONDS", 0)
    for n in range(otp.MAX_CODES_PER_IP_PER_HOUR):
        response = send(account_client, f"shopper{n}@example.com", purpose="sign_up")
        assert response.status_code == 202

    response = send(account_client, "one-more@example.com", purpose="sign_up")
    assert response.status_code == 429
    assert "Try again in" in response.json()["detail"]


def _fill_the_hour(db_session, how_many):
    """
    Rows as if that many codes had gone out this hour, each to its own phone from
    its own address, so that no per-destination or per-client limit is anywhere
    near. The first is the oldest, which is the one the wait is counted from.
    """
    now = datetime.now(timezone.utc)
    for n in range(how_many):
        db_session.add(
            OtpChallenge(
                channel="whatsapp",
                destination=f"+9190000{n:05d}",
                purpose="sign_in",
                code_hash="0" * 64,
                expires_at=now + timedelta(minutes=10),
                ip=f"10.1.{n // 250}.{n % 250}",
                created_at=now - timedelta(minutes=30) + timedelta(seconds=n),
            )
        )
    db_session.commit()


def test_the_hourly_ceiling_on_all_codes_refuses_once_reached(
    asha, account_client, outbox, db_session, monkeypatch
):
    monkeypatch.setattr(settings, "OTP_MAX_PER_HOUR", 40)
    _fill_the_hour(db_session, 40)

    response = send(account_client)
    assert response.status_code == 429
    assert "Try again in" in response.json()["detail"]
    assert outbox.emails == [] and outbox.codes == {}
    assert count(db_session, OtpChallenge) == 40


def test_below_the_ceiling_codes_go_out_as_before(
    asha, account_client, outbox, db_session, monkeypatch
):
    monkeypatch.setattr(settings, "OTP_MAX_PER_HOUR", 40)
    _fill_the_hour(db_session, 39)

    assert send(account_client).status_code == 202
    assert EMAIL in outbox.codes
    # That was the fortieth, so the next, from anyone, is the one refused.
    assert send(account_client, PHONE, "phone").status_code == 429


def test_the_ceiling_counts_across_destinations_and_clients(
    account_client, outbox, db_session, monkeypatch
):
    monkeypatch.setattr(settings, "OTP_RESEND_SECONDS", 0)
    monkeypatch.setattr(settings, "OTP_MAX_PER_HOUR", 30)
    # Thirty codes, each to its own phone and its own address: no phone has
    # had more than one, and no address more than one, so only the total sees them.
    _fill_the_hour(db_session, 30)
    per_phone = db_session.scalars(
        select(func.count()).select_from(OtpChallenge).group_by(OtpChallenge.destination)
    ).all()
    per_client = db_session.scalars(
        select(func.count()).select_from(OtpChallenge).group_by(OtpChallenge.ip)
    ).all()
    assert max(per_phone) == 1 and max(per_client) == 1

    # A newcomer from an address and a phone never seen before is turned away.
    response = send(account_client, "+919123456789", "phone", purpose="sign_up")
    assert response.status_code == 429
    assert outbox.codes == {}


def test_the_ceiling_covers_the_no_account_email_too(
    account_client, outbox, db_session, monkeypatch
):
    monkeypatch.setattr(settings, "OTP_MAX_PER_HOUR", 30)
    _fill_the_hour(db_session, 30)

    # An email with no account would be sent the no-account email, which costs
    # the shop a send as well, so it is refused the same way.
    response = send(account_client, NOBODY)
    assert response.status_code == 429
    assert outbox.emails == []


def test_the_ceiling_is_a_429_with_a_retry_after_that_ends_when_the_oldest_ages_out(
    asha, account_client, outbox, db_session, monkeypatch
):
    monkeypatch.setattr(settings, "OTP_MAX_PER_HOUR", 30)
    _fill_the_hour(db_session, 30)

    response = send(account_client)
    assert response.status_code == 429
    # The oldest row is about 30 minutes old, so about 30 minutes remain.
    assert 29 * 60 <= int(response.headers["Retry-After"]) <= 30 * 60
    assert response.json()["detail"] == "Too many codes asked for. Try again in 30 minutes."


def test_the_ceiling_comes_back_as_the_hour_rolls_on(
    asha, account_client, outbox, db_session, monkeypatch
):
    monkeypatch.setattr(settings, "OTP_MAX_PER_HOUR", 30)
    _fill_the_hour(db_session, 30)
    assert send(account_client).status_code == 429

    for row in db_session.scalars(select(OtpChallenge)):
        row.created_at -= timedelta(minutes=31)
    db_session.commit()
    assert send(account_client).status_code == 202


def test_hitting_the_ceiling_is_logged_as_an_error_for_the_owner(
    asha, account_client, outbox, db_session, caplog, monkeypatch
):
    monkeypatch.setattr(settings, "OTP_MAX_PER_HOUR", 30)
    _fill_the_hour(db_session, 30)

    with caplog.at_level(logging.ERROR, logger="stomatalworld.otp"):
        send(account_client)

    [record] = [r for r in caplog.records if r.name == "stomatalworld.otp"]
    assert record.levelno == logging.ERROR
    assert "OTP_MAX_PER_HOUR" in record.getMessage() and "30" in record.getMessage()


def test_an_ordinary_refusal_is_not_logged_as_an_error(
    asha, account_client, outbox, caplog, monkeypatch
):
    monkeypatch.setattr(settings, "OTP_RESEND_SECONDS", 0)
    for _ in range(otp.MAX_CODES_PER_DESTINATION_PER_HOUR):
        send(account_client)

    with caplog.at_level(logging.ERROR, logger="stomatalworld.otp"):
        assert send(account_client).status_code == 429
    assert [r for r in caplog.records if r.name == "stomatalworld.otp"] == []


def test_the_hourly_allowance_comes_back(asha, account_client, outbox, db_session, monkeypatch):
    monkeypatch.setattr(settings, "OTP_RESEND_SECONDS", 0)
    for _ in range(otp.MAX_CODES_PER_DESTINATION_PER_HOUR):
        send(account_client)
    for row in db_session.scalars(select(OtpChallenge)):
        row.created_at -= timedelta(minutes=61)
    db_session.commit()

    assert send(account_client).status_code == 202


def test_old_rows_are_cleared_as_codes_are_sent(
    asha, account_client, outbox, db_session, make_customer
):
    make_customer(email="ravi@example.com")
    send(account_client)
    challenge(db_session).created_at -= timedelta(days=2)
    db_session.commit()

    send(account_client, "ravi@example.com")
    assert [row.destination for row in db_session.scalars(select(OtpChallenge))] == [
        "ravi@example.com"
    ]


# ---------------------------------------------------------------- verifying


def test_a_customer_signs_in_with_a_code(asha, account_client, outbox, db_session):
    send(account_client)
    response = verify(account_client, outbox.codes[EMAIL])

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == settings.CUSTOMER_ACCESS_TOKEN_MINUTES * 60
    assert body["user"]["is_new"] is False
    assert body["user"]["public_id"] == asha.public_id
    assert body["user"]["email"] == EMAIL and body["user"]["phone"] == PHONE
    assert "sw_refresh" in response.cookies
    assert count(db_session, UserSession) == 1
    assert challenge(db_session).consumed_at is not None

    # The access token works on a customer route.
    me = account_client.post(
        "/api/v1/account/auth/logout-all",
        headers={"Authorization": f"Bearer {body['access_token']}"},
    )
    assert me.status_code == 204


def test_a_code_never_makes_an_account(asha, account_client, outbox, db_session):
    send(account_client)
    code = outbox.codes[EMAIL]
    # The account lets go of the email while the code is out.
    asha.email = "asha.new@example.com"
    db_session.commit()

    # The old sign-up fields are ignored, not obeyed.
    response = verify(account_client, code, accept_terms=True, name="Asha")
    assert response.status_code == 400
    assert response.json()["detail"] == otp.WRONG_CODE
    assert count(db_session, User) == 1
    assert "sw_refresh" not in response.cookies


def test_a_sign_up_code_does_not_sign_in(account_client, outbox, make_customer):
    send(account_client, "new@example.com", purpose="sign_up")
    # Not even if an account turns up with that email by the time it is typed.
    make_customer(email="new@example.com")
    response = verify(account_client, outbox.codes["new@example.com"], "new@example.com")
    assert response.status_code == 400
    assert response.json()["detail"] == otp.WRONG_CODE


def test_a_reset_code_does_not_sign_in(asha, account_client, outbox):
    send(account_client, purpose="reset_password")
    response = verify(account_client, outbox.codes[EMAIL])
    assert response.status_code == 400
    assert response.json()["detail"] == otp.WRONG_CODE


def test_a_customer_signs_in_by_phone_without_agreeing_again(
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


def test_a_wrong_code_is_refused_and_counted(asha, account_client, outbox, db_session):
    send(account_client)
    response = verify(account_client, wrong(outbox.codes[EMAIL]))

    assert response.status_code == 400
    assert response.json()["detail"] == otp.WRONG_CODE
    db_session.expire_all()
    assert challenge(db_session).attempts == 1
    assert count(db_session, UserSession) == 0


def test_the_code_dies_after_the_last_attempt(asha, account_client, outbox, db_session):
    send(account_client)
    code = outbox.codes[EMAIL]
    for _ in range(settings.OTP_MAX_ATTEMPTS):
        assert verify(account_client, wrong(code)).status_code == 400

    # Even the right code is no good now, and the answer is the same.
    response = verify(account_client, code)
    assert response.status_code == 400
    assert response.json()["detail"] == otp.WRONG_CODE


def test_an_expired_code_is_refused(asha, account_client, outbox, db_session):
    send(account_client)
    challenge(db_session).expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db_session.commit()

    response = verify(account_client, outbox.codes[EMAIL])
    assert response.status_code == 400
    assert response.json()["detail"] == otp.WRONG_CODE


def test_a_code_works_once(asha, account_client, outbox):
    send(account_client)
    code = outbox.codes[EMAIL]
    assert verify(account_client, code).status_code == 200

    again = verify(account_client, code)
    assert again.status_code == 400
    assert again.json()["detail"] == otp.WRONG_CODE


def test_only_the_newest_code_counts(asha, account_client, outbox, db_session, monkeypatch):
    monkeypatch.setattr(settings, "OTP_RESEND_SECONDS", 0)
    send(account_client)
    first = outbox.codes[EMAIL]
    send(account_client)
    second = outbox.codes[EMAIL]
    if first == second:
        pytest.skip("the two random codes happened to match")

    assert verify(account_client, first).status_code == 400
    assert verify(account_client, second).status_code == 200


def test_a_sign_in_code_cannot_be_used_for_another_destination(asha, account_client, outbox):
    send(account_client)
    response = verify(account_client, outbox.codes[EMAIL], "ravi@example.com")
    assert response.status_code == 400


def test_an_account_blocked_after_the_code_was_sent_cannot_sign_in(
    asha, account_client, outbox, db_session
):
    send(account_client)
    asha.status = "blocked"
    db_session.commit()
    response = verify(account_client, outbox.codes[EMAIL])

    assert response.status_code == 403
    assert response.json()["detail"] == "This account can't sign in"
    assert "sw_refresh" not in response.cookies


# ---------------------------------------------------------------- console senders in production


NO_EMAIL_CODES = "Sign-in codes by email aren't available yet."
NO_MOBILE_CODES = "Sign-in codes by mobile aren't available yet."


@pytest.fixture
def production(monkeypatch):
    """Production with both senders still the console stand-ins."""
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "console")
    monkeypatch.setattr(settings, "PHONE_OTP_PROVIDER", "console")


@pytest.mark.parametrize(
    "channel, destination, purpose, detail",
    [
        ("email", EMAIL, "sign_in", NO_EMAIL_CODES),  # send_code
        ("email", NOBODY, "sign_in", NO_EMAIL_CODES),  # send_no_account
        ("email", NOBODY, "reset_password", NO_EMAIL_CODES),  # send_no_account
        ("email", "new@example.com", "sign_up", NO_EMAIL_CODES),  # send_code
        ("phone", PHONE, "sign_in", NO_MOBILE_CODES),  # send_code
        ("phone", "+919000000000", "sign_in", NO_MOBILE_CODES),  # nobody: same answer
        ("phone", "+919000000000", "sign_up", NO_MOBILE_CODES),  # send_code
    ],
)
def test_in_production_a_console_channel_sends_and_stores_nothing(
    asha, account_client, outbox, db_session, production, channel, destination, purpose, detail
):
    response = send(account_client, destination, channel, purpose=purpose)

    assert response.status_code == 503
    assert response.json()["detail"] == detail
    assert outbox.codes == {} and outbox.emails == []
    assert count(db_session, OtpChallenge) == 0


@pytest.mark.parametrize(
    "channel, destination, detail",
    [("email", "new@example.com", NO_EMAIL_CODES), ("phone", "98765 43210", NO_MOBILE_CODES)],
)
def test_in_production_adding_a_contact_on_a_console_channel_is_refused(
    account_client, outbox, db_session, make_customer, production, channel, destination, detail
):
    _, headers = make_customer(email="ravi@example.com")
    response = account_client.post(
        "/api/v1/account/auth/verify/send",
        json={"channel": channel, "destination": destination},
        headers=headers,
    )

    assert response.status_code == 503
    assert response.json()["detail"] == detail
    assert outbox.codes == {} and outbox.emails == []
    assert count(db_session, OtpChallenge) == 0


@pytest.mark.parametrize("channel", ["email", "phone"])
def test_the_send_paths_themselves_refuse_a_console_channel(
    db_session, outbox, production, channel
):
    """The guarantee sits on otp's own send paths, whoever calls them."""
    destination = EMAIL if channel == "email" else PHONE
    with pytest.raises(HTTPException) as refused:
        otp.send_code(
            db_session, purpose="sign_in", channel=channel, destination=destination, ip="1.2.3.4"
        )
    assert refused.value.status_code == 503

    if channel == "email":
        with pytest.raises(HTTPException) as refused:
            otp.send_no_account(db_session, purpose="sign_in", destination=NOBODY, ip="1.2.3.4")
        assert refused.value.status_code == 503
    assert outbox.codes == {} and outbox.emails == []
    assert count(db_session, OtpChallenge) == 0


def test_in_production_a_real_sender_still_sends(asha, account_client, outbox, production, monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "resend")
    assert send(account_client).status_code == 202
    assert EMAIL in outbox.codes
    # The phone is still console, and still refused.
    assert send(account_client, PHONE, "phone").status_code == 503
