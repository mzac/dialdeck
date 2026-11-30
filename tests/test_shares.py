"""Shared lines (P2): an admin lets another user use a line. Members get the same pN-web leg, see label/colour/
registration only, and everyone else still gets 404."""

import asyncio
import re
from pathlib import Path

import pytest

from sqlalchemy import delete, select

from backend import database, push
from backend.api import phone
from backend.api.history import handle_event
from backend.asterisk.render import render_profiles
from backend.models import CallRecord, SipProfile
from backend.models_shares import ProfileShare
from backend.profiles import active_confs

from .conftest import PROFILE
from .test_history import end, start
from .test_security_auth import FakeWS, _run, cookie_of, fake_asterisk, register  # noqa: F401  (fixture)

ADMIN_PW = "admin-pass-1"


@pytest.fixture(autouse=True)
def mounted(app):
    """Until main.py includes the shares router (integration step), mount it here."""
    from backend.api import shares

    if not any(getattr(r, "path", "").startswith("/api/shares") for r in app.routes):
        app.include_router(shares.router)
        app.router.routes.insert(0, app.router.routes.pop())
    yield


async def uid_of(admin, name: str) -> int:
    return next(u["id"] for u in (await admin.get("/api/users")).json() if u["username"] == name)


async def share(admin, pid: int, uid: int, **kw):
    return await admin.post("/api/shares", json={"profile_id": pid, "user_id": uid, "admin_password": ADMIN_PW, **kw})


async def unshare(admin, pid: int, uid: int, password: str | None = ADMIN_PW):
    return await admin.post(f"/api/shares/{pid}/{uid}/revoke", json={"admin_password": password} if password else {})


async def setup(admin, make_user):
    """alice owns a line, carol is a member, bob is nobody."""
    alice, carol, bob = await make_user("alice"), await make_user("carol"), await make_user("bob")
    pid = (await alice.post("/api/profiles", json=PROFILE)).json()["id"]
    r = await share(admin, pid, await uid_of(admin, "carol"))
    assert r.status_code == 201, r.text
    return alice, carol, bob, pid


# ---- who may share -----------------------------------------------------------------------------------------------


async def test_sharing_needs_admin_and_reauth(admin, make_user):
    alice, carol = await make_user("alice"), await make_user("carol")
    pid = (await alice.post("/api/profiles", json=PROFILE)).json()["id"]
    cid = await uid_of(admin, "carol")
    # a normal user (even the owner) cannot share or list shares
    assert (await alice.post("/api/shares", json={"profile_id": pid, "user_id": cid})).status_code == 403
    assert (await alice.get("/api/shares")).status_code == 403
    assert (await carol.post(f"/api/shares/{pid}/{cid}/revoke", json={})).status_code == 403
    # an admin needs their own password
    r = await admin.post("/api/shares", json={"profile_id": pid, "user_id": cid})
    assert r.status_code == 401 and r.json()["detail"] == "password_required"
    assert (await share(admin, pid, cid, admin_password="wrong-password")).status_code in (400, 401, 403)
    assert (await share(admin, pid, cid)).status_code == 201
    # unshare needs it too, and a failed attempt changes nothing
    assert (await unshare(admin, pid, cid, password=None)).status_code == 401
    assert (await unshare(admin, pid, cid, password="wrong-password")).status_code in (400, 401, 403)
    assert len((await admin.get("/api/shares")).json()) == 1
    assert (await unshare(admin, pid, cid)).status_code == 204


async def test_share_validation(admin, make_user):
    alice = await make_user("alice")
    pid = (await alice.post("/api/profiles", json=PROFILE)).json()["id"]
    aid, cid = await uid_of(admin, "alice"), None
    await make_user("carol")
    cid = await uid_of(admin, "carol")
    assert (await share(admin, pid, aid)).status_code == 400  # the owner already has it
    assert (await share(admin, pid, 9999)).status_code == 404
    assert (await share(admin, 9999, cid)).status_code == 404
    assert (await share(admin, pid, cid)).status_code == 201
    assert (await share(admin, pid, cid)).status_code == 409
    assert (await unshare(admin, pid, 9999)).status_code == 404


