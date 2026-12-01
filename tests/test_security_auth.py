"""Authentication, session and WebSocket-proxy hardening (security review round)."""

import asyncio

import pytest
from starlette.datastructures import Headers

from backend import config
from backend.api import phone
from backend.auth import COOKIE_NAME
from tests.conftest import PROFILE, _client


def cookie_of(c) -> str:
    return next(ck.value for ck in c.cookies.jar if ck.name == COOKIE_NAME)


# ---- C1: browser-leg credentials ---------------------------------------------------------------------------------


async def _webrtc(c, pid: int) -> str:
    r = await c.get(f"/api/profiles/{pid}/webrtc")
    assert r.status_code == 200, r.text
    return r.json()["password"]


async def test_web_password_rotates_on_save_and_not_reused_after_delete(make_user):
    c = await make_user("alice")
    pid = (await c.post("/api/profiles", json=PROFILE)).json()["id"]
    first = await _webrtc(c, pid)
    assert await _webrtc(c, pid) == first  # stable between saves
    assert (await c.put(f"/api/profiles/{pid}", json=PROFILE)).status_code == 200
    second = await _webrtc(c, pid)
    assert second != first
    assert (await c.delete(f"/api/profiles/{pid}")).status_code == 204
    new_id = (await c.post("/api/profiles", json=PROFILE)).json()["id"]
    assert new_id == pid  # SQLite reuses the id: the credential must not come with it
    third = await _webrtc(c, new_id)
    assert third not in (first, second)


async def test_web_password_rotates_when_credentials_change(make_user):
    c = await make_user("hank")
    pid = (await c.post("/api/profiles", json=PROFILE)).json()["id"]
    seen = [await _webrtc(c, pid)]
    await c.post("/api/auth/logout-others")
    seen.append(await _webrtc(c, pid))
    pw = {"current_password": "second-pass-1", "new_password": "third-pass-1"}
    await c.post("/api/auth/change-password", json=pw)
    seen.append(await _webrtc(c, pid))
    assert len(set(seen)) == 3


async def test_web_password_bound_to_owner_and_creation(app, make_user):
    from backend import database
    from backend.models import SipProfile
    from backend.profiles import web_password

    c = await make_user("alice")
    pid = (await c.post("/api/profiles", json=PROFILE)).json()["id"]
    pw = await _webrtc(c, pid)
    async with database.SessionLocal() as db:
        p = await db.get(SipProfile, pid)
        assert web_password(p) == pw
        p.owner_id += 100  # same id, different owner (the row was recreated): a new credential
        assert web_password(p) != pw


# ---- C1: the socket is bound to its user ------------------------------------------------------------------------


def test_foreign_endpoint_detection():
    f = phone.foreign_endpoints
    assert f("REGISTER sip:x SIP/2.0\r\nFrom: <sip:p3-web@d>", {3}) == set()
    assert f("REGISTER sip:x SIP/2.0\r\nFrom: <sip:p4-web@d>", {3}) == {4}
    assert f('Authorization: Digest username="P4-WEB", realm="asterisk"', {3}) == {4}
    assert f("To: <sip:p%34-web@d>", {3}) == {4}  # percent-encoded
    assert f("Contact: <sip:p12-web@1.2.3.4;transport=ws>", {1, 2}) == {12}
    assert f("INVITE sip:1001@d SIP/2.0", set()) == set()  # ordinary numbers are fine
    assert f("From: <sip:xp4-web@d>", set()) == set()  # not an endpoint name


def test_foreign_endpoint_scan_ignores_the_body():
    f = phone.foreign_endpoints
    msg = (
        "INVITE sip:1001@d SIP/2.0\r\nFrom: <sip:p3-web@d>\r\nContent-Type: application/sdp\r\n\r\nv=0\r\ns=p4-web\r\n"
    )
    assert f(msg, {3}) == set()  # "p4-web" in the SDP is data, not an endpoint
    assert f("INVITE sip:1001@d SIP/2.0\r\nFrom: <sip:p4-web@d>\r\n\r\nv=0\r\n", {3}) == {4}


