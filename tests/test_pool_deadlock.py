"""#88: a burst of requests on a fresh session must not deadlock the DB pool.

current_user_any holds the request's DB session; session validation used to open a second pooled connection on a
cache miss. Right after sign-in every parallel request missed the cache at once, each held one connection and waited
for another, and with a small pool they all timed out (every API call 500, the phone WebSocket 1006)."""

import asyncio

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend import auth, database


async def test_burst_on_fresh_session_does_not_deadlock_pool(admin):
    url = str(database.engine.url)
    old_engine, old_maker = database.engine, database.SessionLocal
    small = create_async_engine(url, pool_size=2, max_overflow=0, pool_timeout=3)
    database.engine, database.SessionLocal = small, async_sessionmaker(small, expire_on_commit=False)
    try:
        auth._session_cache.clear()  # what a brand-new sign-in looks like: nobody has the sid cached yet
        rs = await asyncio.wait_for(asyncio.gather(*(admin.get("/api/profiles") for _ in range(20))), timeout=20)
        assert [r.status_code for r in rs] == [200] * 20
    finally:
        await small.dispose()
        database.engine, database.SessionLocal = old_engine, old_maker


async def test_concurrent_lookups_of_one_sid_share_a_read(admin, monkeypatch):
    auth._session_cache.clear()
    calls = 0
    real_get = database.AsyncSession.get

    async def counting_get(self, model, ident, *a, **kw):
        nonlocal calls
        if model is auth.UserSession:
            calls += 1
            await asyncio.sleep(0.05)  # keep the lookup in flight while the others arrive
        return await real_get(self, model, ident, *a, **kw)

    monkeypatch.setattr(database.AsyncSession, "get", counting_get)
    rs = await asyncio.gather(*(admin.get("/api/profiles") for _ in range(10)))
    assert all(r.status_code == 200 for r in rs)
    assert calls == 1


async def test_cancelled_leader_does_not_cancel_waiters(admin, monkeypatch):
    """If the request doing the shared session lookup is cancelled, the others look it up themselves."""
    sid = (await admin.get("/api/auth/me")).json() and auth.token_sid(admin.cookies.get(auth.COOKIE_NAME))
    uid = (await admin.get("/api/auth/me")).json()["id"]
    auth._session_cache.clear()
    started = asyncio.Event()
    real_get = database.AsyncSession.get
    first = True

    async def slow_get(self, model, ident, *a, **kw):
        nonlocal first
        if model is auth.UserSession and first:
            first = False
            started.set()
            await asyncio.sleep(30)  # the leader hangs here until it is cancelled
        return await real_get(self, model, ident, *a, **kw)

    monkeypatch.setattr(database.AsyncSession, "get", slow_get)
    async with database.SessionLocal() as db:
        leader = asyncio.ensure_future(auth.session_state(sid, uid, db))
        await started.wait()
        waiters = [asyncio.ensure_future(auth.session_state(sid, uid, db)) for _ in range(3)]
        await asyncio.sleep(0.05)
        leader.cancel()
        results = await asyncio.wait_for(asyncio.gather(*waiters), timeout=10)
    assert all(r[0] is True for r in results)
    assert leader.cancelled() or leader.done()
    assert sid not in auth._session_inflight


async def test_burst_from_an_expired_guest_is_fast_and_cleans_up_once(admin, make_user, monkeypatch):
    """The expiry clean-up has its own DB session: awaiting it while holding a pooled connection exhausted the pool,
    and every request of the burst re-ran it."""
    from datetime import datetime, timedelta, timezone

    from backend import modes
    from backend.models import User
    from backend.models_modes import UserMode

    bob = await make_user("bob")
    b = (await bob.get("/api/auth/me")).json()["id"]
    soon = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    r = await admin.put(f"/api/admin/users/{b}/mode", json={"mode": "guest", "expires_at": soon})
    assert r.status_code == 200
    async with database.SessionLocal() as db:
        (await db.get(UserMode, b)).expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        await db.commit()
    runs = 0
    real = modes._finish_expiry

    async def counting(user_id):
        nonlocal runs
        runs += 1
        await asyncio.sleep(0.3)  # a slow clean-up: waiting for it while holding a connection would starve the pool
        return await real(user_id)

    monkeypatch.setattr(modes, "_finish_expiry", counting)
    url = str(database.engine.url)
    old_engine, old_maker = database.engine, database.SessionLocal
    small = create_async_engine(url, pool_size=2, max_overflow=0, pool_timeout=3)
    database.engine, database.SessionLocal = small, async_sessionmaker(small, expire_on_commit=False)
    try:
        rs = await asyncio.wait_for(asyncio.gather(*(bob.get("/api/profiles") for _ in range(20))), timeout=20)
        assert [r.status_code for r in rs] == [401] * 20
        for _ in range(100):
            if not modes._expiring:
                break
            await asyncio.sleep(0.1)
        assert runs == 1
        async with database.SessionLocal() as db:
            assert (await db.get(UserMode, b)).cleaned is True
            assert (await db.get(User, b)).is_disabled is True
    finally:
        await small.dispose()
        database.engine, database.SessionLocal = old_engine, old_maker