# ---- non-members: 404 everywhere ---------------------------------------------------------------------------------


async def test_non_member_gets_404_everywhere(admin, make_user):
    alice, carol, bob, pid = await setup(admin, make_user)
    p = f"/api/profiles/{pid}"
    assert pid not in [x["id"] for x in (await bob.get("/api/profiles")).json()]
    assert (await bob.get(p)).status_code == 404
    assert (await bob.put(p, json=PROFILE)).status_code == 404
    assert (await bob.delete(p)).status_code == 404
    assert (await bob.get(f"{p}/registration")).status_code == 404
    assert (await bob.get(f"{p}/webrtc")).status_code == 404
    assert (await bob.get(f"{p}/settings")).status_code == 404
    assert (await bob.put(f"{p}/settings", json={"color": "#3b82f6"})).status_code == 404
    annotate = {"profile_id": pid, "direction": "out", "number": "200", "started_at_ms": 1, "note": "x"}
    assert (await bob.post("/api/history/annotate", json=annotate)).status_code == 404
    assert (await bob.post("/api/push/decline", json={"profile": pid})).status_code == 404
    assert (await bob.post("/api/paging", json={"profile_id": pid, "label": "x", "target": "300"})).status_code == 404
    st = (await bob.get("/api/status")).json()["profiles"]
    assert pid not in [x["id"] for x in st]
    assert pid not in [x["profile_id"] for x in (await bob.get("/api/voicemail")).json()]
    # unrelated: carol is a member, not an admin
    assert (await carol.get("/api/shares")).status_code == 403


async def test_non_member_ws_is_refused_and_member_is_allowed(admin, make_user, fake_asterisk):
    alice, carol, bob, pid = await setup(admin, make_user)
    ws_bob, ws_carol = FakeWS(cookie_of(bob)), FakeWS(cookie_of(carol))
    tasks = [await _run(ws_bob), await _run(ws_carol)]
    await asyncio.sleep(0.2)
    ws_bob.push(register(f"p{pid}-web", "bobs"))
    ws_carol.push(register(f"p{pid}-web", "carols"))
    ws_carol.push(register("p999-web", "other"))  # a line that is not shared with carol
    await asyncio.sleep(0.4)
    assert any("403" in m and "bobs" in m for m in ws_bob.sent)
    assert not any("bobs" in m for m in fake_asterisk)
    assert any("carols" in m for m in fake_asterisk)  # the shared pN-web is open to the member...
    assert any("403" in m and "other" in m for m in ws_carol.sent)  # ...and nothing else is
    assert not any("other" in m for m in fake_asterisk)
    for ws in (ws_bob, ws_carol):
        await ws.close()
    await asyncio.gather(*tasks)


# ---- members: reduced view, no edits ----------------------------------------------------------------------------


async def test_member_sees_label_colour_registration_only(admin, make_user):
    alice, carol, bob, pid = await setup(admin, make_user)
    rows = (await carol.get("/api/profiles")).json()
    assert [r["id"] for r in rows] == [pid]
    r = rows[0]
    assert r["shared"] is True and r["label"] == PROFILE["label"] and r["color"]
    assert r["server_host"] == "" and r["username"] == "" and r["auth_username"] == "" and r["domain"] == ""
    assert r["has_password"] is False and r["codecs"] == [] and r["is_default"] is False and r["owner_id"] == 0
    text = (await carol.get("/api/profiles")).text + (await carol.get(f"/api/profiles/{pid}")).text
    assert PROFILE["server_host"] not in text and PROFILE["password"] not in text and PROFILE["username"] not in text
    assert (await carol.get(f"/api/profiles/{pid}/registration")).status_code == 200
    assert (await alice.get("/api/profiles")).json()[0]["shared"] is False  # the owner keeps the full view
    assert (await alice.get("/api/profiles")).json()[0]["server_host"] == PROFILE["server_host"]
    # the status page names no owner and no SRV target to a member
    st = [x for x in (await carol.get("/api/status")).json()["profiles"] if x["id"] == pid][0]
    assert st["owner"] == "" and st["shared"] is True and st["srv"] is None