class FakeWS:
    """Just enough of starlette's WebSocket for ws_sip, driven from the test."""

    def __init__(self, cookie: str):
        self.headers = Headers({"cookie": f"{COOKIE_NAME}={cookie}", "host": "test"})
        self.cookies = {COOKIE_NAME: cookie}
        self.scope = {"type": "websocket", "client": ("127.0.0.1", 1), "headers": []}
        self.inbox: asyncio.Queue = asyncio.Queue()
        self.sent: list[str] = []
        self.closed: int | None = None
        self.accepted = False

    async def accept(self, subprotocol=None):
        self.accepted = True

    async def receive(self):
        return await self.inbox.get()

    async def send_text(self, t):
        self.sent.append(t)

    async def send_bytes(self, b):
        self.sent.append(b.decode())

    async def close(self, code=1000):
        if self.closed is None:
            self.closed = code
        await self.inbox.put({"type": "websocket.disconnect"})

    def push(self, text: str):
        self.inbox.put_nowait({"type": "websocket.receive", "text": text})


def register(user: str, cid: str = "c1") -> str:
    return (
        f"REGISTER sip:test SIP/2.0\r\nVia: SIP/2.0/WSS x.invalid;branch=z9hG4bK1\r\nFrom: <sip:{user}@test>;tag=a\r\n"
        f"To: <sip:{user}@test>\r\nCall-ID: {cid}\r\nCSeq: 1 REGISTER\r\nContact: <sip:{user}@x.invalid;transport=ws>\r\n"
        "Content-Length: 0\r\n\r\n"
    )


@pytest.fixture
async def fake_asterisk(monkeypatch):
    import websockets

    received: list[str] = []

    async def handler(sock):
        async for m in sock:
            received.append(m if isinstance(m, str) else m.decode())

    server = await websockets.serve(handler, "127.0.0.1", 0, subprotocols=["sip"])
    monkeypatch.setattr(config, "ASTERISK_HTTP_PORT", server.sockets[0].getsockname()[1])
    yield received
    server.close()
    await server.wait_closed()


async def _run(ws: FakeWS):
    return asyncio.create_task(phone.ws_sip(ws))


async def test_socket_cannot_register_as_another_users_line(app, make_user, fake_asterisk):
    a, b = await make_user("alice"), await make_user("bob")
    pa = (await a.post("/api/profiles", json=PROFILE)).json()["id"]
    pb = (await b.post("/api/profiles", json=PROFILE)).json()["id"]
    ws = FakeWS(cookie_of(a))
    task = await _run(ws)
    await asyncio.sleep(0.2)
    ws.push(register(f"p{pb}-web", "evil"))  # bob's line
    ws.push(register(f"p{pa}-web", "mine"))
    await asyncio.sleep(0.3)
    assert any("403" in m and "evil" in m for m in ws.sent)
    assert any("mine" in m for m in fake_asterisk) and not any("evil" in m for m in fake_asterisk)
    await ws.close()
    await task


# ---- I4: sockets end with the session ---------------------------------------------------------------------------


async def test_socket_closed_at_once_when_other_sessions_are_revoked(app, make_user, fake_asterisk):
    c = await make_user("alice")
    other = await _client(app)
    assert (
        await other.post("/api/auth/login", json={"username": "alice", "password": "second-pass-1"})
    ).status_code == 200
    ws = FakeWS(cookie_of(other))
    task = await _run(ws)
    await asyncio.sleep(0.2)
    assert ws.accepted and ws.closed is None
    assert (await c.post("/api/auth/logout-others")).status_code == 200
    await asyncio.wait_for(task, 3)
    assert ws.closed == 4401


async def test_socket_revalidates_session_periodically(app, make_user, fake_asterisk, monkeypatch):
    monkeypatch.setattr(phone, "RECHECK_SECONDS", 0.2)
    c = await make_user("alice")
    ws = FakeWS(cookie_of(c))
    task = await _run(ws)
    await asyncio.sleep(0.1)
    assert ws.closed is None
    # change the user's token_version behind the registry's back (e.g. another worker or an admin action)
    from backend import database
    from backend.models import User
    from sqlalchemy import select

    async with database.SessionLocal() as db:
        u = await db.scalar(select(User).where(User.username == "alice"))
        u.token_version += 1
        await db.commit()
    await asyncio.wait_for(task, 3)
    assert ws.closed == 4401


