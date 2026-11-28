"""Round 2 backend: push clearing/decline, logout unsubscribe, setup checks, per-profile settings, voicemail."""

import pytest
from sqlalchemy import select

from backend import database, push
from backend.asterisk.manager import asterisk
from backend.models import PushSubscription
from tests.conftest import PROFILE
from tests.test_push import _receiver


async def _profile(client) -> int:
    r = await client.post("/api/profiles", json=PROFILE)
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def _subscribe(client, endpoint: str):
    _, p256dh, auth, _, _ = _receiver()
    r = await client.post("/api/push/subscribe", json={"endpoint": endpoint, "keys": {"p256dh": p256dh, "auth": auth}})
    assert r.status_code == 200


async def _endpoints() -> set[str]:
    async with database.SessionLocal() as db:
        return {s.endpoint for s in (await db.scalars(select(PushSubscription))).all()}


# ---- notification replace / clear -------------------------------------------------------------


@pytest.fixture
def sent(monkeypatch):
    out = []

    async def fake(user_id, message, ttl=30):
        out.append((user_id, message, ttl))
        return 1

    monkeypatch.setattr(push, "send_to_user", fake)
    push.offline_waits.clear()
    yield out
    push.offline_waits.clear()


def _offline(pid, uid="1700.1", name="Bob%20B"):
    return {
        "UserEvent": "DialDeckIncomingOffline",
        "Profile": str(pid),
        "Uniqueid": uid,
        "Channel": "PJSIP/p1-up-00000001",
        "CallerNum": "555",
        "CallerName": name,
    }


def _end(pid, uid="1700.1", status="", answered="0", cause="20"):
    return {
        "UserEvent": "DialDeckCallEnd", "Profile": str(pid), "Uniqueid": uid, "Direction": "in",
        "Status": status, "Answered": answered, "Cause": cause,
    }  # fmt: skip


async def test_unanswered_offline_call_sends_missed_push(admin, sent):
    pid = await _profile(admin)
    await push.handle_event(_offline(pid))
    await push.handle_event(_end(pid))
    assert len(sent) == 1
    _, msg, _ = sent[0]
    assert msg["type"] == "missed" and msg["profile"] == pid
    assert msg["caller"] == "555" and msg["name"] == "Bob B"
    assert set(msg) == {"type", "profile", "label", "caller", "name", "ts"}  # minimal payload
    assert push.offline_waits == {}


async def test_answered_elsewhere_or_here_sends_call_ended(admin, sent):
    pid = await _profile(admin)
    await push.handle_event(_offline(pid, "a"))
    await push.handle_event(_end(pid, "a", status="NOANSWER", cause="26"))
    await push.handle_event(_offline(pid, "b"))
    await push.handle_event(_end(pid, "b", status="ANSWER", answered="12", cause="16"))
    assert [m["type"] for _, m, _ in sent] == ["call-ended", "call-ended"]


async def test_ends_of_unrelated_calls_send_nothing(admin, sent):
    pid = await _profile(admin)
    await push.handle_event(_end(pid, "never-offline"))
    assert sent == []


# ---- decline ----------------------------------------------------------------------------------


async def test_decline_hangs_up_only_that_profiles_waiting_channel(admin, make_user, monkeypatch, sent):
    alice = await make_user("alice")
    bob = await make_user("bob")
    a_pid = await _profile(alice)
    b_pid = await _profile(bob)
    hung = []

    async def fake_hangup(channel, cause=21):
        hung.append((channel, cause))
        return True

    monkeypatch.setattr(asterisk, "hangup_channel", fake_hangup)
    monkeypatch.setattr("backend.api.push.ASTERISK_ENABLED", True)
    await push.handle_event({**_offline(a_pid, "a1"), "Channel": "PJSIP/p-a-up-1"})
    await push.handle_event({**_offline(b_pid, "b1"), "Channel": "PJSIP/p-b-up-1"})

    # bob cannot decline alice's profile, and nothing is hung up
    r = await bob.post("/api/push/decline", json={"profile": a_pid, "uid": "a1"})
    assert r.status_code == 404 and hung == []
    # alice cannot hang up bob's call by naming its uid under her own profile
    assert (await alice.post("/api/push/decline", json={"profile": a_pid, "uid": "b1"})).json() == {"declined": False}
    assert hung == []
    r = await alice.post("/api/push/decline", json={"profile": a_pid, "uid": "a1"})
    assert r.status_code == 200 and r.json() == {"declined": True}
    assert hung == [("PJSIP/p-a-up-1", 21)]
    # the call ending afterwards only clears the notification (no "Missed call")
    await push.handle_event(_end(a_pid, "a1", cause="21"))
    assert [m["type"] for _, m, _ in sent] == ["call-ended"]
    # nothing waiting any more
    assert (await alice.post("/api/push/decline", json={"profile": a_pid, "uid": "a1"})).json() == {"declined": False}