async def test_member_cannot_edit_or_delete(admin, make_user):
    alice, carol, bob, pid = await setup(admin, make_user)
    p = f"/api/profiles/{pid}"
    assert (await carol.put(p, json={**PROFILE, "label": "Mine now"})).status_code == 404
    assert (await carol.delete(p)).status_code == 404
    assert (await carol.put(f"{p}/settings", json={"color": "#22c55e", "voicemail_number": "999"})).status_code == 404
    s = (await carol.get(f"{p}/settings")).json()
    assert s["voicemail_number"] == "" and s["alert_info"] == "off"  # none of the owner's settings
    assert (await alice.get(p)).json()["label"] == PROFILE["label"]
    # creating a line of their own still works and is separate
    mine = (await carol.post("/api/profiles", json={**PROFILE, "label": "Carol's"})).json()
    assert mine["is_default"] is True
    assert {x["id"]: x["shared"] for x in (await carol.get("/api/profiles")).json()} == {pid: True, mine["id"]: False}


async def test_member_gets_the_same_webrtc_leg_and_never_the_sip_password(admin, make_user):
    alice, carol, bob, pid = await setup(admin, make_user)
    a = (await alice.get(f"/api/profiles/{pid}/webrtc")).json()
    c = (await carol.get(f"/api/profiles/{pid}/webrtc")).json()
    assert c["username"] == a["username"] == f"p{pid}-web" and c["password"] == a["password"]
    assert PROFILE["password"] not in str(c) and PROFILE["username"] != c["display_name"]


async def test_member_may_use_the_shared_line_for_their_own_buttons_and_contacts(admin, make_user):
    alice, carol, bob, pid = await setup(admin, make_user)
    assert (
        await carol.post("/api/paging", json={"profile_id": pid, "label": "Hall", "target": "300"})
    ).status_code == 201
    r = await carol.post(
        "/api/contacts", json={"name": "Dan", "numbers": [{"number": "555"}], "preferred_profile_id": pid}
    )
    assert r.status_code in (200, 201), r.text


# ---- unshare -------------------------------------------------------------------------------------------------------


async def test_unshare_rotates_credentials_and_removes_the_line(admin, make_user):
    alice, carol, bob, pid = await setup(admin, make_user)
    cid = await uid_of(admin, "carol")
    before = (await alice.get(f"/api/profiles/{pid}/webrtc")).json()["password"]
    assert (await carol.get(f"/api/profiles/{pid}/webrtc")).json()["password"] == before
    assert (await unshare(admin, pid, cid)).status_code == 204
    after = (await alice.get(f"/api/profiles/{pid}/webrtc")).json()["password"]
    assert after != before  # every device is dropped; the owner re-fetches
    assert (await carol.get("/api/profiles")).json() == []
    assert (await carol.get(f"/api/profiles/{pid}/webrtc")).status_code == 404
    assert (await carol.get(f"/api/profiles/{pid}")).status_code == 404
    assert (await admin.get("/api/shares")).json() == []


async def test_unshare_closes_the_members_socket_at_once(admin, make_user, fake_asterisk):
    alice, carol, bob, pid = await setup(admin, make_user)
    ws = FakeWS(cookie_of(carol))
    task = await _run(ws)
    await asyncio.sleep(0.2)
    assert ws.accepted and ws.closed is None
    assert (await unshare(admin, pid, await uid_of(admin, "carol"))).status_code == 204
    await asyncio.wait_for(task, 3)
    assert ws.closed is not None
    # reconnecting: the line is gone, so frames naming it are refused
    ws2 = FakeWS(cookie_of(carol))
    task2 = await _run(ws2)
    await asyncio.sleep(0.2)
    ws2.push(register(f"p{pid}-web", "again"))
    await asyncio.sleep(0.3)
    assert any("403" in m for m in ws2.sent) and not any("again" in m for m in fake_asterisk)
    await ws2.close()
    await task2


