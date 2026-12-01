"""The customer's profile, consent, data export and account deletion (/api/v1/account/me)."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.models.customer import (
    Address,
    OtpChallenge,
    SignInFailure,
    User,
    UserConsent,
    UserIdentity,
    UserSession,
)
from app.services.accounts import consent, passwords, sign_in_guard

ME = "/api/v1/account/me"

ADDRESS = {
    "recipient_name": "Asha Raman",
    "recipient_phone": "98765 43210",
    "line1": "Flat 4B, Lotus Apartments",
    "line2": "12 Lake Road, T. Nagar",
    "landmark": "Opposite the temple",
    "city": "Chennai",
    "state": "Tamil Nadu",
    "pincode": "600017",
}


def _now():
    return datetime.now(timezone.utc)


def _add_session(db, user, token_hash="a" * 64, **fields):
    session = UserSession(
        user_id=user.id,
        token_hash=token_hash,
        expires_at=_now() + timedelta(days=30),
        user_agent=fields.pop("user_agent", "Firefox on Android"),
        ip=fields.pop("ip", "203.0.113.7"),
        **fields,
    )
    db.add(session)
    db.commit()
    return session


def _add_identity(db, user):
    identity = UserIdentity(
        user_id=user.id,
        provider="google",
        provider_subject="google-sub-1234567890",
        email_at_provider="asha@gmail.com",
    )
    db.add(identity)
    db.commit()
    return identity


def _add_challenge(db, destination, user=None, consumed=False):
    challenge = OtpChallenge(
        channel="email",
        destination=destination,
        purpose="sign_in",
        code_hash="c" * 64,
        expires_at=_now() + timedelta(minutes=10),
        consumed_at=_now() if consumed else None,
        user_id=user.id if user else None,
    )
    db.add(challenge)
    db.commit()
    return challenge


def _agree(db, user, terms=consent.TERMS_VERSION, privacy=consent.PRIVACY_VERSION):
    db.add(UserConsent(user_id=user.id, document="terms", version=terms))
    db.add(UserConsent(user_id=user.id, document="privacy", version=privacy))
    db.commit()


# ------------------------------------------------------------------ reading


def test_every_route_needs_a_signed_in_customer(account_client):
    for method, path in [
        ("get", ME),
        ("patch", ME),
        ("delete", ME),
        ("get", f"{ME}/consents"),
        ("post", f"{ME}/consents"),
        ("get", f"{ME}/export"),
    ]:
        assert account_client.request(method.upper(), path).status_code == 401, path


def test_an_admin_token_is_not_a_customer(account_client, admin_headers):
    assert account_client.get(ME, headers=admin_headers).status_code == 401


def test_read_profile(account_client, make_customer):
    user, headers = make_customer(email="asha@example.com", phone_e164="+919876543210")
    response = account_client.get(ME, headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["public_id"] == user.public_id
    assert body["name"] == "Asha"
    assert body["email"] == "asha@example.com"
    assert body["email_verified"] is True
    assert body["phone"] == "+919876543210"
    assert body["phone_verified"] is True
    assert body["marketing_opt_in"] is False
    assert body["created_at"]
    assert response.headers["cache-control"] == "private, no-store"
    # Nothing internal leaks out.
    assert "id" not in body and "status" not in body


def test_missing_fills_in_until_ready_to_order(account_client, make_customer, db_session):
    user, headers = make_customer(name="", email="asha@example.com", email_verified_at=None)

    body = account_client.get(ME, headers=headers).json()
    # An unverified email is not a gap: only the mobile has to be proved.
    assert body["missing"] == ["name", "phone", "address"]
    assert body["ready_to_order"] is False
    assert body["email_verified"] is False

    account_client.patch(ME, headers=headers, json={"name": "Asha Raman"})
    assert account_client.get(ME, headers=headers).json()["missing"] == ["phone", "address"]

    # An unverified phone still counts as missing.
    user.phone_e164 = "+919876543210"
    db_session.commit()
    assert account_client.get(ME, headers=headers).json()["missing"] == ["phone", "address"]
    user.phone_verified_at = _now()
    db_session.commit()
    assert account_client.get(ME, headers=headers).json()["missing"] == ["address"]

    assert account_client.post(
        "/api/v1/account/addresses", headers=headers, json=ADDRESS
    ).status_code == 201
    body = account_client.get(ME, headers=headers).json()
    assert body["missing"] == []
    assert body["ready_to_order"] is True
    # Ready to order with the email still unproved.
    assert body["email_verified"] is False


def test_a_mobile_only_customer_with_an_address_is_ready(account_client, make_customer):
    _, headers = make_customer(phone_e164="+919876543210")
    assert account_client.get(ME, headers=headers).json()["missing"] == ["address"]
    assert account_client.post(
        "/api/v1/account/addresses", headers=headers, json=ADDRESS
    ).status_code == 201
    body = account_client.get(ME, headers=headers).json()
    assert body["email"] is None
    assert body["missing"] == []
    assert body["ready_to_order"] is True


def test_a_deleted_address_does_not_count(account_client, make_customer):
    _, headers = make_customer(email="asha@example.com", phone_e164="+919876543210")
    created = account_client.post("/api/v1/account/addresses", headers=headers, json=ADDRESS)
    account_client.delete(f"/api/v1/account/addresses/{created.json()['id']}", headers=headers)
    assert account_client.get(ME, headers=headers).json()["missing"] == ["address"]


# ------------------------------------------------------------------ changing


def test_patch_name_and_marketing(account_client, make_customer):
    _, headers = make_customer(email="asha@example.com")
    response = account_client.patch(
        ME, headers=headers, json={"name": "  Asha Raman  ", "marketing_opt_in": True}
    )
    assert response.status_code == 200
    assert response.json()["name"] == "Asha Raman"
    assert response.json()["marketing_opt_in"] is True

    # Sending only one field leaves the other alone.
    response = account_client.patch(ME, headers=headers, json={"marketing_opt_in": False})
    assert response.json()["name"] == "Asha Raman"
    assert response.json()["marketing_opt_in"] is False


def test_patch_refuses_a_bad_name(account_client, make_customer):
    _, headers = make_customer(email="asha@example.com")
    assert account_client.patch(ME, headers=headers, json={"name": "   "}).status_code == 422
    assert account_client.patch(ME, headers=headers, json={"name": "x" * 121}).status_code == 422
    assert account_client.patch(ME, headers=headers, json={"name": "x" * 120}).status_code == 200


def test_email_and_phone_cannot_be_patched(account_client, make_customer, db_session):
    user, headers = make_customer(email="asha@example.com", phone_e164="+919876543210")
    assert account_client.patch(
        ME, headers=headers, json={"email": "thief@example.com"}
    ).status_code == 422
    assert account_client.patch(
        ME, headers=headers, json={"phone": "+919999999999"}
    ).status_code == 422
    assert account_client.patch(
        ME, headers=headers, json={"phone_e164": "+919999999999", "name": "Mallory"}
    ).status_code == 422
    db_session.refresh(user)
    assert (user.email, user.phone_e164, user.name) == ("asha@example.com", "+919876543210", "Asha")


# ------------------------------------------------------------------ consent


def test_consent_required_until_the_current_versions_are_accepted(
    account_client, make_customer, db_session
):
    user, headers = make_customer(email="asha@example.com")
    assert account_client.get(ME, headers=headers).json()["consent_required"] is True

    response = account_client.post(
        f"{ME}/consents", headers=headers, json={"accept": True}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["consent_required"] is False
    assert body["current"] == consent.CURRENT
    assert {(row["document"], row["version"]) for row in body["history"]} == set(
        consent.CURRENT.items()
    )
    assert account_client.get(ME, headers=headers).json()["consent_required"] is False

    rows = db_session.scalars(select(UserConsent).where(UserConsent.user_id == user.id)).all()
    assert len(rows) == 2
    assert all(row.ip for row in rows)


def test_an_old_version_means_asking_again(account_client, make_customer, db_session):
    user, headers = make_customer(email="asha@example.com")
    _agree(db_session, user, terms="2020-01-01")
    assert account_client.get(ME, headers=headers).json()["consent_required"] is True

    _agree(db_session, user)
    assert account_client.get(ME, headers=headers).json()["consent_required"] is False
    history = account_client.get(f"{ME}/consents", headers=headers).json()["history"]
    assert len(history) == 4


def test_consent_must_be_an_explicit_yes(account_client, make_customer):
    _, headers = make_customer(email="asha@example.com")
    assert account_client.post(f"{ME}/consents", headers=headers, json={}).status_code == 422
    assert account_client.post(
        f"{ME}/consents", headers=headers, json={"accept": False}
    ).status_code == 422


# ------------------------------------------------------------------ export


def test_export_holds_everything_and_no_secrets(account_client, make_customer, db_session):
    user, headers = make_customer(email="asha@example.com", phone_e164="+919876543210")
    _add_identity(db_session, user)
    _add_session(db_session, user, token_hash="f" * 64)
    _agree(db_session, user)
    kept = account_client.post("/api/v1/account/addresses", headers=headers, json=ADDRESS).json()
    gone = account_client.post(
        "/api/v1/account/addresses", headers=headers, json={**ADDRESS, "label": "Work"}
    ).json()
    account_client.delete(f"/api/v1/account/addresses/{gone['id']}", headers=headers)

    response = account_client.get(f"{ME}/export", headers=headers)
    assert response.status_code == 200
    assert "attachment" in response.headers["content-disposition"]
    assert response.headers["cache-control"] == "private, no-store"
    data = response.json()

    assert data["profile"]["email"] == "asha@example.com"
    assert data["profile"]["phone"] == "+919876543210"
    assert data["sign_in_methods"] == [
        {"provider": "google", "email": "asha@gmail.com", "linked_at": data["sign_in_methods"][0]["linked_at"]}
    ]
    assert len(data["addresses"]) == 2
    assert [a["deleted_at"] is None for a in data["addresses"]] == [True, False]
    assert data["addresses"][0]["line1"] == kept["line1"]
    assert {c["document"] for c in data["consents"]} == {"terms", "privacy"}
    assert data["sessions"] == [
        {
            "device": "Firefox on Android",
            "ip": "203.0.113.7",
            "created_at": data["sessions"][0]["created_at"],
            "last_used_at": data["sessions"][0]["last_used_at"],
        }
    ]

    text = response.text
    assert "f" * 64 not in text
    assert "google-sub-1234567890" not in text
    assert "token" not in text
    assert user.public_id not in text


def test_export_never_holds_the_password(account_client, make_customer):
    hashed = passwords.new_hash("green-fern-42")
    _, headers = make_customer(email="asha@example.com", password_hash=hashed)

    response = account_client.get(f"{ME}/export", headers=headers)
    assert response.status_code == 200
    assert hashed not in response.text
    assert "password" not in response.text


# ------------------------------------------------------------------ deletion


def test_delete_needs_the_word_delete(account_client, make_customer, db_session):
    user, headers = make_customer(email="asha@example.com")
    assert account_client.request("DELETE", ME, headers=headers).status_code == 400
    assert account_client.request("DELETE", ME, headers=headers, json={}).status_code == 400
    assert account_client.request(
        "DELETE", ME, headers=headers, json={"confirm": "delete"}
    ).status_code == 400
    assert account_client.request(
        "DELETE", ME, headers=headers, json={"confirm": "yes"}
    ).status_code == 400
    db_session.refresh(user)
    assert user.status == "active"


def test_delete_anonymises_everything(account_client, make_customer, db_session):
    user, headers = make_customer(
        email="asha@example.com",
        phone_e164="+919876543210",
        avatar_url="https://example.com/asha.jpg",
        marketing_opt_in=True,
    )
    _add_identity(db_session, user)
    first = _add_session(db_session, user, token_hash="1" * 64)
    second = _add_session(db_session, user, token_hash="2" * 64)
    _agree(db_session, user)
    account_client.post("/api/v1/account/addresses", headers=headers, json=ADDRESS)
    account_client.post(
        "/api/v1/account/addresses",
        headers=headers,
        json={**ADDRESS, "label": "Work", "latitude": 13.04, "longitude": 80.23},
    )
    pending_mine = _add_challenge(db_session, "+919876543210", user=user).id
    pending_by_email = _add_challenge(db_session, "asha@example.com").id
    used = _add_challenge(db_session, "asha@example.com", consumed=True).id
    someone_else = _add_challenge(db_session, "ravi@example.com").id

    other, other_headers = make_customer(email="ravi@example.com")
    account_client.post("/api/v1/account/addresses", headers=other_headers, json=ADDRESS)

    response = account_client.request("DELETE", ME, headers=headers, json={"confirm": "DELETE"})
    assert response.status_code == 204

    db_session.expire_all()
    user = db_session.get(User, user.id)
    assert user is not None
    assert user.status == "deleted"
    assert user.name == ""
    assert user.email is None and user.email_verified_at is None
    assert user.phone_e164 is None and user.phone_verified_at is None
    assert user.avatar_url == ""
    assert user.marketing_opt_in is False

    assert db_session.scalars(
        select(UserIdentity).where(UserIdentity.user_id == user.id)
    ).all() == []

    for session in (first, second):
        db_session.refresh(session)
        assert session.revoked_at is not None

    mine = db_session.scalars(select(Address).where(Address.user_id == user.id)).all()
    assert len(mine) == 2
    for address in mine:
        assert address.deleted_at is not None
        assert address.is_default is False
        assert (address.recipient_name, address.recipient_phone) == ("", "")
        assert (address.line1, address.line2, address.landmark) == ("", "", "")
        assert (address.latitude, address.longitude) == (None, None)
        # Kept for counting where plants go; names nobody.
        assert (address.city, address.state, address.pincode) == ("Chennai", "Tamil Nadu", "600017")

    assert db_session.get(OtpChallenge, pending_mine) is None
    assert db_session.get(OtpChallenge, pending_by_email) is None
    # Used codes go too: each still names the email or phone it was sent to.
    assert db_session.get(OtpChallenge, used) is None
    assert db_session.get(OtpChallenge, someone_else) is not None

    # The legal record stays.
    assert len(
        db_session.scalars(select(UserConsent).where(UserConsent.user_id == user.id)).all()
    ) == 2

    # Someone else's things are untouched.
    other_addresses = account_client.get("/api/v1/account/addresses", headers=other_headers)
    assert other_addresses.status_code == 200
    assert other_addresses.json()[0]["line1"] == ADDRESS["line1"]


def test_delete_clears_the_password_and_its_failed_attempts(
    account_client, make_customer, db_session
):
    user, headers = make_customer(
        email="asha@example.com",
        phone_e164="+919876543210",
        password_hash=passwords.new_hash("green-fern-42"),
    )
    now = _now()
    mine = [
        sign_in_guard.password_account_key("asha@example.com"),
        sign_in_guard.password_account_key("+919876543210"),
    ]
    someone_else = sign_in_guard.password_account_key("ravi@example.com")
    for key in [*mine, someone_else]:
        db_session.add(SignInFailure(key=key, failures=2, last_failure_at=now))
    db_session.commit()

    response = account_client.request("DELETE", ME, headers=headers, json={"confirm": "DELETE"})
    assert response.status_code == 204

    db_session.expire_all()
    assert db_session.get(User, user.id).password_hash is None
    assert [db_session.get(SignInFailure, key) for key in mine] == [None, None]
    assert db_session.get(SignInFailure, someone_else) is not None


def test_the_old_token_stops_working(account_client, make_customer):
    _, headers = make_customer(email="asha@example.com")
    assert account_client.request(
        "DELETE", ME, headers=headers, json={"confirm": "DELETE"}
    ).status_code == 204
    assert account_client.get(ME, headers=headers).status_code == 401
    assert account_client.get("/api/v1/account/addresses", headers=headers).status_code == 401


def test_the_email_and_phone_are_free_again(account_client, make_customer):
    _, headers = make_customer(email="asha@example.com", phone_e164="+919876543210")
    account_client.request("DELETE", ME, headers=headers, json={"confirm": "DELETE"})
    # The unique columns no longer hold them, so the same person can come back.
    again, again_headers = make_customer(email="asha@example.com", phone_e164="+919876543210")
    assert account_client.get(ME, headers=again_headers).json()["missing"] == ["address"]


# ------------------------------------------------------------------ ordering


def test_an_order_needs_a_verified_mobile_first(make_customer, db_session):
    """The rule checkout will call: the checklist's own gaps, a proved mobile first."""
    import pytest
    from fastapi import HTTPException

    from app.services.accounts import profile

    user, _ = make_customer(email="asha@example.com", phone_e164="+919876543210", phone_verified_at=None)
    with pytest.raises(HTTPException) as refused:
        profile.ensure_can_order(db_session, user)
    assert refused.value.status_code == 409
    assert refused.value.detail["code"] == "phone_required"
    assert refused.value.detail["message"] == "Add and verify your mobile number to place an order."
    assert refused.value.detail["missing"] == profile.missing(db_session, user) == ["phone", "address"]

    # A proved mobile, but still no address: refused, by what the checklist still lists.
    user.phone_verified_at = _now()
    db_session.commit()
    with pytest.raises(HTTPException) as refused:
        profile.ensure_can_order(db_session, user)
    assert refused.value.status_code == 409
    assert refused.value.detail["code"] == "not_ready_to_order"
    assert refused.value.detail["missing"] == ["address"]

    db_session.add(Address(user_id=user.id, **{**ADDRESS, "recipient_phone": "+919876543210"}))
    db_session.commit()
    assert profile.missing(db_session, user) == []
    profile.ensure_can_order(db_session, user)


