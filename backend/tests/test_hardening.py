"""
What the API gives away, and what it cleans up after itself.
"""

from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import SECURITY_HEADERS, create_app


def test_security_headers_are_on_every_response(client):
    response = client.get("/health")
    for header, value in SECURITY_HEADERS.items():
        assert response.headers[header] == value


def test_the_docs_are_open_in_development():
    """They're how you work on the API locally."""
    assert create_app().docs_url == "/docs"


def test_production_hides_the_docs(monkeypatch):
    """The schema is a map of the admin API; a visitor has no use for it."""
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    app = create_app()

    assert app.docs_url is None
    assert app.redoc_url is None
    assert app.openapi_url is None

    with TestClient(app) as production_client:
        assert production_client.get("/docs").status_code == 404
        assert production_client.get("/openapi.json").status_code == 404


def test_a_vercel_address_is_no_longer_allowed_to_call_the_api(client):
    """
    The shop ran on Vercel once, and the API allowed both its two project
    addresses and a pattern for preview deployments. It runs on Amplify now, and
    those projects answer 404 — which means nobody holds the names any more and
    anyone may register them.

    That matters more than it looks, because the API tells an allowed origin it
    may send credentials (main.py sets allow_credentials). Leaving dead names on
    the list would hand whoever claimed one a credentialed foothold. So they are
    gone, pattern included, and this test is here to stop them creeping back.
    """
    for origin in (
        "https://stomatalworld.vercel.app",
        "https://ornamental-horticulture.vercel.app",
        "https://ornamental-git-feature-stomatalworld.vercel.app",
    ):
        response = client.get("/api/v1/plants", headers={"Origin": origin})
        assert "access-control-allow-origin" not in response.headers, origin


def test_the_shops_own_domain_is_still_allowed(client):
    """The flip side: removing the dead names must not lock out the live shop."""
    for origin in ("https://www.stomatalworld.app", "https://stomatalworld.app"):
        response = client.get("/api/v1/plants", headers={"Origin": origin})
        assert response.headers["access-control-allow-origin"] == origin


def test_an_unrelated_site_is_not_allowed_to_call_the_api(client):
    response = client.get("/api/v1/plants", headers={"Origin": "https://not-ours.example"})
    assert "access-control-allow-origin" not in response.headers
