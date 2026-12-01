"""Shared lines (P2), security-review fixes: directory leak, page-button quota, policy override, REGISTER guard,
disabled members, dangling ids, and the member's "sign out other devices"."""

import asyncio

from sqlalchemy import select

from backend import database, push
from backend.api import phone
from backend.api.history import handle_event
from backend.models import CallRecord, SipProfile, User

from .conftest import PROFILE
from .test_history import start
from .test_security_auth import FakeWS, _run, cookie_of, fake_asterisk  # noqa: F401  (fixture)
from .test_shares import mounted, setup, share, uid_of, unshare  # noqa: F401  (autouse fixture)


async def test_member_cannot_read_the_owners_username_through_the_directory(admin, make_user):
    alice, carol, bob, pid = await setup(admin, make_user)
    listing = {"listed": True, "display_name": "Carol", "profile_id": pid}
    r = await carol.put("/api/me/directory", json=listing)
    assert r.status_code == 422 and PROFILE["username"] not in r.text
    r = await carol.put("/api/me/directory", json={**listing, "extension": "700"})
    assert r.status_code == 200 and r.json()["extension"] == "700"
    # the owner still gets the default
    r = await alice.put("/api/me/directory", json={**listing, "display_name": "Alice"})
    assert r.status_code == 200 and r.json()["extension"] == PROFILE["username"]
    # unsharing takes the member's listing built on that line away
    assert (await unshare(admin, pid, await uid_of(admin, "carol"))).status_code == 204
    mine = (await carol.get("/api/me/directory")).json()
    assert mine["profile_id"] is None and mine["extension"] == "" and mine["listed"] is False


async def test_member_cannot_use_up_the_owners_page_buttons(admin, make_user, monkeypatch):
    from backend.api import paging

    monkeypatch.setattr(paging, "MAX_PER_LINE", 2)
    alice, carol, bob, pid = await setup(admin, make_user)
    new = {"profile_id": pid, "label": "x", "target": "300"}
    assert [(await carol.post("/api/paging", json=new)).status_code for _ in range(3)] == [201, 201, 409]
    assert (await alice.post("/api/paging", json=new)).status_code == 201  # the owner's own quota is untouched


async def test_sharing_with_a_stricter_policy_needs_an_explicit_override(admin, make_user):
    alice, carol = await make_user("alice"), await make_user("carol")
    pid = (await alice.post("/api/profiles", json=PROFILE)).json()["id"]
    cid = await uid_of(admin, "carol")
    strict = {"mode": "blocklist", "blocked_prefixes": ["+", "00"]}
    assert (await admin.put(f"/api/users/{cid}/policy", json=strict)).status_code == 200
    r = await share(admin, pid, cid)
    assert r.status_code == 409 and r.json()["detail"].startswith("policy_mismatch")
    assert (await admin.get("/api/shares")).json() == []
    assert (await share(admin, pid, cid, override_policy=True)).status_code == 201
    # the same policy on both sides is no mismatch
    await make_user("bob")
    bid = await uid_of(admin, "bob")
    assert (await admin.put(f"/api/users/{await uid_of(admin, 'alice')}/policy", json=strict)).status_code == 200
    assert (await admin.put(f"/api/users/{bid}/policy", json=strict)).status_code == 200
    assert (await share(admin, pid, bid)).status_code == 201
    # an open policy never needs the override
    await make_user("dan")
    assert (await share(admin, pid, await uid_of(admin, "dan"))).status_code == 201


def reg(contact: str, expires: str = "600", user: str = "p1-web", cid: str = "c1") -> str:
    return (
        f"REGISTER sip:test SIP/2.0\r\nVia: SIP/2.0/WSS x.invalid;branch=z9hG4bK1\r\nFrom: <sip:{user}@test>;tag=a\r\n"
        f"To: <sip:{user}@test>\r\nCall-ID: {cid}\r\nCSeq: 1 REGISTER\r\nContact: {contact}\r\nExpires: {expires}\r\n"
        "Content-Length: 0\r\n\r\n"
    )


def reg_allowed(guard: phone.RegisterGuard, raw: str) -> bool:
    return guard.allows(*phone.parse_sip(raw))


def test_register_guard_refuses_wildcard_contacts():
    g = phone.RegisterGuard()
    assert not reg_allowed(g, reg("*", "0"))
    assert not reg_allowed(g, reg(" * ", "0"))
    assert not reg_allowed(g, reg("<sip:a@x.invalid;transport=ws>, *"))
    assert not reg_allowed(g, reg("*", "0").replace("Contact:", "m:"))  # compact header form


def test_register_guard_lets_the_normal_register_cycle_through():
    g = phone.RegisterGuard()
    c = '<sip:abc123@x.invalid;transport=ws>;reg-id=1;+sip.instance="<urn:uuid:1>"'
    assert reg_allowed(g, reg(c))  # first REGISTER
    assert reg_allowed(g, reg(c))  # refresh
    assert reg_allowed(g, reg(c, "0"))  # unregister: SIP.js sends the same Contact with Expires: 0
    assert reg_allowed(g, reg("<sip:abc123@x.invalid;transport=ws>"))  # same URI, other params
    assert reg_allowed(g, reg("<sip:def456@x.invalid;transport=ws>"))  # a second UA on this socket
    assert phone.RegisterGuard().allows(*phone.parse_sip("INVITE sip:1002@pbx SIP/2.0\r\nContact: *\r\n\r\n"))


