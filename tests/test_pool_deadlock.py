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
