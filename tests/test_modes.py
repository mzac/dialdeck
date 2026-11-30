"""User modes (M3): kiosk and guest are enforced server-side, guests expire, nobody escalates themselves."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from backend import database
from backend.models import User
from backend.models_modes import UserMode
from backend.modes import blocked

from .conftest import PROFILE


@pytest.fixture(autouse=True)
def mounted(app):
    """Until main.py includes the M3 routers (integration step), mount them here."""
    from backend.api import applock, policy_user

    paths = {getattr(r, "path", "") for r in app.routes}
    for mod, probe in ((policy_user, "/api/me/mode"), (applock, "/api/me/applock/verify")):
        if probe not in paths:
            app.include_router(mod.router)
            app.router.routes.insert(0, app.router.routes.pop())
    yield


async def uid(c) -> int:
    return (await c.get("/api/auth/me")).json()["id"]


def soon(**kw) -> str:
    return (datetime.now(timezone.utc) + timedelta(**kw)).isoformat()


async def set_mode(admin, user_id: int, mode: str, **kw):
    return await admin.put(f"/api/admin/users/{user_id}/mode", json={"mode": mode, **kw})


def test_blocked_table():
    assert blocked("kiosk", "POST", "/api/profiles")
    assert blocked("guest", "PUT", "/api/favorites/3")
    assert blocked("guest", "DELETE", "/api/contacts/3")
    assert blocked("kiosk", "POST", "/api/auth/change-password")
    assert not blocked("kiosk", "POST", "/api/auth/logout")
    assert not blocked("guest", "POST", "/api/push/subscribe")
    assert not blocked("guest", "POST", "/api/me/applock/verify")
    assert not blocked("guest", "GET", "/api/favorites")
    assert blocked("guest", "GET", "/api/directory")
    assert blocked("guest", "GET", "/api/account/export")
    assert blocked("kiosk", "GET", "/api/devices")
    assert not blocked("normal", "POST", "/api/profiles")
    assert not blocked("simple", "POST", "/api/profiles")


async def test_kiosk_cannot_write(admin, make_user):
    bob = await make_user("bob")
    assert (await set_mode(admin, await uid(bob), "kiosk")).status_code == 200
    assert (await bob.post("/api/profiles", json=PROFILE)).status_code == 403
    assert (await bob.post("/api/favorites", json={"name": "x", "number": "100"})).status_code == 403
    assert (await bob.post("/api/contacts", json={"name": "x", "phones": []})).status_code == 403
    assert (await bob.put("/api/account/ui-prefs", json={"prefs": {}})).status_code == 403
    pw = {"current_password": "second-pass-1", "new_password": "xxxxxxxxx1"}
    assert (await bob.post("/api/auth/change-password", json=pw)).status_code == 403
    assert (await bob.get("/api/favorites")).status_code == 200  # reads (the favourites grid) still work
    assert (await bob.get("/api/profiles")).status_code == 200
    assert (await bob.get("/api/directory")).status_code == 403
    assert (await bob.get("/api/account/export")).status_code == 403
    assert (await bob.get("/api/users")).status_code == 403  # admin routes stay admin only
    assert (await bob.post("/api/auth/logout")).status_code == 200  # the allowlist


async def test_guest_expiry_disables_and_401(admin, make_user):
    bob = await make_user("bob")
    b = await uid(bob)
    assert (await set_mode(admin, b, "guest", expires_at=soon(hours=1))).status_code == 200
    assert (await bob.get("/api/favorites")).status_code == 200
    async with database.SessionLocal() as db:  # time passes
        row = await db.get(UserMode, b)
        row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        await db.commit()
    assert (await bob.get("/api/favorites")).status_code == 401
    assert (await bob.get("/api/auth/me")).status_code == 401  # the session is gone too
    async with database.SessionLocal() as db:
        assert (await db.get(User, b)).is_disabled is True
    r = await bob.post("/api/auth/login", json={"username": "bob", "password": "second-pass-1"})
    assert r.status_code in (401, 403)  # the account is disabled


async def test_sweeper_disables_expired_guest(admin, make_user):
    from backend.modes import sweep_expired_guests

    bob = await make_user("bob")
    b = await uid(bob)
    await set_mode(admin, b, "guest", expires_at=soon(hours=1))
    async with database.SessionLocal() as db:
        row = await db.get(UserMode, b)
        row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=5)
        await db.commit()
        assert await sweep_expired_guests(db) == 1
        assert (await db.scalar(select(User.is_disabled).where(User.id == b))) is True
    assert (await bob.get("/api/auth/me")).status_code == 401


async def test_guest_rules(admin, make_user):
    bob = await make_user("bob")
    b = await uid(bob)
    assert (await set_mode(admin, b, "guest")).status_code == 422  # needs an expiry
    assert (await set_mode(admin, b, "guest", expires_at=soon(hours=-1))).status_code == 422
    assert (await set_mode(admin, b, "guest", expires_at=soon(days=400))).status_code == 422
    assert (await set_mode(admin, b, "nonsense")).status_code == 422
    assert (await set_mode(admin, await uid(admin), "kiosk")).status_code == 400  # not the admin themself
    assert (await set_mode(admin, 99999, "kiosk")).status_code == 404
    r = await set_mode(admin, b, "guest", expires_at=soon(days=1))
    assert r.status_code == 200 and r.json()["mode"] == "guest" and r.json()["locked"] is True
    assert (await admin.get(f"/api/admin/users/{b}/mode")).json()["mode"] == "guest"


async def test_no_self_escalation(admin, make_user):
    bob = await make_user("bob")
    b = await uid(bob)
    assert (await bob.get("/api/me/mode")).json()["mode"] == "normal"
    r = await bob.put("/api/me/mode", json={"mode": "simple"})  # free to choose simple
    assert r.status_code == 200 and r.json()["mode"] == "simple" and r.json()["locked"] is False
    assert (await bob.put("/api/me/mode", json={"mode": "normal"})).json()["mode"] == "normal"
    assert (await bob.put("/api/me/mode", json={"mode": "kiosk"})).status_code == 403
    assert (await bob.put("/api/me/mode", json={"mode": "guest"})).status_code == 403
    await set_mode(admin, b, "simple")  # an admin lock: the user can't leave
    assert (await bob.get("/api/me/mode")).json()["locked"] is True
    assert (await bob.put("/api/me/mode", json={"mode": "normal"})).status_code == 403
    await set_mode(admin, b, "kiosk")
    assert (await bob.put("/api/me/mode", json={"mode": "normal"})).status_code == 403
    r = await bob.put(f"/api/admin/users/{b}/mode", json={"mode": "normal"})  # and can't use the admin route
    assert r.status_code == 403
    assert (await bob.get("/api/admin/users/modes")).status_code == 403
    assert (await set_mode(admin, b, "normal")).json()["locked"] is False  # an admin releases it
    assert (await bob.put("/api/me/mode", json={"mode": "simple"})).status_code == 200


def test_kiosk_and_applock_never_sync():
    from backend.accountio import validate_ui_prefs

    for key in ("dialdeck.kiosk", "dialdeck.applock.5"):
        with pytest.raises(ValueError):
            validate_ui_prefs({key: "1"})


async def test_guest_sees_only_own_lines(admin, make_user):
    bob = await make_user("bob")
    carol = await make_user("carol")
    r = await carol.post("/api/profiles", json=PROFILE)
    assert r.status_code == 201
    await set_mode(admin, await uid(bob), "guest", expires_at=soon(hours=1))
    assert (await bob.get("/api/profiles")).json() == []
    assert (await bob.get(f"/api/profiles/{r.json()['id']}")).status_code == 404
    assert (await bob.get(f"/api/profiles/{r.json()['id']}/webrtc")).status_code == 404
