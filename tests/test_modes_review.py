"""M3 review follow-ups: expiry clean-up ordering, time zones, forced password change, parallel PIN guesses."""

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from backend import database
from backend.api import applock
from backend.models import User
from backend.models_modes import UserMode
from backend.modes import sweep_expired_guests

from .conftest import _client
from .test_applock import PW, set_pin, verify
from .test_modes import mounted, set_mode, soon, uid  # noqa: F401  (autouse fixture)


async def expire(b: int, **user_kw) -> None:
    async with database.SessionLocal() as db:
        row = await db.get(UserMode, b)
        row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        for k, v in user_kw.items():
            setattr(await db.get(User, b), k, v)
        await db.commit()


def test_throttle_unit():
    t = applock.AppLockThrottle()
    key = (1, "s")
    for _ in range(5):
        assert t.begin(key) == ("go", 0)  # the 5th is still checked, and starts the lockout
    assert t.wait(key) > 0
    assert t.begin(key)[0] == "locked"
    t.succeed(key)
    assert t.wait(key) == 0
    nk = (2, None)  # proxy-header sign-in has no session id: a success never clears the count
    for _ in range(3):
        t.begin(nk)
    t.succeed(nk)
    assert t.state[nk].fails == 3


async def test_parallel_guesses_are_counted_before_the_check(make_user):
    bob = await make_user("bob")
    await set_pin(bob)
    res = await asyncio.gather(*[verify(bob, pin=f"{i:04d}") for i in range(20)])
    codes = [r.status_code for r in res]
    assert codes.count(403) <= 4  # the lockout starts at the 5th try, however many arrive at once
    assert 429 in codes
    assert (await verify(bob, pin="2468")).status_code == 429


async def test_other_sessions_success_does_not_clear_the_count(app, make_user):
    bob = await make_user("bob")
    await set_pin(bob)
    other = await _client(app)  # a second device of bob (the attacker's session)
    assert (await other.post("/api/auth/login", json={"username": "bob", "password": PW})).status_code == 200
    for _ in range(4):
        assert (await verify(other, pin="0000")).status_code == 403
    assert (await verify(bob, pin="2468")).status_code == 200  # the owner unlocks
    assert (await verify(other, pin="0000")).status_code == 429  # the attacker's 5th try still locks
    await other.aclose()


async def test_expiry_cleanup_finishes_even_if_caller_is_cancelled(admin, make_user):
    """A websocket task that notices the expiry is cancelled when the sockets close: the clean-up must survive it."""
    from backend import modes

    bob = await make_user("bob")
    b = await uid(bob)
    await set_mode(admin, b, "guest", expires_at=soon(hours=1))
    await expire(b)
    async with database.SessionLocal() as db:
        user = await db.get(User, b)
        row = await db.get(UserMode, b)
        task = asyncio.ensure_future(modes.expire_if_due(db, user, row))
        await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    for _ in range(100):
        await asyncio.sleep(0.05)
        async with database.SessionLocal() as db:
            if (await db.get(UserMode, b)).cleaned:
                break
    async with database.SessionLocal() as db:
        assert (await db.get(UserMode, b)).cleaned is True
        assert (await db.get(User, b)).is_disabled is True
    assert (await bob.get("/api/auth/me")).status_code == 401


async def test_sweeper_finishes_cleanup_of_disabled_guest(admin, make_user):
    bob = await make_user("bob")
    b = await uid(bob)
    await set_mode(admin, b, "guest", expires_at=soon(hours=1))
    await expire(b, is_disabled=True)  # disabled by a path that never finished the clean-up
    async with database.SessionLocal() as db:
        assert await sweep_expired_guests(db) == 1
        assert (await db.get(UserMode, b)).cleaned is True
        assert await sweep_expired_guests(db) == 0  # idempotent


async def test_guest_expiry_timezone(admin, make_user):
    bob = await make_user("bob")
    b = await uid(bob)
    local = (datetime.now(timezone.utc) + timedelta(hours=5)).astimezone(timezone(timedelta(hours=-5)))
    r = await set_mode(admin, b, "guest", expires_at=local.isoformat())
    assert r.status_code == 200
    got = datetime.fromisoformat(r.json()["expires_at"])
    assert got.utcoffset() is not None  # always returned with an offset
    assert abs((got - local).total_seconds()) < 1  # the same instant
    r2 = await set_mode(admin, b, "guest", expires_at=r.json()["expires_at"])  # a re-save does not move it
    assert datetime.fromisoformat(r2.json()["expires_at"]) == got


async def test_guest_can_finish_forced_password_change(app, admin):
    r = await admin.post(
        "/api/users", json={"username": "gina", "password": "first-pass-1", "must_change_password": True}
    )
    await set_mode(admin, r.json()["id"], "guest", expires_at=soon(hours=1))
    c = await _client(app)
    assert (await c.post("/api/auth/login", json={"username": "gina", "password": "first-pass-1"})).status_code == 200
    pw = {"current_password": "first-pass-1", "new_password": "second-pass-1"}
    assert (await c.post("/api/auth/change-password", json=pw)).status_code == 200
    pw = {"current_password": "second-pass-1", "new_password": "third-pass-1"}
    assert (await c.post("/api/auth/change-password", json=pw)).status_code == 403  # blocked again afterwards
    await c.aclose()


async def test_admin_is_never_restricted(admin, make_user):
    bob = await make_user("bob")
    b = await uid(bob)
    await set_mode(admin, b, "guest", expires_at=soon(hours=1))
    assert (await admin.patch(f"/api/users/{b}", json={"role": "admin"})).status_code == 200
    assert (await bob.post("/api/favorites", json={"name": "x", "number": "100"})).status_code == 201
    await expire(b)
    assert (await bob.get("/api/auth/me")).status_code == 200  # an expired mode row does not disable an admin