async def test_revoked_share_drops_the_socket_within_the_revalidation_window(
    admin, make_user, fake_asterisk, monkeypatch
):
    """Even when the share vanishes behind the app's back (another worker), the open socket is dropped by the periodic
    recheck, and only the shared line is lost: the user's own lines stay usable on the reconnect."""
    monkeypatch.setattr(phone, "RECHECK_SECONDS", 0.2)
    alice, carol, bob, pid = await setup(admin, make_user)
    ws = FakeWS(cookie_of(carol))
    task = await _run(ws)
    await asyncio.sleep(0.1)
    assert ws.closed is None
    async with database.SessionLocal() as db:
        await db.execute(delete(ProfileShare))
        await db.commit()
    await asyncio.wait_for(task, 3)
    assert ws.closed == 1008  # not 4401: the login is fine, a line was lost


async def test_unshare_cleans_up_the_members_leftovers(admin, make_user):
    alice, carol, bob, pid = await setup(admin, make_user)
    await carol.post("/api/paging", json={"profile_id": pid, "label": "Hall", "target": "300"})
    await handle_event(start(pid, "u1", "out", "200"))
    assert len((await carol.get("/api/history")).json()) == 1
    assert (await unshare(admin, pid, await uid_of(admin, "carol"))).status_code == 204
    assert (await carol.get("/api/paging")).json()["buttons"] == []
    rows = (await carol.get("/api/history")).json()
    assert len(rows) == 1 and rows[0]["profile_id"] is None  # kept, but no longer pointing at the line
    assert len((await alice.get("/api/history")).json()) == 1


async def test_deleting_the_line_or_the_member_removes_the_share(admin, make_user):
    alice, carol, bob, pid = await setup(admin, make_user)
    assert (await alice.delete(f"/api/profiles/{pid}")).status_code == 204
    async with database.SessionLocal() as db:
        assert (await db.scalars(select(ProfileShare))).all() == []
    pid = (await alice.post("/api/profiles", json=PROFILE)).json()["id"]
    cid = await uid_of(admin, "carol")
    assert (await share(admin, pid, cid)).status_code == 201
    assert (await admin.delete(f"/api/users/{cid}")).status_code == 204
    async with database.SessionLocal() as db:
        assert (await db.scalars(select(ProfileShare))).all() == []


# ---- history fan-out -----------------------------------------------------------------------------------------------


async def test_history_one_row_each_with_independent_delete_and_tags(admin, make_user):
    alice, carol, bob, pid = await setup(admin, make_user)
    await handle_event(start(pid, "u1", "in", "200", "Dan"))
    await handle_event(end(pid, "u1", "in", "ANSWER", answered="5", number="200"))
    await handle_event(end(pid, "u1", "in", "ANSWER", answered="5", number="200"))  # delivered twice: one row each
    async with database.SessionLocal() as db:
        assert len((await db.scalars(select(CallRecord))).all()) == 2
    ha, hc, hb = [(await c.get("/api/history")).json() for c in (alice, carol, bob)]
    assert len(ha) == len(hc) == 1 and hb == []
    assert ha[0]["id"] != hc[0]["id"] and ha[0]["profile_label"] == hc[0]["profile_label"] == PROFILE["label"]
    assert hc[0]["disposition"] == "answered" and hc[0]["seconds"] == 5
    # each keeps their own tags / pin ...
    assert (
        await carol.patch(f"/api/history/{hc[0]['id']}", json={"tags": ["mine"], "pinned": True})
    ).status_code == 200
    assert (await alice.get("/api/history")).json()[0]["tags"] == []
    # ... a member cannot touch the owner's row (and vice versa) ...
    assert (await carol.delete(f"/api/history/{ha[0]['id']}")).status_code == 404
    assert (await alice.patch(f"/api/history/{hc[0]['id']}", json={"tags": ["x"]})).status_code == 404
    # ... and deleting one leaves the other
    assert (await alice.delete(f"/api/history/{ha[0]['id']}")).status_code == 204
    assert len((await carol.get("/api/history")).json()) == 1


async def test_history_before_sharing_and_after_unsharing(admin, make_user):
    alice, carol, bob, pid = await setup(admin, make_user)
    async with database.SessionLocal() as db:
        await db.execute(delete(ProfileShare))
        await db.commit()
    await handle_event(start(pid, "u2", "out", "300"))
    assert len((await alice.get("/api/history")).json()) == 1
    assert (await carol.get("/api/history")).json() == []  # not a member at the time: no row


