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


def test_proxy_reports_the_uid_only_on_a_2xx():
    seen = []
    g = ReplacesGuard(on_answer=seen.append)
    g.from_asterisk(invite_from_asterisk("c1"))
    g.from_browser(reply_from_browser("c1", "180 Ringing"))
    assert seen == []
    g.from_browser(reply_from_browser("c1", "200 OK"))
    g.from_browser(reply_from_browser("c1", "200 OK"))  # retransmission: reported once
    assert seen == ["1700000000.5"]


def test_no_header_or_no_callback_is_harmless():
    seen = []
    g = ReplacesGuard(on_answer=seen.append)
    g.from_asterisk(invite_from_asterisk("c2", uid=None))
    g.from_browser(reply_from_browser("c2", "200 OK"))
    assert seen == []
    g = ReplacesGuard()
    g.from_asterisk(invite_from_asterisk("c3"))
    g.from_browser(reply_from_browser("c3", "200 OK"))  # no callback: nothing happens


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
