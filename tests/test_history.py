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
