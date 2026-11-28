"""Devices / sessions / push health / sign-in alerts (batch E1)."""

import asyncio
from types import SimpleNamespace
from datetime import datetime, timedelta, timezone

from httpx import AsyncClient
from sqlalchemy import delete, select

from backend import auth, database, push
from backend.api import phone
from backend.auth import COOKIE_NAME, make_token
from backend.models import PushSubscription, User
from backend.models_sessions import PushHealth, UserSession, ua_summary

from .conftest import _client

CHROME_ANDROID = "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 Chrome/126.0 Mobile Safari/537.36"
FIREFOX_LINUX = "Mozilla/5.0 (X11; Linux x86_64; rv:127.0) Gecko/20100101 Firefox/127.0"


async def mk(make_user, name):
    """Create the user, then forget the session make_user's own client opened, so tests count only their devices."""
    await make_user(name)
    async with database.SessionLocal() as db:
        uid = select(User.id).where(User.username == name)
        await db.execute(delete(UserSession).where(UserSession.user_id.in_(uid)))
        await db.commit()
    auth._session_cache.clear()


async def login(app, username="alice", ua=CHROME_ANDROID) -> AsyncClient:
    c = await _client(app)
    c.headers["user-agent"] = ua
    r = await c.post("/api/auth/login", json={"username": username, "password": "second-pass-1"})
    assert r.status_code == 200, r.text
    return c


async def devices(c):
    r = await c.get("/api/devices")
    assert r.status_code == 200, r.text
    return r.json()


async def flush_tasks():
    for _ in range(5):
        await asyncio.sleep(0)


def test_ua_summary():
    assert ua_summary(CHROME_ANDROID) == "Chrome on Android"
    assert ua_summary(FIREFOX_LINUX) == "Firefox on Linux"
    assert ua_summary("") == "Browser"


async def test_list_rename_and_current(app, make_user):
    await mk(make_user, "alice")
    a = await login(app)
    b = await login(app, ua=FIREFOX_LINUX)
    d = await devices(a)
    assert len(d["devices"]) == 2
    assert d["devices"][0]["current"] and d["devices"][0]["id"] == d["current"]
    assert d["devices"][0]["name"] == "Chrome on Android"
    assert d["devices"][1]["summary"] == "Firefox on Linux"
    r = await a.patch(f"/api/devices/{d['current']}", json={"label": "Kitchen tablet"})
    assert r.status_code == 200
    assert (await devices(a))["devices"][0]["name"] == "Kitchen tablet"
    assert (await devices(b))["devices"][1]["current"] is False


async def test_revoke_one_device_only_it(app, make_user):
    await mk(make_user, "alice")
    a = await login(app)
    b = await login(app, ua=FIREFOX_LINUX)
    other = next(x for x in (await devices(a))["devices"] if not x["current"])
    # a device cannot be revoked through itself
    assert (await b.delete(f"/api/devices/{(await devices(b))['current']}")).status_code == 400
    assert (await a.delete(f"/api/devices/{other['id']}")).status_code == 200
    assert (await b.get("/api/auth/me")).status_code == 401
    assert (await a.get("/api/auth/me")).status_code == 200
    assert len((await devices(a))["devices"]) == 1
    assert (await a.delete(f"/api/devices/{other['id']}")).status_code == 404


async def test_revoke_also_unsubscribes_its_push(app, make_user):
    await mk(make_user, "alice")
    a = await login(app)
    b = await login(app, ua=FIREFOX_LINUX)
    await _subscribe(b, "https://push.example/bsub")
    dev_b = next(x for x in (await devices(a))["devices"] if not x["current"])
    assert dev_b["push"]["status"] == "ok"
    await a.delete(f"/api/devices/{dev_b['id']}")
    async with database.SessionLocal() as db:
        assert (await db.scalars(select(PushSubscription))).all() == []


async def test_ownership_is_404(app, make_user):
    await mk(make_user, "alice")
    await mk(make_user, "bob")
    a = await login(app)
    b = await login(app, "bob")
    bob_sid = (await devices(b))["current"]
    assert (await a.delete(f"/api/devices/{bob_sid}")).status_code == 404
    assert (await a.patch(f"/api/devices/{bob_sid}", json={"label": "x"})).status_code == 404
    assert (await a.post(f"/api/devices/{bob_sid}/test")).status_code == 404
    assert (await b.get("/api/auth/me")).status_code == 200


