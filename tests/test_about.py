"""About / Help backend (batch S1): build info, support contact, admin-only server panel, component list."""

import json

import pytest

from backend import config, support
from backend.api import about


@pytest.fixture(autouse=True)
def mounted(app):
    """The integrator includes the router in main.py; until then the tests mount it themselves."""
    if not any(getattr(r, "path", "").startswith("/api/about") for r in app.routes):
        app.include_router(about.router)


async def test_build_info_for_any_user(make_user):
    c = await make_user("ann")
    r = await c.get("/api/about/build")
    assert r.status_code == 200
    assert r.json()["version"] == config.VERSION


async def test_unauthenticated_is_refused(app):
    from httpx import ASGITransport, AsyncClient

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        assert (await c.get("/api/about/build")).status_code == 401
        assert (await c.get("/api/about/server")).status_code == 401


async def test_server_panel_is_admin_only(admin, make_user):
    c = await make_user("bob")
    assert (await c.get("/api/about/server")).status_code == 403
    r = await admin.get("/api/about/server")
    assert r.status_code == 200
    body = r.json()
    assert body["uptime_seconds"] >= 0
    assert body["migrations"]["applied"] == body["migrations"]["latest"] > 0


async def test_support_contact_defaults_empty_and_follows_settings(make_user, monkeypatch):
    c = await make_user("cat")
    assert (await c.get("/api/about/support")).json() == {"contact": "", "extension": None}
    monkeypatch.setenv("SUPPORT_CONTACT", "IT desk")
    monkeypatch.setenv("SUPPORT_EXTENSION", "2000")
    assert (await c.get("/api/about/support")).json() == {"contact": "IT desk", "extension": "2000"}


def test_support_validation():
    spec = support.SETTINGS["SUPPORT_EXTENSION"]
    assert spec.validate(" *97 ") == "*97"
    assert spec.validate("") == ""
    for bad in ("12 34", "abc", "1;2", "1" * 33):
        with pytest.raises(ValueError):
            spec.validate(bad)
    with pytest.raises(ValueError):
        support.SETTINGS["SUPPORT_CONTACT"].validate("a\nb")
    with pytest.raises(ValueError):
        support.SETTINGS["SUPPORT_CONTACT"].validate("x" * 201)


async def test_components_404_until_generated_then_served(make_user, tmp_path, monkeypatch):
    c = await make_user("dan")
    monkeypatch.setattr(about, "components_file", lambda: tmp_path / "licenses.json")
    assert (await c.get("/api/about/components")).status_code == 404
    (tmp_path / "licenses.json").write_text(json.dumps({"components": []}))
    r = await c.get("/api/about/components")
    assert r.status_code == 200 and r.json() == {"components": []}
