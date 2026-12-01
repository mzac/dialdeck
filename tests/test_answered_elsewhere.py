"""Shared lines: who answered an incoming call (X-DialDeck-Uid -> ws proxy -> history rows)."""

from dataclasses import replace

import pytest
from sqlalchemy import select

from backend import answered, database
from backend.api.history import handle_event
from backend.api.phone import ReplacesGuard
from backend.asterisk.render import render_profiles
from backend.models import CallRecord

from .test_alertinfo import conf
from .test_history import end, start
from .test_shares import setup  # noqa: F401
from .test_ws_guard import msg


@pytest.fixture(autouse=True)
def clean():
    answered._by_uid.clear()
    yield
    answered._by_uid.clear()


def invite_from_asterisk(cid: str, uid: str | None = "1700000000.5") -> str:
    h = [
        "Via: SIP/2.0/WSS pbx;branch=z9hG4bK9",
        "From: <sip:200@pbx>;tag=atag",
        "To: <sip:p1-web@pbx>",
        f"Call-ID: {cid}",
    ]
    if uid:
        h.append(f"X-DialDeck-Uid: {uid}")
    return msg("INVITE sip:p1-web@127.0.0.1 SIP/2.0", h + ["CSeq: 1 INVITE"])


def reply_from_browser(cid: str, code: str) -> str:
    return msg(
        f"SIP/2.0 {code}",
        ["From: <sip:200@pbx>;tag=atag", "To: <sip:p1-web@pbx>;tag=btag", f"Call-ID: {cid}", "CSeq: 1 INVITE"],
    )


def from_ast(method: str, cid: str) -> str:
    return msg(
        f"{method} sip:p1-web@127.0.0.1 SIP/2.0",
        ["From: <sip:200@pbx>;tag=atag", "To: <sip:p1-web@pbx>;tag=btag", f"Call-ID: {cid}", f"CSeq: 1 {method}"],
    )


def test_proxy_reports_the_uid_only_once_asterisk_acks_the_2xx():
    seen = []
    g = ReplacesGuard(on_answer=seen.append)
    g.from_asterisk(invite_from_asterisk("c1"))
    g.from_browser(reply_from_browser("c1", "180 Ringing"))
    g.from_browser(reply_from_browser("c1", "200 OK"))
    assert seen == []  # our 2xx alone is not enough: Asterisk may have bridged another leg
    g.from_asterisk(from_ast("ACK", "c1"))
    g.from_asterisk(from_ast("ACK", "c1"))  # duplicate ACK: reported once
    assert seen == ["1700000000.5"]


def test_cancel_or_bye_before_the_ack_never_reports():
    seen = []
    g = ReplacesGuard(on_answer=seen.append)
    g.from_asterisk(invite_from_asterisk("c5"))
    g.from_browser(reply_from_browser("c5", "200 OK"))
    g.from_asterisk(from_ast("BYE", "c5"))
    g.from_asterisk(from_ast("ACK", "c5"))
    assert seen == []


def test_two_answers_at_once_the_bridged_leg_wins():
    """Alice's 2xx reaches the proxy first, but Asterisk ACKs Carol's leg and hangs Alice's up right away."""
    a_guard = ReplacesGuard(on_answer=lambda u: answered.note(u, 1), on_retract=lambda u: answered.retract(u, 1))
    c_guard = ReplacesGuard(on_answer=lambda u: answered.note(u, 2), on_retract=lambda u: answered.retract(u, 2))
    for g, cid in ((a_guard, "ca"), (c_guard, "cc")):
        g.from_asterisk(invite_from_asterisk(cid))
        g.from_browser(reply_from_browser(cid, "200 OK"))
    a_guard.from_asterisk(from_ast("ACK", "ca"))  # Asterisk ACKs both ...
    c_guard.from_asterisk(from_ast("ACK", "cc"))
    a_guard.from_asterisk(from_ast("BYE", "ca"))  # ... and drops the loser
    assert answered.who("1700000000.5") == 2
    # the other order: the winner is ACKed first, the loser second and then torn down
    answered._by_uid.clear()
    answered.note("x", 2)
    answered.note("x", 1)
    answered.retract("x", 1)
    assert answered.who("x") == 2


