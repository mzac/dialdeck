"""App lock (M3): PIN storage, wrong-try backoff, session revocation, password fallback."""

import pytest

from backend.api import applock

PW = "second-pass-1"


@pytest.fixture(autouse=True)
def mounted(app):
    from backend.api import applock as mod

    if "/api/me/applock/verify" not in {getattr(r, "path", "") for r in app.routes}:
        app.include_router(mod.router)
        app.router.routes.insert(0, app.router.routes.pop())
    mod.applock_throttle.state.clear()
    now = [1000.0]
    mod._clock = lambda: now[0]
    app.state.fake_now = now
    yield
    mod._clock = __import__("time").monotonic


async def set_pin(c, pin="2468", pw=PW):
    return await c.put("/api/me/applock", json={"pin": pin, "admin_password": pw})


async def verify(c, **body):
    return await c.post("/api/me/applock/verify", json=body)


async def test_set_and_verify(make_user):
    bob = await make_user("bob")
    assert (await bob.get("/api/me/applock")).json() == {"set": False}
    assert (await verify(bob, pin="2468")).status_code == 400  # nothing set yet
    assert (await set_pin(bob, pw="wrong")).status_code == 400  # needs the account password
    assert (await set_pin(bob, "12")).status_code == 422  # 4-8 digits
    assert (await set_pin(bob, "abcd")).status_code == 422
    assert (await set_pin(bob, "123456789")).status_code == 422
    assert (await set_pin(bob)).status_code == 200
    assert (await bob.get("/api/me/applock")).json() == {"set": True}
    assert (await verify(bob, pin="2468")).json() == {"ok": True}
    assert (await verify(bob, pin="1111")).status_code == 403
    assert (await verify(bob, password=PW)).json() == {"ok": True}  # the fallback
    assert (await verify(bob, password="nope")).status_code == 403
    assert (await verify(bob)).status_code == 400
    assert (await verify(bob, pin="2468", password=PW)).status_code == 400
    r = await bob.post("/api/me/applock/remove", json={"admin_password": PW})
    assert r.json() == {"set": False}


async def test_pin_is_hashed_and_per_user(make_user):
    from backend import database
    from backend.models_modes import AppLockPin

    bob = await make_user("bob")
    carol = await make_user("carol")
    await set_pin(bob)
    assert (await verify(carol, pin="2468")).status_code == 400  # carol has no PIN: bob's is not hers
    async with database.SessionLocal() as db:
        row = (await db.get(AppLockPin, 2)) or (await db.get(AppLockPin, 3))
        assert row and "2468" not in row.pin_hash and row.pin_hash.startswith("$2")


async def test_backoff_and_revocation(app, make_user):
    clock = app.state.fake_now
    bob = await make_user("bob")
    await set_pin(bob)
    for _ in range(4):
        assert (await verify(bob, pin="0000")).status_code == 403
    r = await verify(bob, pin="0000")  # the 5th wrong try locks it for 60 s
    assert r.status_code == 429 and r.json()["retry_after"] == 60
    assert (await verify(bob, pin="2468")).status_code == 429  # even the right PIN waits
    clock[0] += 61
    assert (await verify(bob, pin="0000")).status_code == 429  # 6th: doubled to 120 s
    assert (await verify(bob, pin="2468")).status_code == 429
    clock[0] += 121
    r = await verify(bob, pin="0000")  # 7th
    assert r.status_code == 429 and r.json()["retry_after"] == 240
    clock[0] += 241
    assert (await verify(bob, pin="0000")).status_code == 429  # 8th: 480 s
    clock[0] += 481
    assert (await verify(bob, pin="0000")).status_code == 429  # 9th: 960 s
    clock[0] += 961
    r = await verify(bob, pin="0000")  # 10th: this session is revoked
    assert r.status_code == 401 and r.json()["detail"] == "session_revoked"
    assert (await bob.get("/api/auth/me")).status_code == 401


async def test_success_resets_the_counter(app, make_user):
    bob = await make_user("bob")
    await set_pin(bob)
    for _ in range(4):
        await verify(bob, pin="0000")
    assert (await verify(bob, pin="2468")).status_code == 200
    for _ in range(4):
        assert (await verify(bob, pin="0000")).status_code == 403  # starts again from zero


async def test_password_tries_count_too(make_user):
    bob = await make_user("bob")
    await set_pin(bob)
    for _ in range(4):
        await verify(bob, password="nope")
    assert (await verify(bob, password="nope")).status_code == 429
    assert (await verify(bob, pin="2468")).status_code == 429


def test_throttle_unit():
    t = applock.AppLockThrottle()
    assert [t.fail(1) for _ in range(4)] == [(0, False)] * 4
    assert t.fail(1) == (60, False)
    assert t.wait(1) > 0
    t.reset(1)
    assert t.wait(1) == 0