async def test_live_socket_survives_the_cookie_expiry_but_not_revocation(app, make_user, fake_asterisk, monkeypatch):
    """A call in progress is not cut at the session's absolute expiry; the socket still ends when the session is revoked."""
    from datetime import datetime, timedelta, timezone

    import jwt as pyjwt

    from backend.crypto import derive

    monkeypatch.setattr(phone, "RECHECK_SECONDS", 0.2)
    c = await make_user("alice")
    claims = pyjwt.decode(cookie_of(c), derive("jwt"), algorithms=["HS256"])
    claims["exp"] = datetime.now(timezone.utc) + timedelta(seconds=1.5)
    short = pyjwt.encode(claims, derive("jwt"), algorithm="HS256")
    ws = FakeWS(short)
    task = await _run(ws)
    await asyncio.sleep(0.1)
    assert ws.accepted and ws.closed is None
    await asyncio.sleep(2.2)  # past exp, several rechecks
    assert ws.closed is None and not task.done()
    assert (await c.post("/api/auth/logout")).status_code in (200, 204)
    await asyncio.wait_for(task, 3)
    assert ws.closed == 4401
    # an expired cookie still cannot open a new socket
    ws2 = FakeWS(short)
    await _run(ws2)
    await asyncio.sleep(0.1)
    assert ws2.closed == 4401


async def test_socket_closed_on_logout(app, make_user, fake_asterisk):
    c = await make_user("alice")
    ws = FakeWS(cookie_of(c))
    task = await _run(ws)
    await asyncio.sleep(0.2)
    await c.post("/api/auth/logout")
    await asyncio.wait_for(task, 3)
    assert ws.closed == 4401


# ---- I1: admin re-authentication ---------------------------------------------------------------------------------


async def test_admin_actions_need_reauth(admin, make_user):
    await make_user("alice")
    users = {u["username"]: u for u in (await admin.get("/api/users")).json()}
    uid, me = users["alice"]["id"], users["admin"]["id"]
    admin.reauth_pw = None
    new = {"username": "evil", "password": "x", "role": "admin"}
    assert (await admin.post("/api/users", json=new)).json() == {"detail": "password_required"}
    assert (await admin.patch(f"/api/users/{uid}", json={"role": "admin"})).status_code == 401
    assert (await admin.patch(f"/api/users/{uid}", json={"password": "new-pw"})).status_code == 401
    assert (await admin.post(f"/api/users/{uid}/totp/reset")).status_code == 401
    assert (await admin.post("/api/provision/qr", json={"user_id": uid})).status_code == 401
    assert (await admin.post("/api/provision/invite", json={"user_id": uid})).status_code == 401
    # own QR code needs no re-auth; disabling doesn't either (it only removes access)
    assert (await admin.post("/api/provision/qr", json={})).status_code == 201
    assert (await admin.patch(f"/api/users/{uid}", json={"is_disabled": True})).status_code == 200
    # wrong password: 400, right password: through
    assert (await admin.post("/api/users", json={**new, "admin_password": "nope"})).status_code == 400
    assert (await admin.post("/api/users", json={**new, "admin_password": "admin-pass-1"})).status_code == 201
    # an admin never sets their own password here, even re-authenticated
    r = await admin.patch(f"/api/users/{me}", json={"password": "attacker", "admin_password": "admin-pass-1"})
    assert r.status_code == 400
    assert (await admin.post(f"/api/users/{me}/totp/reset", json={"admin_password": "admin-pass-1"})).status_code == 400