# ---- push ---------------------------------------------------------------------------------------------------------


async def test_incoming_call_push_goes_to_owner_and_members(admin, make_user, monkeypatch):
    alice, carol, bob, pid = await setup(admin, make_user)
    sent: list[int] = []

    async def fake_send(user_id, message, ttl=30, exclude_session=None):
        sent.append(user_id)
        return 1

    monkeypatch.setattr(push, "send_to_user", fake_send)
    await push.notify_incoming(pid, "200", "Dan", "uid1")
    assert sorted(sent) == sorted([await uid_of(admin, "alice"), await uid_of(admin, "carol")])
    assert await uid_of(admin, "bob") not in sent


# ---- Asterisk config -----------------------------------------------------------------------------------------------


async def test_sharing_does_not_change_the_rendered_config(admin, make_user):
    alice = await make_user("alice")
    await make_user("carol")
    pid = (await alice.post("/api/profiles", json=PROFILE)).json()["id"]
    async with database.SessionLocal() as db:
        before = render_profiles(await active_confs(db))
    assert (await share(admin, pid, await uid_of(admin, "carol"))).status_code == 201
    async with database.SessionLocal() as db:
        shared = render_profiles(await active_confs(db))
    assert shared == before and f"p{pid}-web" in shared["pjsip_profiles.conf"]
    assert "carol" not in str(shared)  # no member endpoint, no extra context
    assert shared["pjsip_profiles.conf"].count("type=endpoint") == before["pjsip_profiles.conf"].count("type=endpoint")
    async with database.SessionLocal() as db:
        assert len((await db.scalars(select(SipProfile))).all()) == 1


# ---- the rule, enforced ----------------------------------------------------------------------------------------------

# Rule: a PROFILE ACCESS decision must go through accessible_profile() / accessible_ids(). The test scans every
# backend module (not tests, models or migrations) for the two ways such a decision is written against the profile's
# owner: comparing `SipProfile.owner_id` / a profile variable's `.owner_id` (either side of the operator, or
# `.in_(`), and `filter_by(owner_id=...)`. A hit is allowed only when the SAME line carries `# owner-only` plus a
# reason: the owner's own default line, admin views of one user's lines, joins that pair a row with its owner, and the
# like. Per-user rows that merely carry an owner_id of their own (contacts, history, buttons...) are not profile
# access and are not matched. Reads such as `profile.owner_id` as a value (crypto context, colour cache) are fine too.
_RAW_OWNER = re.compile(
    r"\bSipProfile\.owner_id(?:\s*[!=]=|\.in_\()"
    r"|\b(?:profile|prof|line|p|pr)\.owner_id\s*[!=]="
    r"|[!=]=\s*(?:SipProfile|profile|prof|line|p|pr)\.owner_id\b"
    r"|filter_by\(\s*owner_id\s*="
)


def test_no_raw_owner_checks_left_in_backend():
    root = Path(__file__).resolve().parent.parent
    offenders = []
    for path in sorted((root / "backend").rglob("*.py")):
        rel = path.relative_to(root)
        if rel.parts[1] == "migrations" or rel.name.startswith("models"):
            continue
        for n, line in enumerate(path.read_text().splitlines(), 1):
            if _RAW_OWNER.search(line) and "# owner-only" not in line:
                offenders.append(f"{rel}:{n}: {line.strip()}")
    assert not offenders, "use accessible_profile()/accessible_ids(), or mark it `# owner-only: why`:\n" + "\n".join(
        offenders
    )


def test_grep_rule_matches_both_orders_and_filter_by():
    for bad in (
        "if p.owner_id != user.id:",
        "if user.id != p.owner_id:",
        "SipProfile.owner_id == uid",
        "uid == SipProfile.owner_id",
        "SipProfile.owner_id.in_(ids)",
        "q.filter_by(owner_id=u.id)",
        "if profile.owner_id == other:",
    ):
        assert _RAW_OWNER.search(bad), bad
    assert not _RAW_OWNER.search("Contact.owner_id == user.id")
