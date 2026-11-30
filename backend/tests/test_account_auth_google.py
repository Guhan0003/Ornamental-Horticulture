"""Continue with Google: the ID token is checked, then the account is found or made."""

import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm
from sqlalchemy import func, select

from app.core.config import settings
from app.models.customer import User, UserConsent, UserIdentity
from app.services.accounts import google

GOOGLE = "/api/v1/account/auth/google"
CLIENT_ID = "test-client.apps.googleusercontent.com"
KID = "test-key"


class LocalJWKClient(jwt.PyJWKClient):
    """A real PyJWKClient that is handed its key set instead of fetching Google's."""

    def __init__(self, jwks: dict):
        super().__init__("https://keys.invalid/certs")
        self._jwks = jwks

    def fetch_data(self):
        return self._jwks


@pytest.fixture(scope="module")
def key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture(autouse=True)
def google_keys(key, monkeypatch):
    jwk = RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
    jwk.update(kid=KID, alg="RS256", use="sig")
    monkeypatch.setattr(google, "_jwks_client", LocalJWKClient({"keys": [jwk]}))
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", CLIENT_ID)


def id_token(key, **overrides) -> str:
    now = int(time.time())
    claims = {
        "iss": "https://accounts.google.com",
        "aud": CLIENT_ID,
        "sub": "google-sub-1",
        "email": "Asha@Gmail.com",
        "email_verified": True,
        "name": "Asha Rao",
        "picture": "https://lh3.googleusercontent.com/asha",
        "iat": now,
        "exp": now + 3600,
    }
    claims.update(overrides)
    return jwt.encode(claims, key, algorithm="RS256", headers={"kid": KID})


def post(client, credential, accept_terms=True):
    return client.post(GOOGLE, json={"credential": credential, "accept_terms": accept_terms})


def count(db_session, model) -> int:
    return db_session.scalar(select(func.count()).select_from(model))


def test_a_new_customer_is_made_from_google(account_client, key, db_session):
    response = post(account_client, id_token(key))

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["user"]["is_new"] is True
    assert body["user"]["email"] == "asha@gmail.com"
    assert body["user"]["name"] == "Asha Rao"
    assert "sw_refresh" in response.cookies

    user = db_session.scalar(select(User))
    assert user.email_verified_at is not None
    assert user.avatar_url == "https://lh3.googleusercontent.com/asha"
    identity = db_session.scalar(select(UserIdentity))
    assert (identity.provider, identity.provider_subject) == ("google", "google-sub-1")
    assert count(db_session, UserConsent) == 2


def test_the_next_google_sign_in_finds_the_same_account(account_client, key, db_session):
    first = post(account_client, id_token(key)).json()
    # Google's id is what counts, even after the email at Google has changed.
    again = post(account_client, id_token(key, email="asha.rao@gmail.com"), accept_terms=False)

    assert again.status_code == 200, again.text
    assert again.json()["user"]["public_id"] == first["user"]["public_id"]
    assert again.json()["user"]["is_new"] is False
    assert count(db_session, User) == 1


def test_google_joins_an_account_that_already_has_the_email(
    account_client, key, make_customer, db_session
):
    user, _ = make_customer(email="asha@gmail.com", phone_e164="+919876543210")
    response = post(account_client, id_token(key), accept_terms=False)

    assert response.status_code == 200, response.text
    assert response.json()["user"]["public_id"] == user.public_id
    assert response.json()["user"]["is_new"] is False
    assert count(db_session, User) == 1
    assert db_session.scalar(select(UserIdentity)).user_id == user.id


def test_google_never_walks_into_an_unverified_email(
    account_client, key, make_customer, db_session
):
    make_customer(email="asha@gmail.com", email_verified_at=None)
    response = post(account_client, id_token(key))

    assert response.status_code == 409
    assert count(db_session, User) == 1
    assert count(db_session, UserIdentity) == 0


def test_a_new_google_account_needs_the_terms(account_client, key, db_session):
    response = post(account_client, id_token(key), accept_terms=False)

    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "terms_required"
    assert count(db_session, User) == 0


def test_a_blocked_account_cannot_sign_in_with_google(account_client, key, make_customer):
    make_customer(email="asha@gmail.com", status="blocked")
    response = post(account_client, id_token(key))
    assert response.status_code == 403
    assert response.json()["detail"] == "This account can't sign in"


@pytest.mark.parametrize(
    "claims",
    [
        {"aud": "someone-else.apps.googleusercontent.com"},
        {"iss": "https://evil.example.com"},
        {"exp": int(time.time()) - 3600, "iat": int(time.time()) - 7200},
    ],
    ids=["audience", "issuer", "expired"],
)
def test_a_token_that_does_not_check_out_is_refused(account_client, key, db_session, claims):
    response = post(account_client, id_token(key, **claims))
    assert response.status_code == 401
    assert count(db_session, User) == 0


def test_the_bare_issuer_google_also_uses_is_accepted(account_client, key):
    assert post(account_client, id_token(key, iss="accounts.google.com")).status_code == 200


def test_a_token_signed_by_another_key_is_refused(account_client, db_session):
    stranger = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    assert post(account_client, id_token(stranger)).status_code == 401
    assert count(db_session, User) == 0


def test_an_unverified_google_email_is_refused(account_client, key, db_session):
    response = post(account_client, id_token(key, email_verified=False))
    assert response.status_code == 400
    assert count(db_session, User) == 0


def test_rubbish_is_refused(account_client):
    assert post(account_client, "not-a-token").status_code == 401


def test_google_without_a_client_id_is_not_set_up(account_client, key, monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "")
    response = post(account_client, id_token(key))
    assert response.status_code == 503
    assert response.json()["detail"] == "Google sign-in isn't set up."


def test_without_a_client_id_google_is_never_asked_and_nobody_is_made(
    account_client, db_session, key, monkeypatch
):
    """GOOGLE_CLIENT_ID is optional, so a shop without it must answer cleanly."""

    class NeverAsked(LocalJWKClient):
        def fetch_data(self):
            raise AssertionError("Google's keys were fetched with no client ID set")

    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "")
    monkeypatch.setattr(google, "_jwks_client", NeverAsked({}))
    for credential in (id_token(key), "not-a-token"):
        response = post(account_client, credential, accept_terms=True)
        assert response.status_code == 503
        assert response.json()["detail"] == "Google sign-in isn't set up."
    assert count(db_session, User) == 0


def test_google_out_of_reach_is_a_503(account_client, key, monkeypatch):
    class Unreachable(LocalJWKClient):
        def fetch_data(self):
            raise jwt.PyJWKClientConnectionError("timed out")

    monkeypatch.setattr(google, "_jwks_client", Unreachable({}))
    assert post(account_client, id_token(key)).status_code == 503


def test_the_jwks_client_is_made_once(monkeypatch):
    monkeypatch.setattr(google, "_jwks_client", None)
    first = google.jwks_client()
    assert first is google.jwks_client()
    assert first.uri == google.GOOGLE_JWKS_URL


# ---------------------------------------------------------------- CORS


def preflight(client):
    return client.options(
        GOOGLE,
        headers={
            "Origin": "https://www.stomatalworld.app",
            "Access-Control-Request-Method": "POST",
        },
    )


def test_cors_allows_credentials(account_client):
    response = preflight(account_client)
    assert response.headers["access-control-allow-credentials"] == "true"
    assert response.headers["access-control-allow-origin"] == "https://www.stomatalworld.app"
