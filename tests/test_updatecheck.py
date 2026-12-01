"""Optional update check (#67): off by default, no outbound request unless an admin enables it, 24 h cache, admin only."""

import json
import time

import pytest

from backend import netguard, updatecheck
from backend.api import about
from backend.netguard import NetguardError, Response


@pytest.fixture(autouse=True)
def setup(app, monkeypatch):
    if not any(getattr(r, "path", "").startswith("/api/about") for r in app.routes):
        app.include_router(about.router)
    from backend import settings

    if "UPDATE_CHECK" not in settings.SPECS:
        settings.register(updatecheck.GROUP, updatecheck.SETTINGS)
    updatecheck.reset()
    monkeypatch.setattr(updatecheck.config, "VERSION", "1.1.0")
    yield
    updatecheck.reset()


@pytest.fixture
def gh(monkeypatch):
    calls = []
    body = {"tag_name": "v1.2.0", "html_url": "https://github.com/mzac/dialdeck/releases/tag/v1.2.0"}

    async def fake(url, **kw):
        calls.append((url, kw))
        return Response(200, {}, json.dumps(body).encode(), url)

    monkeypatch.setattr(netguard, "fetch", fake)
    return calls, body


async def test_off_by_default_makes_no_request(admin, gh):
    calls, _ = gh
    r = await admin.get("/api/about/update")
    assert r.status_code == 200
    assert r.json() == {
        "enabled": False, "current": "1.1.0", "latest": None, "url": None, "checked_at": None, "available": False,
    }  # fmt: skip
    await admin.get("/api/about/update")
    assert calls == []


async def test_admin_only(admin, make_user):
    assert (await (await make_user("bob")).get("/api/about/update")).status_code == 403


async def test_enabled_checks_once_per_day_and_reports(admin, gh):
    calls, _ = gh
    assert (await admin.put("/api/admin/settings", json={"values": {"UPDATE_CHECK": True}})).status_code == 200
    r = (await admin.get("/api/about/update")).json()
    assert r["enabled"] and r["latest"] == "1.2.0" and r["available"] is True
    assert r["url"] == "https://github.com/mzac/dialdeck/releases/tag/v1.2.0" and r["checked_at"] > 0
    await admin.get("/api/about/update")
    assert len(calls) == 1  # cached
    # no identifying data: no cookies, no body, only the Accept header; fixed allowlist of exactly api.github.com
    url, kw = calls[0]
    assert url == "https://api.github.com/repos/mzac/dialdeck/releases/latest"
    assert kw["allowed"] == "api.github.com" and kw["allow_private"] is False and kw["follow_redirects"] is False
    assert set(kw["headers"]) == {"Accept"} and kw.get("body") is None and kw.get("method", "GET") == "GET"
    updatecheck._attempted = time.time() - updatecheck.INTERVAL - 1
    await admin.get("/api/about/update")
    assert len(calls) == 2  # a day later
    # turning it off again hides the cached answer and sends nothing
    await admin.put("/api/admin/settings", json={"values": {"UPDATE_CHECK": False}})
    updatecheck._attempted = 0
    r = (await admin.get("/api/about/update")).json()
    assert r["enabled"] is False and r["latest"] is None and len(calls) == 2


async def test_failure_is_quiet_and_not_retried_within_a_day(admin, monkeypatch):
    n = []

    async def boom(url, **kw):
        n.append(1)
        raise NetguardError("could not resolve")

    monkeypatch.setattr(netguard, "fetch", boom)
    await admin.put("/api/admin/settings", json={"values": {"UPDATE_CHECK": True}})
    for _ in range(2):
        r = await admin.get("/api/about/update")
        assert r.status_code == 200 and r.json()["latest"] is None and r.json()["available"] is False
    assert len(n) == 1


async def test_junk_answers_are_ignored(admin, monkeypatch):
    async def junk(url, **kw):
        return Response(200, {}, b'{"tag_name": "<script>", "html_url": "https://evil.example/"}', url)

    monkeypatch.setattr(netguard, "fetch", junk)
    await admin.put("/api/admin/settings", json={"values": {"UPDATE_CHECK": True}})
    assert (await admin.get("/api/about/update")).json()["latest"] is None


async def test_foreign_release_url_is_replaced(admin, monkeypatch):
    async def odd(url, **kw):
        return Response(200, {}, b'{"tag_name": "v9.0.0", "html_url": "https://evil.example/x"}', url)

    monkeypatch.setattr(netguard, "fetch", odd)
    await admin.put("/api/admin/settings", json={"values": {"UPDATE_CHECK": True}})
    assert (await admin.get("/api/about/update")).json()[
        "url"
    ] == "https://github.com/mzac/dialdeck/releases/tag/v9.0.0"


def test_version_compare():
    assert updatecheck.is_newer("1.2.0", "1.1.0") and updatecheck.is_newer("v1.10.0", "1.9.9")
    assert not updatecheck.is_newer("1.1.0", "1.1.0") and not updatecheck.is_newer("1.0.9", "1.1.0")
    assert not updatecheck.is_newer("1.2.0", "dev")  # unknown current version: never claims an update


async def test_netguard_allows_only_github_for_this_call(monkeypatch):
    monkeypatch.setattr(netguard, "_cfg", lambda k: "" if k == "OUTBOUND_ALLOWED_HOSTS" else False)
    monkeypatch.setattr(netguard, "resolver", lambda h, p: ["140.82.112.5"])
    assert await netguard.check_host("api.github.com", 443, "t", allowed=updatecheck.HOST, allow_private=False)
    with pytest.raises(NetguardError):
        await netguard.check_host("evil.example", 443, "t", allowed=updatecheck.HOST, allow_private=False)