async def test_ws_rejects_revoked_session(app, make_user):
    await mk(make_user, "alice")
    a = await login(app)
    b = await login(app, ua=FIREFOX_LINUX)
    other = next(x for x in (await devices(a))["devices"] if not x["current"])

    class FakeWS:
        def __init__(self, token):
            self.headers, self.cookies, self.closed = {}, {COOKIE_NAME: token}, None

        async def close(self, code=1000):
            self.closed = code

    token = b.cookies.get(COOKIE_NAME)
    await a.delete(f"/api/devices/{other['id']}")
    ws = FakeWS(token)
    await phone.ws_sip(ws)
    assert ws.closed == 4401
    ok = FakeWS(a.cookies.get(COOKIE_NAME))

    async def no_asterisk(*a, **k):
        raise OSError("down")

    orig = phone.connect
    phone.connect = no_asterisk
    try:
        await phone.ws_sip(ok)
    finally:
        phone.connect = orig
    assert ok.closed == 1013  # got past the session check


async def test_legacy_token_without_sid_still_works(app, make_user):
    await mk(make_user, "alice")
    async with database.SessionLocal() as db:
        u = await db.scalar(select(User).where(User.username == "alice"))
    c = await _client(app)
    c.cookies.set(COOKIE_NAME, make_token(u.id, u.token_version))
    assert (await c.get("/api/auth/me")).status_code == 200
    d = await devices(c)
    assert d["current"] is None and d["devices"] == []


async def test_forged_or_unknown_sid_is_rejected(app, make_user):
    await mk(make_user, "alice")
    async with database.SessionLocal() as db:
        u = await db.scalar(select(User).where(User.username == "alice"))
    c = await _client(app)
    c.cookies.set(COOKIE_NAME, make_token(u.id, u.token_version, sid="00000000-0000-0000-0000-000000000000"))
    assert (await c.get("/api/auth/me")).status_code == 401


async def test_last_seen_is_throttled(app, make_user):
    await mk(make_user, "alice")
    a = await login(app)
    sid = (await devices(a))["current"]

    async def seen():
        async with database.SessionLocal() as db:
            return (await db.get(UserSession, sid)).last_seen_at

    first = await seen()
    for _ in range(5):
        auth._session_cache.clear()  # even with a cache miss, 5 minutes must pass before the next write
        await a.get("/api/auth/me")
    assert await seen() == first
    async with database.SessionLocal() as db:
        row = await db.get(UserSession, sid)
        row.last_seen_at = datetime.now(timezone.utc) - timedelta(minutes=10)
        await db.commit()
    auth._session_cache.clear()
    await a.get("/api/devices")
    assert (datetime.now(timezone.utc) - (await seen()).replace(tzinfo=timezone.utc)).total_seconds() < 60


async def test_session_check_is_cached(app, make_user, monkeypatch):
    await mk(make_user, "alice")
    a = await login(app)
    await a.get("/api/auth/me")
    calls = []
    orig = database.SessionLocal

    def counting():
        calls.append(1)
        return orig()

    monkeypatch.setattr(auth, "database", SimpleNamespace(SessionLocal=counting))
    for _ in range(4):
        await a.get("/api/auth/me")
    assert calls == []  # served from the 30 s cache


async def test_logout_revokes_session_and_logout_others(app, make_user):
    await mk(make_user, "alice")
    a = await login(app)
    b = await login(app, ua=FIREFOX_LINUX)
    c = await login(app)
    old_token = c.cookies.get(COOKIE_NAME)
    assert (await c.post("/api/auth/logout")).status_code == 200
    d = await _client(app)
    d.cookies.set(COOKIE_NAME, old_token)  # a copied cookie is dead after logout
    assert (await d.get("/api/auth/me")).status_code == 401
    assert (await a.post("/api/auth/logout-others")).status_code == 200
    assert (await b.get("/api/auth/me")).status_code == 401
    assert (await a.get("/api/auth/me")).status_code == 200
    assert [x["current"] for x in (await devices(a))["devices"]] == [True]


async def test_password_change_keeps_this_session_only(app, make_user):
    await mk(make_user, "alice")
    a = await login(app)
    b = await login(app, ua=FIREFOX_LINUX)
    r = await a.post(
        "/api/auth/change-password", json={"current_password": "second-pass-1", "new_password": "third-pass-1"}
    )
    assert r.status_code == 200
    assert (await b.get("/api/auth/me")).status_code == 401
    assert (await a.get("/api/auth/me")).status_code == 200
    assert len((await devices(a))["devices"]) == 1