def test_register_guard_caps_distinct_contacts_per_socket():
    g = phone.RegisterGuard()
    assert reg_allowed(g, reg("<sip:a@x.invalid;transport=ws>"))
    assert reg_allowed(g, reg("<sip:b@x.invalid;transport=ws>"))
    assert not reg_allowed(g, reg("<sip:c@x.invalid;transport=ws>"))
    assert not reg_allowed(g, reg("<sip:a@x.invalid>, <sip:c@x.invalid>, <sip:d@x.invalid>"))  # several in one header
    assert reg_allowed(g, reg("<sip:a@x.invalid;transport=ws>"))  # the known ones still refresh
    assert not reg_allowed(phone.RegisterGuard(), reg("<sip:1@x>, <sip:2@x>, <sip:3@x>"))
    assert phone.contact_uris(["<sip:A@X;transport=ws>;expires=0"]) == ["sip:a@x;transport=ws"]


async def test_ws_refuses_a_wildcard_unregister_and_a_contact_flood(admin, make_user, fake_asterisk):
    alice, carol, bob, pid = await setup(admin, make_user)
    ws = FakeWS(cookie_of(carol))
    task = await _run(ws)
    await asyncio.sleep(0.2)
    user = f"p{pid}-web"
    ws.push(reg("*", "0", user, "wipe"))
    for n in range(3):
        ws.push(reg(f"<sip:u{n}@x.invalid;transport=ws>", "600", user, f"flood{n}"))
    ws.push(reg("<sip:u0@x.invalid;transport=ws>", "600", user, "refresh"))
    await asyncio.sleep(0.5)
    assert not any("wipe" in m for m in fake_asterisk) and not any("flood2" in m for m in fake_asterisk)
    assert any("flood0" in m for m in fake_asterisk) and any("flood1" in m for m in fake_asterisk)
    assert any("refresh" in m for m in fake_asterisk)
    assert sum("403" in m for m in ws.sent) == 2
    await ws.close()
    await task


async def test_disabled_members_get_no_calls_rows_or_pushes(admin, make_user, monkeypatch):
    alice, carol, bob, pid = await setup(admin, make_user)
    cid, aid = await uid_of(admin, "carol"), await uid_of(admin, "alice")
    from backend.profiles import audience

    async with database.SessionLocal() as db:  # disabled behind the app's back: the share row is still there
        (await db.get(User, cid)).is_disabled = True
        await db.commit()
    async with database.SessionLocal() as db:
        assert await audience(db, await db.get(SipProfile, pid)) == [aid]
    await handle_event(start(pid, "d1", "in", "200"))
    async with database.SessionLocal() as db:
        assert [r.owner_id for r in await db.scalars(select(CallRecord))] == [aid]
    sent: list[int] = []

    async def fake_send(user_id, message, ttl=30, exclude_session=None):
        sent.append(user_id)
        return 1

    monkeypatch.setattr(push, "send_to_user", fake_send)
    await push.notify_incoming(pid, "200", "Dan", "uid1")
    assert sent == [aid]


async def test_disabling_a_user_removes_their_shares(admin, make_user):
    alice, carol, bob, pid = await setup(admin, make_user)
    cid = await uid_of(admin, "carol")
    assert (await admin.patch(f"/api/users/{cid}", json={"is_disabled": True})).status_code == 200
    assert (await admin.get("/api/shares")).json() == []


async def _carol_refs(carol, pid):
    contact = await carol.post(
        "/api/contacts", json={"name": "Dan", "numbers": [{"number": "555"}], "preferred_profile_id": pid}
    )
    assert contact.status_code in (200, 201), contact.text
    listing = {"listed": True, "display_name": "C", "extension": "700", "profile_id": pid}
    assert (await carol.put("/api/me/directory", json=listing)).status_code == 200
    return contact.json()["id"]


async def _preferred(carol, cid):
    rows = (await carol.get("/api/contacts")).json()
    return [c["preferred_profile_id"] for c in rows if c["id"] == cid]


async def test_deleting_a_line_clears_every_users_references(admin, make_user):
    alice, carol, bob, pid = await setup(admin, make_user)
    cid = await _carol_refs(carol, pid)
    await handle_event(start(pid, "g1", "out", "200"))
    assert (await alice.delete(f"/api/profiles/{pid}")).status_code == 204
    assert await _preferred(carol, cid) == [None]
    assert (await carol.get("/api/me/directory")).json()["profile_id"] is None
    rows = (await carol.get("/api/history")).json()
    assert rows and all(r["profile_id"] is None for r in rows)


async def test_deleting_the_owner_clears_the_members_references(admin, make_user):
    alice, carol, bob, pid = await setup(admin, make_user)
    cid = await _carol_refs(carol, pid)
    await handle_event(start(pid, "g2", "out", "200"))
    assert (await admin.delete(f"/api/users/{await uid_of(admin, 'alice')}")).status_code == 204
    assert await _preferred(carol, cid) == [None]
    assert (await carol.get("/api/me/directory")).json()["profile_id"] is None
    rows = (await carol.get("/api/history")).json()
    assert rows and all(r["profile_id"] is None for r in rows)


async def test_member_signing_out_other_devices_does_not_rotate_the_shared_line(admin, make_user):
    alice, carol, bob, pid = await setup(admin, make_user)
    before = (await alice.get(f"/api/profiles/{pid}/webrtc")).json()["password"]
    assert (await carol.post("/api/auth/logout-others")).status_code == 200
    assert (await alice.get(f"/api/profiles/{pid}/webrtc")).json()["password"] == before
    own = (await carol.post("/api/profiles", json={**PROFILE, "label": "Mine"})).json()["id"]
    mine = (await carol.get(f"/api/profiles/{own}/webrtc")).json()["password"]
    assert (await carol.post("/api/auth/logout-others")).status_code == 200
    assert (await carol.get(f"/api/profiles/{own}/webrtc")).json()["password"] != mine  # her own lines still rotate
