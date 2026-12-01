"""Login "Keep me signed in" (#91): lifetime of the cookie, the JWT and the device session; admin switch; caps."""

import re
import time
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from sqlalchemy import select

from backend import config, database, sso
from backend.models import User
from backend.models_ops import OidcLink
from backend.models_sessions import UserSession

from .conftest import _client
from .test_ops import _callback, client_from, oidc  # noqa: F401  (oidc is a fixture)

SESSION_H = 168
DAYS = 30
DAY_S = 24 * 3600


@pytest.fixture(autouse=True)
def _defaults(monkeypatch):
    monkeypatch.setattr(config, "SESSION_HOURS", SESSION_H)
    monkeypatch.setattr(config, "REMEMBER_ME_ENABLED", True)
    monkeypatch.setattr(config, "REMEMBER_ME_DAYS", DAYS)


def max_age(r) -> int:
    return int(re.search(r"max-age=(\d+)", r.headers["set-cookie"], re.I).group(1))


def jwt_hours(r) -> float:
    token = re.search(r"dialdeck_session=([^;]+)", r.headers["set-cookie"]).group(1)
    exp = jwt.decode(token, options={"verify_signature": False})["exp"]
    return (exp - time.time()) / 3600


def close(a, b, tol=0.1) -> bool:
    return abs(a - b) < tol


async def sessions():
    async with database.SessionLocal() as db:
        return (await db.scalars(select(UserSession).order_by(UserSession.created_at))).all()


async def login(app, user="admin", pw="admin", **extra):
    c = await _client(app)
    return c, await c.post("/api/auth/login", json={"username": user, "password": pw, **extra})


async def test_hint_reports_the_setting(app, monkeypatch):
    c = await _client(app)
    assert (await c.get("/api/auth/hint")).json()["remember_me"] == {"enabled": True, "days": DAYS}
    monkeypatch.setattr(config, "REMEMBER_ME_ENABLED", False)
    assert (await c.get("/api/auth/hint")).json()["remember_me"]["enabled"] is False


async def test_standard_login_keeps_session_hours(app):
    _, r = await login(app)
    assert r.status_code == 200
    assert max_age(r) == SESSION_H * 3600 and close(jwt_hours(r), SESSION_H)
    assert [s.remembered for s in await sessions()] == [False]
    _, r = await login(app, remember=False)
    assert max_age(r) == SESSION_H * 3600


async def test_remembered_login_lasts_n_days_everywhere(app):
    c, r = await login(app, remember=True)
    assert max_age(r) == DAYS * DAY_S and close(jwt_hours(r), DAYS * 24)
    assert [s.remembered for s in await sessions()] == [True]
    dev = (await c.get("/api/devices")).json()["devices"][0]
    assert dev["remembered"] is True and dev["remembered_days"] == DAYS


async def test_admin_off_ignores_remember(app, monkeypatch):
    monkeypatch.setattr(config, "REMEMBER_ME_ENABLED", False)
    _, r = await login(app, remember=True)
    assert max_age(r) == SESSION_H * 3600 and close(jwt_hours(r), SESSION_H)
    assert [s.remembered for s in await sessions()] == [False]


async def test_remember_never_shortens_a_session(app, monkeypatch):
    monkeypatch.setattr(config, "REMEMBER_ME_DAYS", 1)  # 24 h < SESSION_HOURS
    _, r = await login(app, remember=True)
    assert max_age(r) == SESSION_H * 3600


async def test_client_cannot_name_a_lifetime_or_exceed_the_cap(app):
    # the only knob is a boolean: extra fields are ignored, a non-boolean is rejected
    _, r = await login(app, remember=True, remember_days=3650, hours=99999)
    assert max_age(r) == DAYS * DAY_S
    _, r = await login(app, remember="forever")
    assert r.status_code == 422


async def test_setting_is_validated_1_to_365(app, admin):
    for bad in (0, 366):
        r = await admin.put("/api/admin/settings", json={"values": {"REMEMBER_ME_DAYS": bad}})
        assert r.status_code in (400, 422), r.text
    r = await admin.put("/api/admin/settings", json={"values": {"REMEMBER_ME_DAYS": 365}})
    assert r.status_code == 200, r.text


async def test_reused_session_keeps_the_remembered_lifetime(app):
    c, _ = await login(app, remember=True)
    r = await c.post("/api/auth/logout-others")
    assert r.status_code == 200 and max_age(r) == DAYS * DAY_S
    assert len(await sessions()) == 1


async def test_remembered_session_is_not_pruned_before_it_expires(app):
    c, _ = await login(app, remember=True)
    async with database.SessionLocal() as db:
        row = (await db.scalars(select(UserSession))).one()
        row.last_seen_at = datetime.now(timezone.utc) - timedelta(days=DAYS - 1)
        await db.commit()
    await login(app)  # creating a session prunes the stale ones
    assert len(await sessions()) == 2
    assert (await c.get("/api/auth/me")).status_code == 200


async def _sso_callback(app, remember: bool):
    state = sso.pack_state("st", "n0nce", "verifier", None, None, remember)
    async with client_from(app, "127.0.0.1") as c:
        return await c.get(
            "/api/auth/oidc/callback",
            params={"code": "c", "state": "st"},
            headers={"Cookie": f"dialdeck_oidc={state}"},
        )