async def test_decline_ignores_answered_call_and_answer_clears_notifications(admin, monkeypatch, sent):
    pid = await _profile(admin)
    hung = []

    async def fake_hangup(channel, cause=21):
        hung.append(channel)
        return True

    monkeypatch.setattr(asterisk, "hangup_channel", fake_hangup)
    monkeypatch.setattr("backend.api.push.ASTERISK_ENABLED", True)
    await push.handle_event(_offline(pid, "u1"))
    await push.handle_event({"Event": "BridgeEnter", "Uniqueid": "u1"})
    assert [m["type"] for _, m, _ in sent] == ["call-ended"]  # other devices' notifications clear at once
    assert (await admin.post("/api/push/decline", json={"profile": pid, "uid": "u1"})).json() == {"declined": False}
    assert hung == []
    await push.handle_event(_end(pid, "u1", status="ANSWER", answered="5", cause="16"))
    assert len(sent) == 1  # no second push at hangup


async def test_missed_push_waits_for_the_ringing_push(admin, monkeypatch, sent):
    import asyncio

    pid = await _profile(admin)
    await push.handle_event(_offline(pid, "r1"))
    push.begin_ringing("r1")
    t = asyncio.create_task(push.handle_event(_end(pid, "r1")))
    await asyncio.sleep(0.05)
    assert sent == [] and not t.done()
    await push.notify_incoming(pid, "555", "", "r1")
    await t
    assert [m["type"] for _, m, _ in sent] == ["call", "missed"]


async def test_deleting_a_profile_forgets_its_state(admin, sent):
    from backend.asterisk.render import mailbox_name
    from backend.models import ProfileSettings

    pid = await _profile(admin)
    asterisk.mwi[mailbox_name(pid)] = (2, 0)
    await push.handle_event(_offline(pid, "d1"))
    assert (
        await admin.put(f"/api/profiles/{pid}/settings", json={"voicemail_number": "*97", "dial_rules": {}})
    ).status_code == 200
    assert (await admin.delete(f"/api/profiles/{pid}")).status_code == 204
    assert mailbox_name(pid) not in asterisk.mwi and push.offline_waits == {}
    async with database.SessionLocal() as db:
        assert await db.get(ProfileSettings, pid) is None


async def test_event_handler_isolates_history_and_push_failures(monkeypatch):
    import asyncio

    from backend import main

    calls = []

    async def bad_history(ev):
        raise RuntimeError("history broke")

    async def slow_push(ev):
        await asyncio.sleep(0.2)
        calls.append("push")

    monkeypatch.setattr(main.history, "handle_event", bad_history)
    monkeypatch.setattr(push, "handle_event", slow_push)
    await main.handle_event({"UserEvent": "x"})  # returns without waiting for the slow push, and without raising
    assert calls == []
    await asyncio.gather(*main._push_tasks)
    assert calls == ["push"]


async def test_decline_requires_login(app):
    from tests.conftest import _client

    c = await _client(app)
    assert (await c.post("/api/push/decline", json={"profile": 1})).status_code == 401
    await c.aclose()


# ---- logout unsubscribes ----------------------------------------------------------------------


async def test_logout_removes_only_own_subscription(make_user):
    alice = await make_user("alice")
    bob = await make_user("bob")
    await _subscribe(alice, "https://push.example.com/alice")
    await _subscribe(bob, "https://push.example.com/bob")
    # bob names alice's endpoint: ignored
    assert (
        await bob.post("/api/auth/logout", json={"push_endpoint": "https://push.example.com/alice"})
    ).status_code == 200
    assert await _endpoints() == {"https://push.example.com/alice", "https://push.example.com/bob"}
    assert (
        await alice.post("/api/auth/logout", json={"push_endpoint": "https://push.example.com/alice"})
    ).status_code == 200
    assert await _endpoints() == {"https://push.example.com/bob"}


async def test_logout_tolerates_no_session_and_no_body(app, make_user):
    from tests.conftest import _client

    alice = await make_user("alice")
    await _subscribe(alice, "https://push.example.com/alice")
    anon = await _client(app)
    assert (
        await anon.post("/api/auth/logout", json={"push_endpoint": "https://push.example.com/alice"})
    ).status_code == 200
    assert await _endpoints() == {"https://push.example.com/alice"}  # not signed in: can't delete
    assert (await alice.post("/api/auth/logout")).status_code == 200  # old clients send no body
    await anon.aclose()


# ---- setup checks -----------------------------------------------------------------------------


async def test_checks_are_admin_only(admin, make_user):
    bob = await make_user("bob")
    assert (await bob.get("/api/system/checks")).status_code == 403
    r = await admin.get("/api/system/checks")
    assert r.status_code == 200
    ids = {c["id"]: c for c in r.json()}
    assert {"asterisk", "external_ip", "rtp_range", "secret_key", "vapid", "https"} <= set(ids)
    for c in ids.values():
        assert set(c) == {"id", "level", "title", "detail", "fix"} and c["level"] in ("ok", "info", "warn", "error")
    assert ids["external_ip"]["level"] == "warn"  # unset in tests


