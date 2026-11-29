"""J3: history annotations, CSV export, retention, digest batching, stats, prefs."""

import csv
import io
import time
from datetime import timedelta

import pytest
from sqlalchemy import select

from backend import database, historyjobs
from backend.api import history
from backend.models import CallRecord, HistoryPrefs, SipProfile, now

from .conftest import PROFILE
from .test_history import end, make_profile, start


@pytest.fixture(autouse=True)
def _prefs_route(app):
    # main.py mounts prefs_router at integration time; mount it here too (once) so the endpoints can be tested
    if not any(getattr(r, "path", "") == "/api/me/history-prefs" for r in app.routes):
        n = len(app.router.routes)
        app.include_router(history.prefs_router)
        # the SPA fallback is registered last in main.py: put the new routes ahead of it
        app.router.routes[:] = app.router.routes[n:] + app.router.routes[:n]
    history._pending.clear()


def ms(dt):
    return int(dt.timestamp() * 1000)


async def call(client, pid, uid, number="+1 555 0100", direction="out", answered="30"):
    await history.handle_event(start(pid, uid, direction, number))
    await history.handle_event(end(pid, uid, direction, "ANSWER", answered=answered, number=number))
    return (await client.get("/api/history?limit=1")).json()[0]


async def test_annotate_matches_own_row_within_window(admin):
    pid = await make_profile(admin)
    row = await call(admin, pid, "1.1", "+1 (555) 0100")
    r = await admin.post(
        "/api/history/annotate",
        json={
            "profile_id": pid, "direction": "out", "number": "5550100", "started_at_ms": row["started_at"] + 9000,
            "note": "booked", "rating": 4, "quality": {"mos": 4.2, "rtt_ms": 40, "jitter_ms": 3, "loss_pct": 0.5},
        },
    )  # fmt: skip
    assert r.status_code == 200 and r.json() == {"id": row["id"], "pending": False}
    got = (await admin.get("/api/history?limit=1")).json()[0]
    assert got["note"] == "booked" and got["rating"] == 4 and got["mos"] == 4.2
    assert got["quality"]["rtt_ms"] == 40 and got["quality"]["loss_pct"] == 0.5


async def test_annotate_outside_window_or_wrong_direction_goes_pending(admin):
    pid = await make_profile(admin)
    row = await call(admin, pid, "1.1", "300")
    for extra in ({"started_at_ms": row["started_at"] + 16_000}, {"direction": "in"}):
        body = {"profile_id": pid, "direction": "out", "number": "300", "started_at_ms": row["started_at"], "note": "x"}
        r = await admin.post("/api/history/annotate", json=body | extra)
        assert r.json() == {"id": None, "pending": True}
    assert (await admin.get("/api/history?limit=1")).json()[0]["note"] == ""


async def test_annotate_wrong_user_cannot_match(admin, make_user):
    pid = await make_profile(admin)
    row = await call(admin, pid, "1.1", "300")
    bob = await make_user("bob")
    body = {"profile_id": pid, "direction": "out", "number": "300", "started_at_ms": row["started_at"], "note": "mine"}
    assert (await bob.post("/api/history/annotate", json=body)).status_code == 404  # not his line
    bpid = await make_profile(bob)
    r = await bob.post("/api/history/annotate", json=body | {"profile_id": bpid})
    assert r.json()["pending"] is True  # his own line has no such row: it never touches Alice's
    assert (await admin.get("/api/history?limit=1")).json()[0]["note"] == ""
    # ...and a pending annotation of Bob's is not applied to a row of the admin's
    await history.handle_event(start(pid, "2.1", "out", "300"))
    await history.handle_event(end(pid, "2.1", "out", "ANSWER", answered="5", number="300"))
    assert all(x["note"] == "" for x in (await admin.get("/api/history")).json())


async def test_pending_annotation_applies_when_row_closes_and_expires(admin):
    pid = await make_profile(admin)
    t0 = ms(now())
    body = {"profile_id": pid, "direction": "out", "number": "777", "started_at_ms": t0, "note": "early", "rating": 5}
    assert (await admin.post("/api/history/annotate", json=body)).json()["pending"] is True
    await history.handle_event(start(pid, "9.1", "out", "777"))
    assert (await admin.get("/api/history")).json()[0]["note"] == ""  # still open
    await history.handle_event(end(pid, "9.1", "out", "ANSWER", answered="5", number="777"))
    row = (await admin.get("/api/history")).json()[0]
    assert row["note"] == "early" and row["rating"] == 5
    assert history._pending == []

    # TTL: an expired one is dropped
    await admin.post("/api/history/annotate", json=body | {"number": "888"})
    history._pending[0].expires = time.monotonic() - 1
    await history.handle_event(start(pid, "9.2", "out", "888"))
    await history.handle_event(end(pid, "9.2", "out", "ANSWER", answered="5", number="888"))
    assert (await admin.get("/api/history")).json()[0]["note"] == ""