async def test_sso_standard_and_remembered(app, admin, oidc, monkeypatch):  # noqa: F811
    oidc.update(sub="s-admin", preferred_username="admin")
    monkeypatch.setattr(config, "OIDC_SESSION_HOURS", 24)
    async with database.SessionLocal() as db:
        uid = (await db.scalar(select(User).where(User.username == "admin"))).id
        db.add(OidcLink(user_id=uid, issuer=config.OIDC_ISSUER, subject="s-admin"))
        await db.commit()
    async with client_from(app, "127.0.0.1") as c:
        assert max_age(await _callback(c)) == 24 * 3600  # OIDC_SESSION_HOURS as before
    assert max_age(await _sso_callback(app, False)) == 24 * 3600
    assert max_age(await _sso_callback(app, True)) == DAYS * DAY_S
    assert (await sessions())[-1].remembered is True
    monkeypatch.setattr(config, "REMEMBER_ME_ENABLED", False)
    assert max_age(await _sso_callback(app, True)) == 24 * 3600


async def test_oidc_start_carries_remember(app, oidc):  # noqa: F811
    c = await _client(app)

    def state(r):
        return sso.unpack_state(re.search(r"dialdeck_oidc=([^;]+)", r.headers["set-cookie"]).group(1))

    assert state(await c.get("/api/auth/oidc/start", params={"remember": 1})).get("m") == 1
    assert "m" not in state(await c.get("/api/auth/oidc/start"))


# ---- server-side lifetime, re-issue, push horizon, pre-#91 databases --------------------------------------------------


def aged(sid, user_id, token_version, age_days, left_days):
    """A genuine token for `sid` signed `age_days` ago that still has `left_days` before its own exp."""
    from backend.auth import make_token

    now = int(time.time())
    keep = (now - int(age_days * DAY_S), now + int(left_days * DAY_S))
    return make_token(user_id, token_version, sid=sid, keep=keep)


async def remembered_login(app):
    c, r = await login(app, remember=True)
    assert r.status_code == 200
    row = (await sessions())[-1]
    return c, row.id, r.json()["id"]


async def test_old_remembered_token_is_refused_when_the_feature_goes_off(app, monkeypatch):
    from backend.auth import _session_cache

    c, sid, uid = await remembered_login(app)
    c.cookies.set("dialdeck_session", aged(sid, uid, 0, age_days=10, left_days=20))
    assert (await c.get("/api/auth/me")).status_code == 200  # 10 d < 30 d
    monkeypatch.setattr(config, "REMEMBER_ME_ENABLED", False)
    _session_cache.clear()
    assert (await c.get("/api/auth/me")).status_code == 401  # 10 d > SESSION_HOURS (7 d)
    c.cookies.set("dialdeck_session", aged(sid, uid, 0, age_days=3, left_days=27))
    assert (await c.get("/api/auth/me")).status_code == 200


async def test_lowering_remember_days_cuts_existing_remembered_tokens(app, monkeypatch):
    c, sid, uid = await remembered_login(app)
    monkeypatch.setattr(config, "SESSION_HOURS", 24)
    c.cookies.set("dialdeck_session", aged(sid, uid, 0, age_days=10, left_days=20))
    assert (await c.get("/api/auth/me")).status_code == 200
    monkeypatch.setattr(config, "REMEMBER_ME_DAYS", 5)
    assert (await c.get("/api/auth/me")).status_code == 401


async def test_token_without_iat_keeps_working_until_exp(app):
    from backend.crypto import derive

    c, sid, uid = await remembered_login(app)
    old = jwt.encode(
        {"sub": str(uid), "ver": 0, "sid": sid, "exp": int(time.time()) + 3600}, derive("jwt"), algorithm="HS256"
    )
    c.cookies.set("dialdeck_session", old)
    assert (await c.get("/api/auth/me")).status_code == 200


async def test_reissue_keeps_the_original_expiry(app):
    c, sid, uid = await remembered_login(app)
    tok = aged(sid, uid, 0, age_days=10, left_days=20)
    c.cookies.set("dialdeck_session", tok)
    before = jwt.decode(tok, options={"verify_signature": False})
    r = await c.post("/api/auth/logout-others")
    assert r.status_code == 200
    cookie = re.search(r"dialdeck_session=([^;]+)", r.headers["set-cookie"]).group(1)
    after = jwt.decode(cookie, options={"verify_signature": False})
    assert after["iat"] == before["iat"] and after["exp"] == before["exp"]
    assert abs(max_age(r) - 20 * DAY_S) < 120


async def test_devices_days_only_while_enabled(app, monkeypatch):
    c, _, _ = await remembered_login(app)
    assert (await c.get("/api/devices")).json()["devices"][0]["remembered_days"] == DAYS
    monkeypatch.setattr(config, "REMEMBER_ME_ENABLED", False)
    dev = (await c.get("/api/devices")).json()["devices"][0]
    assert dev["remembered"] is True and dev["remembered_days"] is None


async def test_push_reaches_a_remembered_session_idle_for_20_days(app, monkeypatch):
    from backend import push
    from backend.models import PushSubscription
    from backend.models_sessions import PushHealth

    async def fake_deliver(db, sub, body, ttl):
        return True, 201

    monkeypatch.setattr(push, "_deliver", fake_deliver)
    await remembered_login(app)
    rows = await sessions()
    async with database.SessionLocal() as db:
        for i, row in enumerate(rows):
            sub = PushSubscription(user_id=row.user_id, endpoint=f"https://push.example.com/{i}", p256dh="p", auth="a")
            db.add(sub)
            await db.flush()
            db.add(PushHealth(subscription_id=sub.id, session_id=row.id))
            (await db.get(UserSession, row.id)).last_seen_at = datetime.now(timezone.utc) - timedelta(days=20)
        await db.commit()
    assert await push.send_to_user(rows[0].user_id, {}) == 1  # idle 20 d, but the horizon is REMEMBER_ME_DAYS
    monkeypatch.setattr(config, "REMEMBER_ME_ENABLED", False)
    assert await push.send_to_user(rows[0].user_id, {}) == 0
