"""Signing up with a proved email or mobile, signing in with a password, and resetting it."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.core.security import verify_password
from app.models.customer import OtpChallenge, SignInFailure, User, UserConsent, UserSession
from app.services.accounts import otp, passwords, sign_in_guard
from tests.test_account_auth_otp import Outbox, wrong

AUTH = "/api/v1/account/auth"
EMAIL = "asha@example.com"
PHONE = "+919876543210"
PASSWORD = "green-fern-42"
NO_MATCH = "That email or mobile number and password don't match."
LOCKED = "Too many failed sign-in attempts. Try again in 15 minutes."


@pytest.fixture
def outbox(monkeypatch):
    box = Outbox()
    monkeypatch.setattr(otp, "get_email_sender", lambda: box)
    monkeypatch.setattr(otp, "get_phone_otp_sender", lambda: box)
    return box


@pytest.fixture
def asha(make_customer):
    """A customer who already has a password."""
    user, _ = make_customer(
        email=EMAIL, phone_e164=PHONE, password_hash=passwords.new_hash(PASSWORD)
    )
    return user


def send(client, destination, channel="email", purpose="sign_in"):
    return client.post(
        f"{AUTH}/otp/send",
        json={"channel": channel, "destination": destination, "purpose": purpose},
    )


# Each way to sign up: the channel, what the customer types, and how it is stored.
CHANNELS = {
    "email": ("Asha@Example.com", EMAIL),
    "phone": ("98765 43210", PHONE),
}


def send_sign_up_code(client, outbox, channel="email") -> str:
    typed, stored = CHANNELS[channel]
    assert send(client, typed, channel, "sign_up").status_code == 202
    return outbox.codes[stored]


def sign_up(client, code, channel="email", **overrides):
    body = {
        "name": " Asha Raman ",
        "channel": channel,
        "destination": CHANNELS[channel][0],
        "password": PASSWORD,
        "code": code,
        "accept_terms": True,
        **overrides,
    }
    return client.post(f"{AUTH}/signup", json=body)


def login(client, identifier=EMAIL, password=PASSWORD):
    return client.post(f"{AUTH}/login", json={"identifier": identifier, "password": password})


def reset(client, code, password="new-password-9", destination=EMAIL, channel="email"):
    return client.post(
        f"{AUTH}/password/reset",
        json={"channel": channel, "destination": destination, "code": code, "password": password},
    )


def challenges(db_session, destination) -> list[OtpChallenge]:
    db_session.expire_all()
    return db_session.scalars(
        select(OtpChallenge).where(OtpChallenge.destination == destination)
    ).all()


def untouched(db_session, *destinations) -> bool:
    """Every code sent to these is still unused and has no wrong guesses against it."""
    rows = [row for d in destinations for row in challenges(db_session, d)]
    return bool(rows) and all(r.consumed_at is None and r.attempts == 0 for r in rows)


def count(db_session, model) -> int:
    return db_session.scalar(select(func.count()).select_from(model))


# ---------------------------------------------------------------- sign-up codes


@pytest.mark.parametrize(
    ("channel", "what"), [("email", "email"), ("phone", "mobile number")]
)
def test_a_sign_up_code_for_a_taken_contact_is_refused(
    asha, account_client, outbox, db_session, channel, what
):
    response = send(account_client, CHANNELS[channel][0], channel, "sign_up")

    assert response.status_code == 409
    assert response.json()["detail"] == {
        "code": "account_exists",
        "message": f"There's already an account with this {what}. Sign in instead.",
    }
    assert outbox.codes == {}
    assert count(db_session, OtpChallenge) == 0


@pytest.mark.parametrize("channel", ["email", "phone"])
def test_a_sign_up_code_goes_to_a_free_contact(account_client, outbox, db_session, channel):
    response = send(account_client, CHANNELS[channel][0], channel, "sign_up")

    assert response.status_code == 202
    stored = CHANNELS[channel][1]
    assert stored in outbox.codes
    assert challenges(db_session, stored)[0].purpose == "sign_up"


def test_a_sign_up_email_reads_as_a_confirmation(account_client, outbox):
    send(account_client, EMAIL, "email", "sign_up")
    assert "confirmation code" in outbox.emails[0][1]


def test_a_deleted_account_lets_go_of_its_contacts(account_client, outbox, make_customer):
    _, headers = make_customer(email=EMAIL, phone_e164=PHONE)
    deleted = account_client.request(
        "DELETE", "/api/v1/account/me", headers=headers, json={"confirm": "DELETE"}
    )
    assert deleted.status_code == 204

    assert sign_up(account_client, send_sign_up_code(account_client, outbox)).status_code == 200


# ---------------------------------------------------------------- signing up


@pytest.mark.parametrize("channel", ["email", "phone"])
def test_a_new_customer_signs_up_with_one_contact(account_client, outbox, db_session, channel):
    response = sign_up(account_client, send_sign_up_code(account_client, outbox, channel), channel)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["user"]["is_new"] is True
    assert body["user"]["name"] == "Asha Raman"
    if channel == "email":
        assert body["user"]["email"] == EMAIL and body["user"]["phone"] is None
    else:
        assert body["user"]["phone"] == PHONE and body["user"]["email"] is None
    assert "sw_refresh" in response.cookies

    user = db_session.scalar(select(User))
    if channel == "email":
        assert user.email_verified_at is not None
        assert user.phone_e164 is None and user.phone_verified_at is None
    else:
        assert user.phone_verified_at is not None
        assert user.email is None and user.email_verified_at is None
    assert user.last_login_at is not None
    assert user.password_hash and PASSWORD not in user.password_hash
    assert verify_password(PASSWORD, user.password_hash)
    assert {c.document for c in db_session.scalars(select(UserConsent))} == {"terms", "privacy"}
    assert count(db_session, UserSession) == 1
    assert all(row.consumed_at for row in challenges(db_session, CHANNELS[channel][1]))

    # And the password works from now on, with the contact signed up with.
    assert login(account_client, CHANNELS[channel][1]).status_code == 200


def test_another_contact_sent_along_is_ignored_and_never_stored(account_client, outbox, db_session):
    code = send_sign_up_code(account_client, outbox)
    response = sign_up(account_client, code, phone="98765 43210", phone_code="123456", email_code=code)

    assert response.status_code == 200, response.text
    user = db_session.scalar(select(User))
    assert user.phone_e164 is None and user.phone_verified_at is None


@pytest.mark.parametrize("channel", ["email", "phone"])
def test_signing_up_needs_the_terms_and_keeps_the_code(account_client, outbox, db_session, channel):
    code = send_sign_up_code(account_client, outbox, channel)

    refused = sign_up(account_client, code, channel, accept_terms=False)
    assert refused.status_code == 400
    assert refused.json()["detail"]["code"] == "terms_required"
    assert count(db_session, User) == 0
    assert untouched(db_session, CHANNELS[channel][1])

    assert sign_up(account_client, code, channel).status_code == 200


@pytest.mark.parametrize("channel", ["email", "phone"])
def test_a_wrong_code_is_not_used_up_and_says_so(account_client, outbox, db_session, channel):
    code = send_sign_up_code(account_client, outbox, channel)
    response = sign_up(account_client, wrong(code), channel)

    assert response.status_code == 400
    assert response.json()["detail"] == {"code": "wrong_code", "message": otp.WRONG_CODE}
    assert count(db_session, User) == 0
    assert challenges(db_session, CHANNELS[channel][1])[0].consumed_at is None

    # The right code still works afterwards.
    assert sign_up(account_client, code, channel).status_code == 200


def test_a_code_to_the_other_contact_does_not_count(account_client, outbox, db_session):
    """A code sent to the mobile cannot sign up the email, and the other way round."""
    phone_code = send_sign_up_code(account_client, outbox, "phone")
    response = sign_up(account_client, phone_code, "email")
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "wrong_code"
    assert count(db_session, User) == 0


@pytest.mark.parametrize("channel", ["email", "phone"])
def test_a_sign_in_code_cannot_sign_up(account_client, outbox, make_customer, db_session, channel):
    # Someone with an account asks for a sign-in code, then tries it on the sign-up form.
    make_customer(**({"email": EMAIL} if channel == "email" else {"phone_e164": PHONE}))
    send(account_client, CHANNELS[channel][0], channel, "sign_in")

    response = sign_up(account_client, outbox.codes[CHANNELS[channel][1]], channel)
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "wrong_code"
    assert count(db_session, User) == 1


@pytest.mark.parametrize(
    "password",
    ["seven77", "x" * 73, "\u00e9" * 37],  # the last is 37 characters but 74 bytes
)
def test_a_password_outside_the_rule_is_refused(account_client, outbox, db_session, password):
    code = send_sign_up_code(account_client, outbox)
    response = sign_up(account_client, code, password=password)

    assert response.status_code == 422
    assert response.json()["detail"] == "Use 8 to 72 characters for your password."
    assert count(db_session, User) == 0
    assert untouched(db_session, EMAIL)


@pytest.mark.parametrize("password", ["eight888", "x" * 72, "\u00e9" * 36])
def test_a_password_at_the_edges_of_the_rule_is_fine(account_client, outbox, password):
    code = send_sign_up_code(account_client, outbox, "phone")
    assert sign_up(account_client, code, "phone", password=password).status_code == 200
    assert login(account_client, PHONE, password).status_code == 200


@pytest.mark.parametrize("name", ["", "   ", "a" * 121])
def test_a_name_is_needed(account_client, outbox, db_session, name):
    response = sign_up(account_client, send_sign_up_code(account_client, outbox), name=name)
    assert response.status_code == 422
    assert response.json()["detail"] == "Enter your name."
    assert untouched(db_session, EMAIL)


@pytest.mark.parametrize(
    ("channel", "value", "message"),
    [
        ("email", "not-an-email", "Enter a valid email address."),
        ("phone", "12345", "Enter a 10-digit Indian mobile number."),
    ],
)
def test_a_bad_contact_gets_a_plain_sentence(account_client, outbox, channel, value, message):
    response = sign_up(account_client, "123456", channel, destination=value)
    assert response.status_code == 422
    assert response.json()["detail"] == message


@pytest.mark.parametrize(
    ("channel", "taken", "what"),
    [("email", {"email": EMAIL}, "email"), ("phone", {"phone_e164": PHONE}, "mobile number")],
)
def test_a_contact_taken_after_the_code_was_sent_is_a_conflict(
    account_client, outbox, make_customer, db_session, channel, taken, what
):
    code = send_sign_up_code(account_client, outbox, channel)
    make_customer(**taken)

    response = sign_up(account_client, code, channel)
    assert response.status_code == 409
    assert response.json()["detail"] == {
        "code": "account_exists",
        "message": f"There's already an account with this {what}. Sign in instead.",
    }
    assert count(db_session, User) == 1
    assert untouched(db_session, CHANNELS[channel][1])


# ---------------------------------------------------------------- signing in with a password


@pytest.mark.parametrize(
    "identifier",
    [EMAIL, " Asha@Example.COM ", "9876543210", "+919876543210", "98765 43210", "098765-43210"],
)
def test_a_customer_signs_in_with_email_or_mobile(asha, account_client, db_session, identifier):
    response = login(account_client, identifier)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["user"]["public_id"] == asha.public_id
    assert body["user"]["is_new"] is False
    assert "sw_refresh" in response.cookies
    db_session.refresh(asha)
    assert asha.last_login_at is not None
    assert count(db_session, UserSession) == 1


def test_every_way_of_getting_it_wrong_gets_one_answer(
    asha, account_client, make_customer
):
    make_customer(email="google@example.com")  # no password: Google or an old code account
    make_customer(email="blocked@example.com", status="blocked",
                  password_hash=passwords.new_hash(PASSWORD))
    make_customer(email="gone@example.com", status="deleted",
                  password_hash=passwords.new_hash(PASSWORD))

    answers = [
        login(account_client, EMAIL, "not-the-password"),
        login(account_client, "nobody@example.com"),
        login(account_client, "9000000000"),
        login(account_client, "google@example.com"),
        login(account_client, "blocked@example.com"),
        login(account_client, "gone@example.com"),
        login(account_client, EMAIL, "x" * 200),
    ]
    for answer in answers:
        assert answer.status_code == 401
        assert answer.json() == {"detail": NO_MATCH}
        assert "sw_refresh" not in answer.cookies


@pytest.mark.parametrize("identifier", ["", "12345", "not an email@", "+14155550100"])
def test_an_identifier_that_is_neither_is_a_plain_sentence(account_client, identifier):
    response = login(account_client, identifier)
    assert response.status_code == 422
    assert response.json()["detail"] == "Enter your email or 10-digit mobile number."


def test_one_account_locks_after_too_many_wrong_passwords(asha, account_client, db_session):
    for _ in range(sign_in_guard.MAX_PASSWORD_FAILURES_PER_ACCOUNT):
        assert login(account_client, EMAIL, "wrong-password").status_code == 401

    # Even the right password is turned away now, in any form of the identifier.
    for identifier in (EMAIL, "asha@example.com "):
        locked = login(account_client, identifier)
        assert locked.status_code == 429
        assert locked.json()["detail"] == LOCKED
        assert 0 < int(locked.headers["Retry-After"]) <= 15 * 60

    # The lock is on that account, not on this client.
    assert login(account_client, PHONE).status_code == 200

    # Nothing in the table names the customer.
    keys = [row.key for row in db_session.scalars(select(SignInFailure))]
    assert keys and not any("asha" in key or "9876543210" in key for key in keys)


def test_mobile_forms_share_one_lock(asha, account_client):
    for form in ("9876543210", "+919876543210", "98765 43210", "09876543210", "919876543210"):
        login(account_client, form, "wrong-password")
    assert login(account_client, PHONE).status_code == 429


def test_an_unknown_account_locks_the_same_way(account_client):
    for _ in range(sign_in_guard.MAX_PASSWORD_FAILURES_PER_ACCOUNT):
        assert login(account_client, "nobody@example.com").status_code == 401
    locked = login(account_client, "nobody@example.com")
    assert locked.status_code == 429
    assert locked.json()["detail"] == LOCKED


def test_one_client_locks_after_too_many_wrong_passwords(
    asha, account_client, monkeypatch
):
    monkeypatch.setattr(sign_in_guard, "MAX_PASSWORD_FAILURES_PER_IP", 3)
    for n in range(3):
        assert login(account_client, f"shopper{n}@example.com").status_code == 401

    # A fresh account, right password: this client is still shut out.
    locked = login(account_client, EMAIL)
    assert locked.status_code == 429
    assert locked.json()["detail"] == LOCKED
    assert "Retry-After" in locked.headers


def test_a_locked_account_can_still_sign_in_with_a_code(asha, account_client, outbox):
    for _ in range(sign_in_guard.MAX_PASSWORD_FAILURES_PER_ACCOUNT):
        login(account_client, EMAIL, "wrong-password")
    assert login(account_client).status_code == 429

    send(account_client, EMAIL)
    response = account_client.post(
        f"{AUTH}/otp/verify",
        json={"channel": "email", "destination": EMAIL, "code": outbox.codes[EMAIL]},
    )
    assert response.status_code == 200


def test_a_right_password_clears_the_count(asha, account_client, db_session):
    limit = sign_in_guard.MAX_PASSWORD_FAILURES_PER_ACCOUNT
    for _ in range(limit - 1):
        login(account_client, EMAIL, "wrong-password")
    assert login(account_client).status_code == 200
    key = sign_in_guard.password_account_key(EMAIL)
    db_session.expire_all()
    assert db_session.get(SignInFailure, key) is None

    # A fresh allowance: as many wrong guesses again before a lock.
    for _ in range(limit - 1):
        assert login(account_client, EMAIL, "wrong-password").status_code == 401
    assert login(account_client).status_code == 200


def test_a_lock_runs_out(asha, account_client, db_session):
    for _ in range(sign_in_guard.MAX_PASSWORD_FAILURES_PER_ACCOUNT):
        login(account_client, EMAIL, "wrong-password")
    for row in db_session.scalars(select(SignInFailure)):
        row.locked_until = datetime.now(timezone.utc) - timedelta(seconds=1)
    db_session.commit()

    assert login(account_client).status_code == 200


# ---------------------------------------------------------------- resetting a password


def test_a_reset_sets_a_password_that_works(account_client, outbox, make_customer, db_session):
    # An account from before passwords: it has none yet.
    user, _ = make_customer(email=EMAIL, phone_e164=PHONE)
    assert login(account_client, EMAIL, "new-password-9").status_code == 401

    send(account_client, PHONE, "phone", "reset_password")
    response = reset(
        account_client, outbox.codes[PHONE], destination="98765 43210", channel="phone"
    )

    assert response.status_code == 200, response.text
    assert response.json()["user"]["public_id"] == user.public_id
    assert response.json()["user"]["is_new"] is False
    assert "sw_refresh" in response.cookies
    assert all(row.consumed_at for row in challenges(db_session, PHONE))
    assert login(account_client, EMAIL, "new-password-9").status_code == 200


def test_a_reset_signs_every_other_device_out(asha, account_client, outbox, db_session):
    assert login(account_client).status_code == 200
    old_cookie = account_client.cookies["sw_refresh"]

    send(account_client, EMAIL, purpose="reset_password")
    assert reset(account_client, outbox.codes[EMAIL]).status_code == 200
    new_cookie = account_client.cookies["sw_refresh"]

    account_client.cookies.clear()
    account_client.cookies.set("sw_refresh", old_cookie)
    assert account_client.post(f"{AUTH}/refresh").status_code == 401

    # The device that reset it stays signed in.
    account_client.cookies.clear()
    account_client.cookies.set("sw_refresh", new_cookie)
    assert account_client.post(f"{AUTH}/refresh").status_code == 200

    # And the old password is gone.
    assert login(account_client).status_code == 401


def test_a_reset_with_a_wrong_code_is_refused(asha, account_client, outbox, db_session):
    send(account_client, EMAIL, purpose="reset_password")
    response = reset(account_client, wrong(outbox.codes[EMAIL]))

    assert response.status_code == 400
    assert response.json()["detail"] == otp.WRONG_CODE
    assert login(account_client).status_code == 200


def test_a_reset_checks_the_password_before_the_code(asha, account_client, outbox, db_session):
    send(account_client, EMAIL, purpose="reset_password")
    response = reset(account_client, outbox.codes[EMAIL], password="short")

    assert response.status_code == 422
    assert response.json()["detail"] == "Use 8 to 72 characters for your password."
    assert untouched(db_session, EMAIL)


def test_a_sign_in_code_cannot_reset_a_password(asha, account_client, outbox):
    send(account_client, EMAIL, purpose="sign_in")
    response = reset(account_client, outbox.codes[EMAIL])
    assert response.status_code == 400
    assert response.json()["detail"] == otp.WRONG_CODE


def test_a_reset_lifts_a_password_lock(asha, account_client, outbox):
    for _ in range(sign_in_guard.MAX_PASSWORD_FAILURES_PER_ACCOUNT):
        login(account_client, PHONE, "wrong-password")
    assert login(account_client, PHONE).status_code == 429

    send(account_client, EMAIL, purpose="reset_password")
    assert reset(account_client, outbox.codes[EMAIL]).status_code == 200
    assert login(account_client, PHONE, "new-password-9").status_code == 200


def test_a_blocked_account_cannot_reset(asha, account_client, outbox, db_session):
    send(account_client, EMAIL, purpose="reset_password")
    asha.status = "blocked"
    db_session.commit()

    response = reset(account_client, outbox.codes[EMAIL])
    assert response.status_code == 403
    assert response.json()["detail"] == "This account can't sign in"