async def test_annotate_validates(admin):
    pid = await make_profile(admin)
    base = {"profile_id": pid, "direction": "out", "number": "1", "started_at_ms": 1}
    assert (await admin.post("/api/history/annotate", json=base | {"rating": 9})).status_code == 422
    assert (await admin.post("/api/history/annotate", json=base | {"note": "x" * 1001})).status_code == 422
    assert (await admin.post("/api/history/annotate", json=base | {"direction": "up"})).status_code == 422


async def test_patch_tags_followup_pin_and_isolation(admin, make_user):
    pid = await make_profile(admin)
    row = await call(admin, pid, "1.1")
    r = await admin.patch(
        f"/api/history/{row['id']}",
        json={"note": "n", "rating": 3, "tags": ["Work", "work", "vip "], "follow_up": True, "pinned": True},
    )
    j = r.json()
    assert r.status_code == 200 and j["tags"] == ["Work", "vip"] and j["follow_up"] and j["pinned"] and j["rating"] == 3
    assert (await admin.patch(f"/api/history/{row['id']}", json={"rating": None})).json()["rating"] is None
    assert (await admin.patch(f"/api/history/{row['id']}", json={"tags": ["a,b"]})).status_code == 422
    assert (await admin.patch(f"/api/history/{row['id']}", json={"tags": list("abcdef")})).status_code == 422
    assert (await admin.patch(f"/api/history/{row['id']}", json={"tags": ["x" * 25]})).status_code == 422
    bob = await make_user("bob")
    assert (await bob.patch(f"/api/history/{row['id']}", json={"note": "hax"})).status_code == 404
    assert (await admin.get("/api/history?limit=1")).json()[0]["note"] == "n"


async def test_filters_and_cursor_paging(admin):
    pid = await make_profile(admin)
    rows = []
    for i in range(5):
        rows.append(await call(admin, pid, f"{i}.1", "+1 555 0100" if i % 2 else "200"))
    await admin.patch(f"/api/history/{rows[1]['id']}", json={"tags": ["work"], "follow_up": True})
    assert len((await admin.get("/api/history?number=5550100")).json()) == 2
    assert len((await admin.get("/api/history?number=200")).json()) == 3
    assert [x["id"] for x in (await admin.get("/api/history?tag=WORK")).json()] == [rows[1]["id"]]
    assert [x["id"] for x in (await admin.get("/api/history?follow_up=true")).json()] == [rows[1]["id"]]
    seen, cursor = [], ""
    while True:
        page = (await admin.get(f"/api/history?limit=2{cursor}")).json()
        if not page:
            break
        seen += [x["id"] for x in page]
        cursor = f"&before={page[-1]['started_at']}&before_id={page[-1]['id']}"
    assert seen == sorted((r["id"] for r in rows), reverse=True)


async def test_bulk_actions_own_rows_only(admin, make_user):
    pid = await make_profile(admin)
    a, b = await call(admin, pid, "1.1"), await call(admin, pid, "2.1")
    bob = await make_user("bob")
    bpid = await make_profile(bob)
    theirs = await call(bob, bpid, "3.1")
    r = await admin.post(
        "/api/history/bulk", json={"ids": [a["id"], b["id"], theirs["id"]], "action": "tag", "tag": "t1"}
    )
    assert r.json()["count"] == 2
    assert all(x["tags"] == ["t1"] for x in (await admin.get("/api/history")).json())
    assert (await bob.get("/api/history")).json()[0]["tags"] == []
    await admin.post("/api/history/bulk", json={"ids": [a["id"]], "action": "untag", "tag": "T1"})
    assert {x["id"]: x["tags"] for x in (await admin.get("/api/history")).json()}[a["id"]] == []
    r = await admin.post("/api/history/bulk", json={"ids": [a["id"], b["id"]], "action": "seen"})
    assert r.json()["seen_until"] == max(a["started_at"], b["started_at"])
    await admin.post("/api/history/bulk", json={"ids": [a["id"], theirs["id"]], "action": "delete"})
    assert [x["id"] for x in (await admin.get("/api/history")).json()] == [b["id"]]
    assert len((await bob.get("/api/history")).json()) == 1
    assert (
        await admin.post("/api/history/bulk", json={"ids": list(range(501)), "action": "delete"})
    ).status_code == 422
    assert (await admin.post("/api/history/bulk", json={"ids": [1], "action": "tag"})).status_code == 422