def test_a_customer_who_signed_up_by_email_is_asked_for_the_mobile(make_customer, db_session):
    import pytest
    from fastapi import HTTPException

    from app.services.accounts import profile

    user, _ = make_customer(email="asha@example.com")
    with pytest.raises(HTTPException) as refused:
        profile.ensure_can_order(db_session, user)
    assert refused.value.detail["code"] == "phone_required"
    # Even with everything else in place: a proved email does not stand in for the mobile.
    db_session.add(Address(user_id=user.id, **{**ADDRESS, "recipient_phone": "+919876543210"}))
    db_session.commit()
    with pytest.raises(HTTPException) as refused:
        profile.ensure_can_order(db_session, user)
    assert refused.value.status_code == 409
    assert refused.value.detail["code"] == "phone_required"
    assert refused.value.detail["missing"] == ["phone"]


def test_a_google_customer_is_asked_for_the_mobile(make_customer, db_session):
    """Google proves the email, never a mobile, so a Google sign-up still needs one."""
    import pytest
    from fastapi import HTTPException

    from app.services.accounts import profile

    user, _ = make_customer(email="asha@gmail.com", avatar_url="https://example.com/a.png")
    _add_identity(db_session, user)
    db_session.add(Address(user_id=user.id, **{**ADDRESS, "recipient_phone": "+919876543210"}))
    db_session.commit()
    with pytest.raises(HTTPException) as refused:
        profile.ensure_can_order(db_session, user)
    assert refused.value.status_code == 409
    assert refused.value.detail["code"] == "phone_required"
    assert refused.value.detail["message"] == "Add and verify your mobile number to place an order."
    assert refused.value.detail["missing"] == ["phone"]


def test_a_mobile_only_customer_can_order(make_customer, db_session):
    from app.services.accounts import profile

    user, _ = make_customer(phone_e164="+919876543210")
    db_session.add(Address(user_id=user.id, **{**ADDRESS, "recipient_phone": "+919876543210"}))
    db_session.commit()
    assert user.email is None
    assert profile.missing(db_session, user) == []
    profile.ensure_can_order(db_session, user)
