"""Call history: UserEvent handling and per-user API isolation."""

from urllib.parse import quote

from sqlalchemy import func, select

from backend import database
from backend.api.history import MAX_PER_USER, disposition_for, handle_event
from backend.models import CallRecord, SipProfile

from .conftest import PROFILE, _client


async def make_profile(client) -> int:
    r = await client.post("/api/profiles", json=PROFILE)
    assert r.status_code in (200, 201), r.text
    return r.json()["id"]


def start(pid, uid, direction, number="200", name=""):
    return {
        "Event": "UserEvent", "UserEvent": "DialDeckCallStart", "Profile": str(pid), "Uniqueid": uid,
        "Direction": direction, "Number": quote(number), "Name": quote(name),
    }  # fmt: skip


def end(pid, uid, direction, status, answered="0", cause="16", number="", name=""):
    return {
        "Event": "UserEvent", "UserEvent": "DialDeckCallEnd", "Profile": str(pid), "Uniqueid": uid,
        "Direction": direction, "Status": status, "Answered": answered, "Cause": cause,
        "Number": quote(number), "Name": quote(name),
    }  # fmt: skip


def test_disposition_mapping():
    assert disposition_for("out", "ANSWER", 5, 16) == "answered"
    assert disposition_for("in", "NOANSWER", 0, 19) == "missed"
    assert disposition_for("in", "CANCEL", 0, 16) == "missed"
    assert disposition_for("in", "CANCEL", 0, 26) == "answered_elsewhere"
    assert disposition_for("in", "", 0, None) == "missed"  # offline wait timed out
    assert disposition_for("out", "CANCEL", 0, 16) == "cancelled"
    assert disposition_for("out", "NOANSWER", 0, 19) == "cancelled"
    assert disposition_for("out", "BUSY", 0, 17) == "busy"
    assert disposition_for("out", "CONGESTION", 0, 34) == "failed"
    assert disposition_for("in", "CHANUNAVAIL", 0, 20) == "failed"
    assert disposition_for("out", "", 0, 21) == "failed"


async def test_events_create_and_finish_rows(admin):
    pid = await make_profile(admin)
    await handle_event(start(pid, "1.1", "in", "+1 555,0100", "Bob, Jr"))
    await handle_event(start(pid, "2.1", "out", "300"))
    r = (await admin.get("/api/history")).json()
    assert len(r) == 2 and all(x["disposition"] is None for x in r)

    await handle_event(end(pid, "1.1", "in", "NOANSWER", cause="19"))
    await handle_event(end(pid, "2.1", "out", "ANSWER", answered="42", number="300"))
    r = {x["remote_number"]: x for x in (await admin.get("/api/history")).json()}
    assert r["+1 555,0100"]["disposition"] == "missed" and r["+1 555,0100"]["remote_name"] == "Bob, Jr"
    assert r["+1 555,0100"]["profile_label"] == PROFILE["label"]
    assert r["300"]["disposition"] == "answered" and r["300"]["seconds"] == 42

    assert (await admin.get("/api/history/unseen", params={"since": 0})).json() == {"missed": 1}
    assert (await admin.get("/api/history/unseen", params={"since": 4_000_000_000_000})).json() == {"missed": 0}


async def test_end_without_start_still_records(admin):
    pid = await make_profile(admin)
    await handle_event(end(pid, "9.9", "in", "NOANSWER", number="777"))
    r = (await admin.get("/api/history")).json()
    assert len(r) == 1 and r[0]["disposition"] == "missed" and r[0]["remote_number"] == "777"


async def test_unknown_profile_and_events_ignored(admin):
    pid = await make_profile(admin)
    await handle_event(start(pid + 99, "5.5", "in"))
    await handle_event({"UserEvent": "DialDeckIncomingOffline", "Profile": str(pid)})
    await handle_event(start(pid, "6.6", "sideways"))
    assert (await admin.get("/api/history")).json() == []


async def test_history_is_private_to_each_user(admin, make_user):
    bob = await make_user("bob")
    apid, bpid = await make_profile(admin), await make_profile(bob)
    await handle_event(start(apid, "a.1", "out", "111"))
    await handle_event(start(bpid, "b.1", "out", "222"))
    alice_rows = (await admin.get("/api/history")).json()
    bob_rows = (await bob.get("/api/history")).json()
    assert [x["remote_number"] for x in alice_rows] == ["111"]
    assert [x["remote_number"] for x in bob_rows] == ["222"]

    assert (await bob.delete(f"/api/history/{alice_rows[0]['id']}")).status_code == 404
    assert len((await admin.get("/api/history")).json()) == 1
    assert (await bob.delete("/api/history")).status_code == 204  # clears only Bob's
    assert (await bob.get("/api/history")).json() == []
    assert len((await admin.get("/api/history")).json()) == 1
    assert (await admin.delete(f"/api/history/{alice_rows[0]['id']}")).status_code == 204
    assert (await admin.get("/api/history")).json() == []