# ---- push health ----------------------------------------------------------------------------------


def _const(box):
    async def post(sub, body, ttl):
        return box["v"]

    return post


async def _subscribe(c, endpoint):
    key = push.b64u(push._raw_public(push.vapid_key()))
    sub = {"endpoint": endpoint, "keys": {"p256dh": key, "auth": push.b64u(b"0123456789abcdef")}}
    assert (await c.post("/api/push/subscribe", json=sub)).status_code == 200


async def test_push_health_recording(app, make_user, monkeypatch):
    await mk(make_user, "alice")
    a = await login(app)
    await _subscribe(a, "https://push.example/a")
    sid = (await devices(a))["current"]
    status = {"v": 201}
    monkeypatch.setattr(push, "_post", _const(status))
    r = await a.post(f"/api/devices/{sid}/test")
    assert r.json() == {"delivered": True, "status": 201}
    p = (await devices(a))["devices"][0]["push"]
    assert p["status"] == "ok" and p["last_ok_at"]

    status["v"] = 500
    await a.post(f"/api/devices/{sid}/test")
    assert (await devices(a))["devices"][0]["push"]["status"] == "ok"  # one failure is not yet a warning
    r = await a.post(f"/api/devices/{sid}/test")
    assert r.json() == {"delivered": False, "status": 500}
    p = (await devices(a))["devices"][0]["push"]
    assert p["status"] == "failing" and p["fail_count"] == 2 and p["last_error"] == "HTTP 500" and p["failing_since"]

    status["v"] = 201  # recovers
    await a.post(f"/api/devices/{sid}/test")
    p = (await devices(a))["devices"][0]["push"]
    assert p["status"] == "ok" and p["fail_count"] == 0 and p["failing_since"] is None

    async def boom(sub, body, ttl):
        raise OSError("unreachable")

    monkeypatch.setattr(push, "_post", boom)
    await a.post(f"/api/devices/{sid}/test")
    async with database.SessionLocal() as db:
        h = (await db.scalars(select(PushHealth))).one()
        assert h.fail_count == 1 and h.last_error == "OSError" and h.last_status is None


async def test_push_gone_deletes_subscription_and_flags_device(app, make_user, monkeypatch):
    await mk(make_user, "alice")
    a = await login(app)
    await _subscribe(a, "https://push.example/a")
    sid = (await devices(a))["current"]
    monkeypatch.setattr(push, "_post", _const({"v": 410}))
    r = await a.post(f"/api/devices/{sid}/test")
    assert r.json()["delivered"] is False
    assert (await devices(a))["devices"][0]["push"]["status"] == "expired"
    async with database.SessionLocal() as db:
        assert (await db.scalars(select(PushSubscription))).all() == []
    assert (await a.post(f"/api/devices/{sid}/test")).status_code == 404  # nothing left to test
    await _subscribe(a, "https://push.example/a2")  # re-enabling clears the warning
    assert (await devices(a))["devices"][0]["push"]["status"] == "ok"


# ---- sign-in alerts -----------------------------------------------------------------------------


async def test_signin_banner_and_push_alert(app, make_user, monkeypatch):
    await mk(make_user, "alice")
    sent = []

    async def fake_post(sub, body, ttl):
        sent.append((sub.endpoint, body))
        return 201

    monkeypatch.setattr(push, "_post", fake_post)
    a = await login(app)
    await _subscribe(a, "https://push.example/a")
    await flush_tasks()
    assert (await a.get("/api/devices/alerts/new")).json() == {"new": []}
    sent.clear()

    b = await login(app, ua=FIREFOX_LINUX)
    await asyncio.sleep(0.3)
    assert len(sent) == 1 and sent[0][0] == "https://push.example/a"
    body = sent[0][1].decode()
    assert "Firefox on Linux" in body and '"signin"' in body and "127.0.0.1" not in body
    new = (await a.get("/api/devices/alerts/new")).json()["new"]
    assert [n["name"] for n in new] == ["Firefox on Linux"]
    assert (await b.get("/api/devices/alerts/new")).json() == {"new": []}  # the new device itself is not alerted
    await a.post("/api/devices/alerts/ack")
    assert (await a.get("/api/devices/alerts/new")).json() == {"new": []}