def test_a_late_bye_is_the_normal_hangup_not_a_retraction(monkeypatch):
    seen, gone = [], []
    g = ReplacesGuard(on_answer=seen.append, on_retract=gone.append)
    g.from_asterisk(invite_from_asterisk("c6"))
    g.from_browser(reply_from_browser("c6", "200 OK"))
    g.from_asterisk(from_ast("ACK", "c6"))
    from backend.api import phone

    monkeypatch.setattr(phone.time, "monotonic", lambda t=phone.time.monotonic(): t + 3600)
    g.from_asterisk(from_ast("BYE", "c6"))
    assert seen == ["1700000000.5"] and gone == []


def test_retract_only_removes_that_user():
    answered.note("u9", 5)
    answered.retract("u9", 6)
    assert answered.who("u9") == 5
    answered.retract("u9", 5)
    assert answered.who("u9") is None


def test_no_header_or_no_callback_is_harmless():
    seen = []
    g = ReplacesGuard(on_answer=seen.append)
    g.from_asterisk(invite_from_asterisk("c2", uid=None))
    g.from_browser(reply_from_browser("c2", "200 OK"))
    g.from_asterisk(from_ast("ACK", "c2"))
    assert seen == []
    g = ReplacesGuard()
    g.from_asterisk(invite_from_asterisk("c3"))
    g.from_browser(reply_from_browser("c3", "200 OK"))
    g.from_asterisk(from_ast("ACK", "c3"))  # no callback: nothing happens


def test_a_browser_cannot_name_a_uid_itself():
    seen = []
    g = ReplacesGuard(on_answer=seen.append)
    g.from_browser(invite_from_asterisk("c4"))  # an INVITE *from the browser* carrying the header is ignored
    g.from_browser(reply_from_browser("c4", "200 OK"))
    assert seen == []


def test_map_first_answer_wins_and_forgets():
    answered.note("u1", 7)
    answered.note("u1", 8)
    assert answered.who("u1") == 7 and answered.who("nope") is None
    answered.forget("u1")
    assert answered.who("u1") is None


async def rows(uid="u1"):
    async with database.SessionLocal() as db:
        return {r.owner_id: r for r in await db.scalars(select(CallRecord).where(CallRecord.uniqueid == uid))}


async def ids(admin):
    return {u["username"]: u["id"] for u in (await admin.get("/api/users")).json()}


async def test_rows_member_answered(admin, make_user):
    alice, carol, bob, pid = await setup(admin, make_user)
    me = await ids(admin)
    answered.note("u1", me["carol"])
    await handle_event(start(pid, "u1", "in", "200", "Dan"))
    await handle_event(end(pid, "u1", "in", "ANSWER", answered="5", number="200"))
    r = await rows()
    assert r[me["carol"]].disposition == "answered" and r[me["carol"]].answered_at is not None
    assert r[me["alice"]].disposition == "answered_elsewhere"
    assert answered.who("u1") is None  # forgotten after the End event


async def test_rows_owner_answered_and_unknown(admin, make_user):
    alice, carol, bob, pid = await setup(admin, make_user)
    me = await ids(admin)
    answered.note("u1", me["alice"])
    await handle_event(start(pid, "u1", "in", "200"))
    await handle_event(end(pid, "u1", "in", "ANSWER", answered="5", number="200"))
    r = await rows()
    assert r[me["alice"]].disposition == "answered" and r[me["carol"]].disposition == "answered_elsewhere"
    # nothing known about who answered: both keep "answered" (the previous behaviour)
    await handle_event(start(pid, "u2", "in", "200"))
    await handle_event(end(pid, "u2", "in", "ANSWER", answered="5", number="200"))
    assert {x.disposition for x in (await rows("u2")).values()} == {"answered"}
    # an unanswered call is not touched
    answered.note("u3", me["carol"])
    await handle_event(start(pid, "u3", "in", "200"))
    await handle_event(end(pid, "u3", "in", "NOANSWER", number="200"))
    assert {x.disposition for x in (await rows("u3")).values()} == {"missed"}
    h = (await carol.get("/api/history")).json()
    assert any(x["disposition"] == "answered_elsewhere" for x in h)


def test_dialplan_adds_the_uid_header_for_every_mode():
    for mode in ("off", "intercom"):
        dp = render_profiles([replace(conf(1), alert_info=mode)])["extensions_profiles.conf"]
        inb = dp[dp.index("[p1-in]") :]
        assert "Set(DD_UID=${UNIQUEID})" in inb and "X-DialDeck-Uid" in inb
        name = "dduid" if mode == "off" else "ddpre"
        assert f"b(p1-in^{name}^1)" in inb and f"exten => {name},1,GotoIf" in inb
        assert inb.index(f"exten => {name},1") < inb.index("Hangup()", inb.index(f"exten => {name},1"))