async def test_checks_flags_small_rtp_range(admin, monkeypatch):
    monkeypatch.setattr("backend.config.RTP_END", "10001" and 10001)
    monkeypatch.setattr("backend.config.RTP_START", 10000)
    await _profile(admin)
    ids = {c["id"]: c for c in (await admin.get("/api/system/checks")).json()}
    assert ids["rtp_range"]["level"] == "warn"


# ---- settings ---------------------------------------------------------------------------------


RULES = {"plus_replacement": "011", "strip_country_code": "1", "outside_line_prefix": "9", "min_length_for_prefix": 7}


async def test_settings_roundtrip_and_validation(admin):
    pid = await _profile(admin)
    r = await admin.get(f"/api/profiles/{pid}/settings")
    assert r.status_code == 200 and r.json()["voicemail_number"] == ""
    r = await admin.put(f"/api/profiles/{pid}/settings", json={"voicemail_number": "*97", "dial_rules": RULES})
    assert r.status_code == 200, r.text
    assert r.json()["voicemail_number"] == "*97" and r.json()["dial_rules"] == RULES
    assert (await admin.get(f"/api/profiles/{pid}/settings")).json()["dial_rules"] == RULES
    bad = await admin.put(f"/api/profiles/{pid}/settings", json={"dial_rules": {"outside_line_prefix": "9,Hangup()"}})
    assert bad.status_code == 422
    bad = await admin.put(f"/api/profiles/{pid}/settings", json={"voicemail_number": "1;2"})
    assert bad.status_code == 422
    assert (await admin.get(f"/api/profiles/{pid}/settings")).json()["dial_rules"] == RULES  # unchanged


async def test_settings_are_owner_only(admin, make_user):
    alice = await make_user("alice")
    bob = await make_user("bob")
    pid = await _profile(alice)
    body = {"voicemail_number": "*97", "dial_rules": {}}
    assert (await bob.get(f"/api/profiles/{pid}/settings")).status_code == 404
    assert (await bob.put(f"/api/profiles/{pid}/settings", json=body)).status_code == 404
    assert (await alice.put(f"/api/profiles/{pid}/settings", json=body)).status_code == 200
    # even admins go through the /api/users/{uid}/... route, which must match the real owner
    users = (await admin.get("/api/users")).json()
    uid = next(u["id"] for u in users if u["username"] == "alice")
    other = next(u["id"] for u in users if u["username"] == "bob")
    assert (await admin.get(f"/api/users/{uid}/profiles/{pid}/settings")).json()["voicemail_number"] == "*97"
    assert (await admin.get(f"/api/users/{other}/profiles/{pid}/settings")).status_code == 404
    assert (
        await admin.put(f"/api/users/{uid}/profiles/{pid}/settings", json={"voicemail_number": "5"})
    ).status_code == 200
    assert (await bob.get(f"/api/users/{uid}/profiles/{pid}/settings")).status_code == 403


async def test_stale_settings_do_not_follow_a_reused_profile_id(admin, make_user):
    alice = await make_user("alice")
    pid = await _profile(alice)
    await alice.put(f"/api/profiles/{pid}/settings", json={"voicemail_number": "*97", "dial_rules": RULES})
    await alice.delete(f"/api/profiles/{pid}")
    bob = await make_user("bob")
    pid2 = await _profile(bob)
    if pid2 == pid:  # SQLite reused the id
        assert (await bob.get(f"/api/profiles/{pid2}/settings")).json()["voicemail_number"] == ""


async def test_rules_reach_the_rendered_dialplan(admin):
    from backend.asterisk.render import render_profiles

    pid = await _profile(admin)
    await admin.put(f"/api/profiles/{pid}/settings", json={"dial_rules": RULES})
    from backend.profiles import active_confs

    async with database.SessionLocal() as db:
        confs = await active_confs(db)
    confs = await asterisk._with_rules(confs)
    out = render_profiles(confs)["extensions_profiles.conf"]
    assert "Set(DIALNUM=9${DIALNUM})" in out


# ---- voicemail --------------------------------------------------------------------------------


async def test_voicemail_counts_are_per_own_profile(admin, make_user):
    alice = await make_user("alice")
    bob = await make_user("bob")
    a = await _profile(alice)
    b = await _profile(bob)
    await alice.put(f"/api/profiles/{a}/settings", json={"voicemail_number": "*97"})
    asterisk._on_mwi({"Event": "MessageWaiting", "Mailbox": f"p{a}@dialdeck", "New": "3", "Old": "1"})
    asterisk._on_mwi({"Event": "MessageWaiting", "Mailbox": f"p{b}@dialdeck", "New": "9", "Old": "9"})
    asterisk._on_mwi({"Event": "MessageWaiting", "Mailbox": "evil@elsewhere", "New": "9", "Old": "9"})
    try:
        got = (await alice.get("/api/voicemail")).json()
        assert got == [{"profile_id": a, "new": 3, "old": 1, "known": True, "number": "*97"}]
        mine_b = (await bob.get("/api/voicemail")).json()
        assert mine_b[0]["profile_id"] == b and mine_b[0]["new"] == 9 and mine_b[0]["number"] == ""
        assert "evil@elsewhere" not in asterisk.mwi
    finally:
        asterisk.mwi.clear()