async def test_history_requires_login(app):
    c = await _client(app)
    assert (await c.get("/api/history")).status_code == 401
    await c.aclose()


async def test_history_pruned_per_user(admin):
    pid = await make_profile(admin)
    async with database.SessionLocal() as db:
        owner = await db.scalar(select(SipProfile.owner_id).where(SipProfile.id == pid))
        db.add_all(
            CallRecord(owner_id=owner, profile_id=pid, uniqueid=f"x{i}", direction="out") for i in range(MAX_PER_USER)
        )
        await db.commit()
    await handle_event(start(pid, "new.1", "out", "999"))
    async with database.SessionLocal() as db:
        assert await db.scalar(select(func.count()).select_from(CallRecord)) == MAX_PER_USER
        assert await db.scalar(select(CallRecord.id).where(CallRecord.uniqueid == "new.1"))


async def test_start_end_back_to_back_make_one_row(admin):
    import asyncio

    pid = await make_profile(admin)
    await asyncio.gather(
        handle_event(start(pid, "9.1", "out", "300")),
        handle_event(end(pid, "9.1", "out", "CHANUNAVAIL", cause="34")),
    )
    r = (await admin.get("/api/history")).json()
    assert len(r) == 1 and r[0]["disposition"] == "failed"


async def test_manager_queue_processes_events_in_order(admin):
    import asyncio

    from backend.asterisk.manager import AsteriskManager

    pid = await make_profile(admin)
    mgr = AsteriskManager()
    mgr.on_event = handle_event
    consumer = asyncio.create_task(mgr._consume_events())
    for ev in (start(pid, "8.1", "out", "300"), end(pid, "8.1", "out", "NOANSWER", cause="19")):
        mgr._event_queue.put_nowait(ev)
    await asyncio.wait_for(_drain(mgr), 5)
    consumer.cancel()
    r = (await admin.get("/api/history")).json()
    assert len(r) == 1 and r[0]["disposition"] == "cancelled"


async def _drain(mgr):
    import asyncio

    while not mgr._event_queue.empty():
        await asyncio.sleep(0.01)
    await asyncio.sleep(0.2)


def test_inbound_busy_is_missed():
    assert disposition_for("in", "BUSY", 0, 17) == "missed"
    assert disposition_for("out", "BUSY", 0, 17) == "busy"


async def test_deleted_user_history_is_not_inherited(admin, make_user):
    alice = await make_user("alice")
    pid = await make_profile(alice)
    await handle_event(start(pid, "7.1", "in", "555"))
    assert len((await alice.get("/api/history")).json()) == 1
    uid = next(u["id"] for u in (await admin.get("/api/users")).json() if u["username"] == "alice")
    assert (await admin.delete(f"/api/users/{uid}")).status_code == 204
    async with database.SessionLocal() as db:
        assert await db.scalar(select(func.count()).select_from(CallRecord)) == 0
    # SQLite reuses the max id: the next user gets the same id and must see nothing
    bob = await make_user("bob")
    new_id = next(u["id"] for u in (await admin.get("/api/users")).json() if u["username"] == "bob")
    assert new_id == uid
    assert (await bob.get("/api/history")).json() == []


async def test_stale_open_calls_are_closed_on_startup(admin):
    from datetime import timedelta

    from backend.api.history import close_stale
    from backend.models import now

    pid = await make_profile(admin)
    await handle_event(start(pid, "6.1", "in", "1"))
    await handle_event(start(pid, "6.2", "out", "2"))
    await handle_event(start(pid, "6.3", "out", "3"))
    async with database.SessionLocal() as db:
        for r in (await db.scalars(select(CallRecord))).all():
            if r.uniqueid != "6.3":
                r.started_at = now() - timedelta(hours=4)
        await db.commit()
    assert await close_stale() == 2
    by = {x["remote_number"]: x["disposition"] for x in (await admin.get("/api/history")).json()}
    assert by == {"1": "missed", "2": "failed", "3": None}


async def test_clear_history_before_keeps_newer_and_other_users(admin, make_user):
    import asyncio

    other = await make_user("clr")
    pid, opid = await make_profile(admin), await make_profile(other)
    await handle_event(start(pid, "c.1", "out", "111"))
    await handle_event(start(opid, "c.9", "out", "999"))
    await asyncio.sleep(0.01)
    newest_visible = (await admin.get("/api/history")).json()[0]["started_at"]
    await asyncio.sleep(0.01)
    await handle_event(start(pid, "c.2", "out", "222"))  # arrived after the list was loaded
    assert (await admin.delete("/api/history", params={"before": newest_visible})).status_code == 204
    assert [x["remote_number"] for x in (await admin.get("/api/history")).json()] == ["222"]
    assert len((await other.get("/api/history")).json()) == 1
    assert (await admin.delete("/api/history")).status_code == 204  # no param: everything of mine
    assert (await admin.get("/api/history")).json() == []