def test_csv_cell_neutralises_formulas():
    for bad in ("=1+1", "+15550100", "-2", "@SUM(A1)", "\tx", "\rx"):
        assert history.csv_cell(bad) == "'" + bad
    assert history.csv_cell("Bob") == "Bob" and history.csv_cell(5) == 5 and history.csv_cell("") == ""


async def test_export_csv_is_safe_quoted_streamed_and_own_only(admin, make_user):
    pid = await make_profile(admin)
    await history.handle_event(start(pid, "1.1", "in", "=HYPERLINK(1)", '@evil, "q"'))
    await history.handle_event(end(pid, "1.1", "in", "NOANSWER", cause="19"))
    for i in range(450):  # more than one streamed chunk
        await history.handle_event(start(pid, f"b{i}.1", "out", "300"))
    row = (await admin.get("/api/history?limit=1")).json()[0]
    await admin.patch(f"/api/history/{row['id']}", json={"note": "-cmd|' /C calc'!A0\nline2"})
    bob = await make_user("bob")
    bpid = await make_profile(bob)
    await history.handle_event(start(bpid, "z.1", "out", "BOBSECRET"))
    r = await admin.get("/api/history/export.csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert "attachment" in r.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(r.text)))
    assert rows[0][:3] == ["started_at", "direction", "number"] and len(rows) == 1 + 451
    assert "BOBSECRET" not in r.text
    hit = next(x for x in rows if x[2] == "'=HYPERLINK(1)")
    assert hit[3] == '\'@evil, "q"'
    assert any(x[7] == "'-cmd|' /C calc'!A0\nline2" for x in rows)
    assert (await bob.get("/api/history/export.csv?from=0&to=1")).text.count("\n") == 1  # header only
    assert (await admin.get("/api/history/export.csv?from=-1")).status_code == 422


async def test_retention_deletes_only_own_old_unpinned_rows(admin, make_user):
    pid = await make_profile(admin)
    bob = await make_user("bob")
    bpid = await make_profile(bob)
    for p, uid in ((pid, "a"), (bpid, "b")):
        for i in range(3):
            await history.handle_event(start(p, f"{uid}{i}", "out", f"n{i}"))
    async with database.SessionLocal() as db:
        admin_id = await db.scalar(select(SipProfile.owner_id).where(SipProfile.id == pid))
        for r in (await db.scalars(select(CallRecord))).all():
            r.started_at = now() - timedelta(days={"0": 1, "1": 40, "2": 400}[r.uniqueid[1]])
            if r.owner_id == admin_id and r.uniqueid == "a2":
                r.pinned = True
        await db.commit()
    assert (await admin.put("/api/me/history-prefs", json={"retention_days": 7, "digest": False})).status_code == 422
    r = await admin.put("/api/me/history-prefs", json={"retention_days": 30, "digest": True})
    assert r.json() == {"retention_days": 30, "digest": True}
    assert (await admin.get("/api/me/history-prefs")).json() == {"retention_days": 30, "digest": True}
    assert (await bob.get("/api/me/history-prefs")).json() == {"retention_days": 0, "digest": False}
    assert await historyjobs.run_retention() == 1  # admin's 40-day row only; the 400-day one is pinned
    async with database.SessionLocal() as db:
        left = {(r.owner_id, r.uniqueid) for r in (await db.scalars(select(CallRecord))).all()}
        assert await db.get(HistoryPrefs, admin_id) is not None
    assert left == {(admin_id, "a0"), (admin_id, "a2")} | {(o, u) for o, u in left if u.startswith("b")}
    assert sum(1 for _, u in left if u.startswith("b")) == 3  # Bob has no retention: all kept


async def test_clear_and_prune_keep_pinned_rows(admin):
    from backend.api.history import MAX_PER_USER

    pid = await make_profile(admin)
    async with database.SessionLocal() as db:
        owner = await db.scalar(select(SipProfile.owner_id).where(SipProfile.id == pid))
        base = now() - timedelta(days=2)
        db.add(
            CallRecord(
                owner_id=owner, profile_id=pid, uniqueid="old-pinned", direction="out", started_at=base, pinned=True
            )
        )
        db.add_all(
            CallRecord(
                owner_id=owner,
                profile_id=pid,
                uniqueid=f"x{i}",
                direction="out",
                started_at=base + timedelta(seconds=i + 1),
            )
            for i in range(MAX_PER_USER)
        )
        await db.commit()
    await history.handle_event(start(pid, "fresh", "out", "999"))  # pushes the oldest (the pinned one) past the cap
    async with database.SessionLocal() as db:
        assert await db.scalar(select(CallRecord.id).where(CallRecord.uniqueid == "old-pinned"))
    assert (await admin.delete("/api/history")).status_code == 204
    async with database.SessionLocal() as db:
        left = (await db.scalars(select(CallRecord.uniqueid))).all()
    assert left == ["old-pinned"]


async def test_digest_batches_missed_calls(admin, monkeypatch):
    from backend import push

    sent = []

    async def fake_send(uid, msg, ttl=30, exclude_session=None):
        sent.append((uid, msg))
        return 1

    monkeypatch.setattr(push, "send_to_user", fake_send)
    monkeypatch.setattr(historyjobs, "DIGEST_QUIET", 0.05)
    pid = await make_profile(admin)
    await admin.put("/api/me/history-prefs", json={"retention_days": 0, "digest": True})

    async def missed(uid, num, name):
        push.offline_waits[uid] = push.OfflineWait(pid, "PJSIP/x", num, name)
        await push.handle_event(
            {"Event": "UserEvent", "UserEvent": "DialDeckCallEnd", "Uniqueid": uid, "Status": "NOANSWER", "Cause": "19"}
        )

    import asyncio

    await missed("m1", "100", "Alice")
    await missed("m2", "200", "Bob")
    await missed("m3", "300", "Cy")
    await missed("m4", "400", "Di")
    assert sent == []  # held back
    await asyncio.sleep(0.3)
    assert len(sent) == 1
    msg = sent[0][1]
    assert msg["type"] == "missed" and msg["count"] == 4 and msg["summary"] == "4 missed calls (Alice, Bob, Cy…)"

    await missed("m5", "500", "Eve")  # a lone one goes out as a normal missed push
    await asyncio.sleep(0.3)
    assert len(sent) == 2 and sent[1][1]["caller"] == "Eve" and "count" not in sent[1][1]


async def test_no_digest_pref_pushes_immediately(admin, monkeypatch):
    from backend import push

    sent = []

    async def fake_send(uid, msg, ttl=30, exclude_session=None):
        sent.append(msg)
        return 1

    monkeypatch.setattr(push, "send_to_user", fake_send)
    pid = await make_profile(admin)
    push.offline_waits["q1"] = push.OfflineWait(pid, "PJSIP/x", "100", "Alice")
    await push.handle_event(
        {"Event": "UserEvent", "UserEvent": "DialDeckCallEnd", "Uniqueid": "q1", "Status": "NOANSWER", "Cause": "19"}
    )
    assert sent and sent[0]["type"] == "missed" and "summary" not in sent[0]


async def test_stats_per_week_per_line(admin, make_user):
    pid = await make_profile(admin)
    await history.handle_event(start(pid, "s1", "out", "1"))
    await history.handle_event(end(pid, "s1", "out", "ANSWER", answered="120", number="1"))
    await history.handle_event(start(pid, "s2", "in", "2"))
    await history.handle_event(end(pid, "s2", "in", "NOANSWER", cause="19"))
    await history.handle_event(start(pid, "s3", "out", "3"))
    await history.handle_event(end(pid, "s3", "out", "ANSWER", answered="60", number="3"))
    async with database.SessionLocal() as db:
        r = await db.scalar(select(CallRecord).where(CallRecord.uniqueid == "s3"))
        r.started_at = now() - timedelta(weeks=2)
        r.answered_at = r.started_at
        r.ended_at = r.started_at + timedelta(seconds=60)
        old = CallRecord(
            owner_id=r.owner_id, profile_id=pid, uniqueid="s4", direction="out", started_at=now() - timedelta(weeks=20)
        )
        db.add(old)
        await db.commit()
    s = (await admin.get("/api/history/stats?weeks=4")).json()
    assert len(s["weeks"]) == 4 and len(s["lines"]) == 1
    line = s["lines"][0]
    assert line["label"] == PROFILE["label"] and sum(line["calls"]) == 3  # the 20-week-old row is out of range
    assert line["calls"][-1] == 2 and line["missed"][-1] == 1 and line["minutes"][-1] == 2.0
    assert line["calls"][-3] == 1 and line["minutes"][-3] == 1.0
    assert s["totals"]["calls"] == line["calls"]
    bob = await make_user("bob")
    assert (await bob.get("/api/history/stats")).json()["lines"] == []
    assert (await admin.get("/api/history/stats?weeks=0")).status_code == 422
