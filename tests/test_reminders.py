"""Call-back reminders (I2 #40): CRUD, per-user isolation, the pending cap and the send-once loop."""

from datetime import datetime, timedelta, timezone

import asyncio

import pytest
from sqlalchemy import select

from backend import database, push
from backend.api import reminders
from backend.models import PushSubscription
from backend.models_reminders import MAX_PENDING, Reminder


@pytest.fixture(autouse=True)
def mounted(app):
    # main.py includes this router once the integrator wires it in; tests mount it themselves if it is not there yet
    if not any(getattr(r, "path", "").startswith("/api/reminders") for r in app.routes):
        app.include_router(reminders.router)
    yield


@pytest.fixture
def sent(monkeypatch):
    out = []

    async def fake(user_id, message, ttl=30, exclude_session=None):
        out.append((user_id, message))
        return 1

    monkeypatch.setattr(push, "send_to_user", fake)
    return out


async def test_crud_and_validation(admin):
    r = await admin.post("/api/reminders", json={"number": "+1 555", "minutes": 10})
    assert r.status_code == 422
    r = await admin.post("/api/reminders", json={"number": "1002", "minutes": 0})
    assert r.status_code == 422
    r = await admin.post("/api/reminders", json={"number": "1002", "name": "Bob", "minutes": 30})
    assert r.status_code == 201
    rid = r.json()["id"]
    rows = (await admin.get("/api/reminders")).json()
    assert [(x["id"], x["number"], x["name"]) for x in rows] == [(rid, "1002", "Bob")]
    assert (await admin.delete(f"/api/reminders/{rid}")).status_code == 204
    assert (await admin.get("/api/reminders")).json() == []


async def test_other_users_ids_are_404(admin, make_user):
    carol = await make_user("carol")
    rid = (await admin.post("/api/reminders", json={"number": "1002"})).json()["id"]
    assert (await carol.get("/api/reminders")).json() == []
    assert (await carol.delete(f"/api/reminders/{rid}")).status_code == 404
    assert len((await admin.get("/api/reminders")).json()) == 1


async def test_cap_of_20_pending(admin):
    for i in range(MAX_PENDING):
        assert (await admin.post("/api/reminders", json={"number": f"10{i}"})).status_code == 201
    assert (await admin.post("/api/reminders", json={"number": "999"})).status_code == 409


async def _subscribe(admin):
    uid = next(u["id"] for u in (await admin.get("/api/users")).json() if u["username"] == "admin")
    async with database.SessionLocal() as db:
        db.add(PushSubscription(user_id=uid, endpoint="https://push.example/1", p256dh="k", auth="a"))
        await db.commit()


async def test_loop_sends_once_and_only_when_due(admin, sent):
    await _subscribe(admin)
    await admin.post("/api/reminders", json={"number": "1002", "name": "Bob", "minutes": 10})
    await admin.post("/api/reminders", json={"number": "+4420#", "minutes": 60})
    now = datetime.now(timezone.utc)
    assert await reminders.send_due(now) == 0
    assert await reminders.send_due(now + timedelta(minutes=11)) == 1
    assert await reminders.send_due(now + timedelta(minutes=12)) == 0  # not twice
    assert len(sent) == 1
    uid, msg = sent[0]
    assert msg["type"] == "reminder" and msg["url"] == "?dial=1002" and "Bob" in msg["title"]
    # sent reminders no longer count as pending
    assert len((await admin.get("/api/reminders")).json()) == 1
    assert await reminders.send_due(now + timedelta(hours=2)) == 1
    assert sent[1][1]["url"] == "?dial=%2B4420%23"
    async with database.SessionLocal() as db:
        assert all(r.sent_at is not None for r in await db.scalars(select(Reminder)))


async def test_cap_holds_under_parallel_requests(admin):
    rs = await asyncio.gather(
        *[admin.post("/api/reminders", json={"number": f"10{i}"}) for i in range(MAX_PENDING + 8)]
    )
    assert sorted(r.status_code for r in rs).count(201) == MAX_PENDING
    assert len((await admin.get("/api/reminders")).json()) == MAX_PENDING


async def test_no_subscription_keeps_the_reminder_visible(admin, sent):
    await admin.post("/api/reminders", json={"number": "1002", "minutes": 10})
    async with database.SessionLocal() as db:  # it became due a while ago
        for r in await db.scalars(select(Reminder)):
            r.due_at = datetime.now(timezone.utc) - timedelta(minutes=5)
        await db.commit()
    later = datetime.now(timezone.utc)
    assert await reminders.send_due(later) == 0 and sent == []
    rows = (await admin.get("/api/reminders")).json()
    assert len(rows) == 1 and rows[0]["undelivered"] is True
    await _subscribe(admin)  # a device subscribes: the next run delivers it
    assert await reminders.send_due(later) == 1 and len(sent) == 1
    assert (await admin.get("/api/reminders")).json() == []


async def test_old_rows_are_deleted(admin, sent):
    await _subscribe(admin)
    await admin.post("/api/reminders", json={"number": "1002", "minutes": 1})
    now = datetime.now(timezone.utc)
    assert await reminders.send_due(now + timedelta(minutes=2)) == 1
    await reminders.send_due(now + timedelta(days=reminders.KEEP_DAYS - 1))
    async with database.SessionLocal() as db:
        assert len((await db.scalars(select(Reminder))).all()) == 1
    await reminders.send_due(now + timedelta(days=reminders.KEEP_DAYS + 1))
    async with database.SessionLocal() as db:
        assert (await db.scalars(select(Reminder))).all() == []