async def test_admin_reauth_asks_for_totp_when_enabled(admin, make_user):
    import time

    from backend import totp

    await make_user("alice")
    secret = (await admin.post("/api/auth/totp/setup", json={"password": "admin-pass-1"})).json()["secret"]
    step = int(time.time() // 30)
    assert (await admin.post("/api/auth/totp/enable", json={"code": totp.code_at(secret, step)})).status_code == 200
    new = {"username": "evil", "password": "x"}
    r = await admin.post("/api/users", json=new)
    assert r.status_code == 401 and r.json()["detail"] == "totp_required"
    # the code that just enabled the factor is spent (replay); the next step's code works once
    code = totp.code_at(secret, step + 1)
    assert (await admin.post("/api/users", json={**new, "admin_totp": code})).status_code == 201
    r = await admin.post("/api/users", json={"username": "evil2", "password": "x", "admin_totp": code})
    assert r.status_code == 401  # replayed


# ---- I2 / N2 / N3 -----------------------------------------------------------------------------------------------


async def test_change_password_is_throttled(make_user):
    c = await make_user("carol")
    codes = [
        (
            await c.post("/api/auth/change-password", json={"current_password": f"bad{i}", "new_password": "zzz"})
        ).status_code
        for i in range(11)
    ]
    assert codes[:10] == [400] * 10 and codes[10] == 429
    r = await c.post("/api/auth/change-password", json={"current_password": "second-pass-1", "new_password": "zzz"})
    assert r.status_code == 429  # even the right one, until the window passes


async def test_username_lockout_does_not_lock_out_own_browser(app, make_user):
    c = await make_user("carol")  # c carries a genuine session cookie for carol
    strangers = await _client(app)
    for _ in range(31):  # per-username budget (30) used up by strangers rotating IPs
        from backend.auth import user_throttle

        user_throttle.fail("carol")
    r = await strangers.post("/api/auth/login", json={"username": "carol", "password": "second-pass-1"})
    assert r.status_code == 429
    r = await c.post("/api/auth/login", json={"username": "carol", "password": "second-pass-1"})
    assert r.status_code == 200  # her own browser still gets in


async def test_unknown_user_costs_a_bcrypt_check(app, monkeypatch):
    from backend import auth

    calls = []
    real = auth.verify_password
    monkeypatch.setattr(auth, "verify_password", lambda p, h: calls.append(h) or real(p, h))
    c = await _client(app)
    r = await c.post("/api/auth/login", json={"username": "nobody", "password": "x"})
    assert r.status_code == 401 and len(calls) == 1  # verified against a dummy hash, not skipped


# ---- I3: one-time links die with the credential ------------------------------------------------------------------


async def test_qr_dies_on_logout_others_and_password_change(app, make_user):
    c = await make_user("dave")
    for action in (
        lambda: c.post("/api/auth/logout-others"),
        lambda: c.post(
            "/api/auth/change-password", json={"current_password": "second-pass-1", "new_password": "third-pass-1"}
        ),
    ):
        tok = (await c.post("/api/provision/qr", json={})).json()["token"]
        assert (await action()).status_code == 200
        other = await _client(app)
        assert (await other.post("/api/provision/redeem", json={"token": tok})).status_code == 410
        assert (await other.get("/api/auth/me")).status_code == 401
        c.reauth_pw = None


async def test_invite_and_qr_die_on_admin_password_reset(app, admin, make_user):
    await make_user("erin")
    uid = next(u["id"] for u in (await admin.get("/api/users")).json() if u["username"] == "erin")
    qr = (await admin.post("/api/provision/qr", json={"user_id": uid})).json()["token"]
    inv = (await admin.post("/api/provision/invite", json={"user_id": uid})).json()["token"]
    assert (await admin.patch(f"/api/users/{uid}", json={"password": "reset-pass-1"})).status_code == 200
    other = await _client(app)
    for tok in (qr, inv):
        assert (await other.post("/api/provision/redeem", json={"token": tok, "password": "mine-1"})).status_code == 410


# ---- I5: no default credentials ----------------------------------------------------------------------------------


async def test_first_run_generates_password_and_hint_has_no_credentials(app, monkeypatch, caplog, tmp_path):
    from sqlalchemy import delete

    from backend import database, main
    from backend.models import User

    async with database.SessionLocal() as db:
        await db.execute(delete(User))
        await db.commit()
    monkeypatch.setattr(config, "ADMIN_PASSWORD", "")
    caplog.set_level("WARNING")
    await main.ensure_admin()
    logged = "\n".join(r.getMessage() for r in caplog.records)
    assert "FIRST RUN" in logged
    pw = next(ln.strip() for ln in logged.splitlines() if ln.strip() and " " not in ln.strip() and "=" not in ln)
    assert len(pw) >= 16 and pw != "admin"
    c = await _client(app)
    hint = (await c.get("/api/auth/hint")).json()
    assert hint["first_run"] is True and "default_login" not in hint and pw not in str(hint)
    assert (await c.post("/api/auth/login", json={"username": "admin", "password": "admin"})).status_code == 401
    assert (await c.post("/api/auth/login", json={"username": "admin", "password": pw})).status_code == 200
    assert (await c.get("/api/auth/me")).json()["must_change_password"] is True


# ---- I6 / N5 -----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("bad", ["short", "ci-dummy", "change-me-to-a-long-random-string", "x" * 31])
def test_weak_env_secret_key_refused(monkeypatch, bad):
    monkeypatch.setenv("SECRET_KEY", bad)
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        config.secret_key()


def test_strong_env_secret_key_accepted(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "k" * 40)
    assert config.secret_key() == b"k" * 40


def test_generated_key_file_is_private(monkeypatch, tmp_path):
    monkeypatch.delenv("SECRET_KEY")
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    config.secret_key()
    assert (tmp_path / "secret.key").stat().st_mode & 0o777 == 0o600


async def test_token_without_sid_is_rejected(app, make_user):
    from backend import database
    from backend.auth import make_token
    from backend.models import User
    from sqlalchemy import select

    await make_user("frank")
    async with database.SessionLocal() as db:
        u = await db.scalar(select(User).where(User.username == "frank"))
    c = await _client(app)
    c.cookies.set(COOKIE_NAME, make_token(u.id, u.token_version))
    assert (await c.get("/api/auth/me")).status_code == 401


# ---- N1: CSRF ----------------------------------------------------------------------------------------------------


async def test_csrf_blocks_cross_site_unsafe_requests(make_user):
    c = await make_user("gina")
    body = {"current_password": "bad", "new_password": "x"}
    url = "/api/auth/change-password"
    assert (await c.post(url, json=body, headers={"Sec-Fetch-Site": "cross-site"})).status_code == 403
    assert (await c.post(url, json=body, headers={"Origin": "https://evil.example"})).status_code == 403
    assert (
        await c.post(url, content="a=b", headers={"Content-Type": "application/x-www-form-urlencoded"})
    ).status_code == 403
    assert (await c.post(url, json=body, headers={"Sec-Fetch-Site": "same-origin"})).status_code == 400
    assert (await c.post(url, json=body, headers={"Origin": "http://test"})).status_code == 400
    assert (await c.post(url, json=body)).status_code == 400  # curl-style JSON client
    assert (await c.get("/api/auth/me", headers={"Sec-Fetch-Site": "cross-site"})).status_code == 200  # safe method


async def test_origin_mismatches_are_logged_with_what_was_seen(make_user, app, caplog):
    c = await make_user("gina")
    caplog.set_level("WARNING")
    r = await c.post(
        "/api/auth/change-password",
        json={"current_password": "x", "new_password": "y"},
        headers={"Origin": "https://dd.example.com"},
    )
    assert r.status_code == 403
    msg = "\n".join(x.getMessage() for x in caplog.records)
    assert "cross-site request blocked" in msg and "https://dd.example.com" in msg and "Host='test'" in msg
    caplog.clear()
    ws = FakeWS(cookie_of(c))
    ws.headers = Headers({**dict(ws.headers), "origin": "https://dd.example.com"})
    await phone.ws_sip(ws)
    assert ws.closed == 4403
    msg = "\n".join(x.getMessage() for x in caplog.records)
    assert "phone WebSocket refused" in msg and "Origin='https://dd.example.com'" in msg and "PUBLIC_URL" in msg


async def test_hint_keeps_the_default_login_for_an_upgraded_untouched_admin(app, monkeypatch):
    from backend import database
    from backend.auth import hash_password
    from backend.models import User
    from sqlalchemy import select

    monkeypatch.setattr(config, "ADMIN_PASSWORD", "")
    async with database.SessionLocal() as db:
        a = await db.scalar(select(User).where(User.username == "admin"))
        a.password_hash, a.must_change_password, a.last_login_at = hash_password("admin"), True, None
        await db.commit()
    c = await _client(app)
    hint = (await c.get("/api/auth/hint")).json()
    assert hint["default_login"] == {"username": "admin", "password": "admin"} and hint["first_run"] is False
    async with database.SessionLocal() as db:  # a generated (random) first-run password: only "see the log"
        a = await db.scalar(select(User).where(User.username == "admin"))
        a.password_hash = hash_password("something-generated-1")
        await db.commit()
    hint = (await c.get("/api/auth/hint")).json()
    assert hint["first_run"] is True and "default_login" not in hint


# ---- N8: forwarded host --------------------------------------------------------------------------------------------


def test_forwarded_host_only_from_trusted_peer(monkeypatch):
    monkeypatch.setenv("FORWARDED_ALLOW_IPS", "10.0.0.5")
    h = Headers(
        {"host": "internal:8000", "x-forwarded-host": "phone.example.com", "origin": "https://phone.example.com"}
    )
    from backend import csrf

    assert csrf.origin_matches(h, {"client": ("10.0.0.5", 1)})
    assert not csrf.origin_matches(h, {"client": ("203.0.113.9", 1)})


# ---- N7 / N9 / ready ---------------------------------------------------------------------------------------------


async def test_admin_group_without_groups_header_never_demotes(app, monkeypatch, caplog):
    from backend import sso

    monkeypatch.setattr(config, "AUTH_PROXY_ADMIN_GROUP", "admins", raising=False)
    monkeypatch.setattr(config, "AUTH_PROXY_GROUPS_HEADER", "", raising=False)
    caplog.set_level("ERROR")
    sso.validate_startup()
    assert "AUTH_PROXY_GROUPS_HEADER" in caplog.text


async def test_push_endpoint_of_another_live_user_is_not_taken_over(app, make_user):
    from tests.test_push import _receiver

    alice, bob = await make_user("alice"), await make_user("bob")
    _, p256dh, auth, _, _ = _receiver()
    sub = {"endpoint": "https://push.example.com/shared", "keys": {"p256dh": p256dh, "auth": auth}}
    assert (await alice.post("/api/push/subscribe", json=sub)).status_code == 200
    assert (await bob.post("/api/push/subscribe", json=sub)).status_code == 409  # alice is still signed in on it
    await alice.post("/api/auth/logout")
    assert (await bob.post("/api/push/subscribe", json=sub)).status_code == 200  # shared device, alice gone


async def test_ready_does_not_echo_exceptions(app, monkeypatch):
    from backend import database, main

    class Boom:
        async def __aenter__(self):
            raise RuntimeError("secret path /data/x.db")

        async def __aexit__(self, *a):
            return False

    monkeypatch.setattr(database, "SessionLocal", lambda: Boom())
    r = await main.ready()
    assert r.status_code == 503 and b"secret" not in r.body and b"/data" not in r.body


async def test_delete_user_closes_sockets_and_rotates_web_passwords(admin, make_user, monkeypatch):
    from backend.api import users as users_api

    calls = []
    real_rotate = users_api.rotate_web_passwords

    async def rotate(db, uid, include_shared=False):
        calls.append(("rotate", uid, include_shared))
        return await real_rotate(db, uid, include_shared=include_shared)

    monkeypatch.setattr(users_api, "close_user_sockets", lambda uid, *a, **k: calls.append(("close", uid)))
    monkeypatch.setattr(users_api, "rotate_web_passwords", rotate)
    bob = await make_user("bob")
    bid = (await bob.get("/api/auth/me")).json()["id"]
    assert (await admin.delete(f"/api/users/{bid}")).status_code == 204
    assert calls == [("close", bid), ("rotate", bid, True)]
