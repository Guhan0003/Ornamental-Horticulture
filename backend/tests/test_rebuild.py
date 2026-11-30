"""
Asking the shop to rebuild after a save.

The shop bakes its plants in at build time rather than fetching them, which is
what stops a customer being shown a price that was changed an hour ago. The
promise that makes that safe is this one: every save asks for a rebuild. If it
ever stops, the shop quietly freezes at whatever the last build baked, and
nothing would say so — which is worse than the problem it replaced.
"""

import httpx
import pytest

from app.core.config import settings
from app.services import rebuild
from tests.test_plants import plant_data

HOOK = "https://api.vercel.com/v1/integrations/deploy/prj_test/hook"


class Hook:
    """Stands in for the deploy hook, and remembers being called."""

    def __init__(self, status=201):
        self.status = status
        self.calls = []

    def __call__(self, url, timeout=None):
        self.calls.append(url)
        return httpx.Response(self.status)


@pytest.fixture
def hook(monkeypatch):
    monkeypatch.setattr(settings, "REBUILD_HOOK_URL", "")
    monkeypatch.setattr(settings, "VERCEL_DEPLOY_HOOK_URL", HOOK)
    recorder = Hook()
    monkeypatch.setattr(httpx, "post", recorder)
    return recorder


# ------------------------------------------------------------------ the service


def test_nothing_is_asked_when_no_hook_is_set(monkeypatch):
    """Local development and the tests have no shop to rebuild."""
    monkeypatch.setattr(settings, "REBUILD_HOOK_URL", "")
    monkeypatch.setattr(settings, "VERCEL_DEPLOY_HOOK_URL", "")

    def fail(*args, **kwargs):
        raise AssertionError("should not have reached the network")

    monkeypatch.setattr(httpx, "post", fail)

    assert rebuild.is_configured() is False
    assert rebuild.request_rebuild("a save") is False


def test_the_hook_is_asked_once(hook):
    assert rebuild.request_rebuild("editing peace-lily") is True
    assert hook.calls == [HOOK]


def test_the_amplify_hook_wins_when_both_are_set(monkeypatch):
    amplify = "https://webhooks.amplify.aws.amazon.com/prod/webhooks?id=test"
    monkeypatch.setattr(settings, "REBUILD_HOOK_URL", amplify)
    monkeypatch.setattr(settings, "VERCEL_DEPLOY_HOOK_URL", HOOK)
    recorder = Hook()
    monkeypatch.setattr(httpx, "post", recorder)

    assert rebuild.request_rebuild("editing peace-lily") is True
    assert recorder.calls == [amplify]


def test_a_hook_that_cannot_be_reached_is_not_an_error(monkeypatch):
    """
    The row is already saved by the time this runs. A rebuild that did not happen
    must not look to the owner like a save that did not happen.
    """
    monkeypatch.setattr(settings, "VERCEL_DEPLOY_HOOK_URL", HOOK)

    def unreachable(*args, **kwargs):
        raise httpx.ConnectError("no route to vercel")

    monkeypatch.setattr(httpx, "post", unreachable)

    assert rebuild.request_rebuild("a save") is False


def test_a_hook_that_refuses_is_not_an_error(monkeypatch):
    monkeypatch.setattr(settings, "VERCEL_DEPLOY_HOOK_URL", HOOK)
    monkeypatch.setattr(httpx, "post", Hook(status=403))

    assert rebuild.request_rebuild("a save") is False


# ------------------------------------------------------- every write asks for one


def test_adding_a_plant_asks_for_a_rebuild(client, admin_headers, hook):
    response = client.post("/api/v1/plants", headers=admin_headers, json=plant_data())
    assert response.status_code == 201, response.text

    assert hook.calls == [HOOK]


def test_editing_a_plant_asks_for_a_rebuild(client, admin_headers, hook):
    client.post("/api/v1/plants", headers=admin_headers, json=plant_data())
    hook.calls.clear()

    response = client.patch(
        "/api/v1/plants/peace-lily", headers=admin_headers, json={"price_minor": 49900}
    )
    assert response.status_code == 200, response.text

    assert hook.calls == [HOOK]


def test_deleting_a_plant_asks_for_a_rebuild(client, admin_headers, hook):
    client.post("/api/v1/plants", headers=admin_headers, json=plant_data())
    hook.calls.clear()

    assert client.delete("/api/v1/plants/peace-lily", headers=admin_headers).status_code == 204

    assert hook.calls == [HOOK]


def test_saving_the_contact_details_asks_for_a_rebuild(client, admin_headers, hook):
    """They are baked in with the plants, so a new number needs a build too."""
    response = client.put(
        "/api/v1/settings",
        headers=admin_headers,
        json={
            "phone": "+91 86087 05789",
            "whatsapp": "+91 86087 05789",
            "email": "hello@stomatalworld.app",
            "instagram": "stomatalworld",
            "whatsapp_message": "Hi!",
        },
    )
    assert response.status_code == 200, response.text

    assert hook.calls == [HOOK]


def test_a_failed_write_asks_for_nothing(client, admin_headers, hook):
    """Nothing changed, so there is nothing to rebuild for."""
    client.post("/api/v1/plants", headers=admin_headers, json=plant_data())
    hook.calls.clear()

    # The same address twice.
    assert client.post(
        "/api/v1/plants", headers=admin_headers, json=plant_data()
    ).status_code == 409
    # A price that makes no sense.
    assert client.patch(
        "/api/v1/plants/peace-lily",
        headers=admin_headers,
        json={"price_minor": 50000, "original_price_minor": 10000},
    ).status_code == 422
    # A plant that is not there.
    assert client.delete("/api/v1/plants/no-such-plant", headers=admin_headers).status_code == 404

    assert hook.calls == []


def test_reading_asks_for_nothing(client, admin_headers, hook):
    """Only a change needs a build. A visitor must never start one."""
    client.post("/api/v1/plants", headers=admin_headers, json=plant_data())
    hook.calls.clear()

    client.get("/api/v1/plants")
    client.get("/api/v1/plants/peace-lily")
    client.get("/api/v1/settings")
    client.post("/api/v1/plants/peace-lily/view", headers={"User-Agent": "Mozilla/5.0 (iPhone)"})
    client.post("/api/v1/plants/peace-lily/tap", headers={"User-Agent": "Mozilla/5.0 (iPhone)"})

    assert hook.calls == []


def test_a_visitor_cannot_start_a_rebuild(client, admin_headers, hook):
    """
    A build costs money and time, so the hook must sit behind the login like
    every other write.
    """
    client.post("/api/v1/plants", headers=admin_headers, json=plant_data())
    hook.calls.clear()

    assert client.post("/api/v1/plants", json=plant_data(slug="sneaky")).status_code == 401
    assert client.patch("/api/v1/plants/peace-lily", json={"price_minor": 1}).status_code == 401
    assert client.delete("/api/v1/plants/peace-lily").status_code == 401
    assert client.put("/api/v1/settings", json={}).status_code == 401

    assert hook.calls == []
