"""Call screening (batch C3): rendering is per profile and injection-safe, the API is per user."""

import re

import pytest
from sqlalchemy import select

from backend import database
from backend.api import history
from backend.asterisk.render import Screening, render_profiles, validate_screening
from backend.models import CallRecord
from backend.models_screening import load_screening
from tests.test_render import conf, contexts
from tests.conftest import PROFILE


def inbound(*profiles) -> dict[str, str]:
    return contexts(render_profiles(list(profiles))["extensions_profiles.conf"])


def scr(**kw) -> Screening:
    return validate_screening(kw)


def test_no_rules_renders_exactly_as_before():
    plain = render_profiles([conf(1)])["extensions_profiles.conf"]
    assert "SCID" not in plain and "DialDeckScreen" not in plain
    assert render_profiles([conf(1, screening=Screening())])["extensions_profiles.conf"] == plain
    # bypass numbers alone are not a rule
    assert render_profiles([conf(1, screening=scr(bypass=["5551234"]))])["extensions_profiles.conf"] == plain


def test_blocked_digits_only_in_the_owners_contexts():
    a = conf(1, screening=scr(blocked=["15551234567", "900*", "4242"]))
    b = conf(2)
    c = conf(3, screening=scr(blocked=["7778889999"]))
    ctx = inbound(a, b, c)
    assert "15551234567" in ctx["p1-in"] and "4242" in ctx["p1-in"]
    for name in ("p1-out", "p2-in", "p2-out", "p3-out", "p3-in"):
        assert "15551234567" not in ctx[name] and "4242" not in ctx[name]
    assert "7778889999" in ctx["p3-in"] and "7778889999" not in ctx["p1-in"]
    assert "SCID" not in ctx["p2-in"]


def test_blocked_matching_rules_and_603():
    ctx = inbound(conf(1, screening=scr(blocked=["15551234567", "900*", "4242"])))["p1-in"]
    assert '"${SCID:-11}"="15551234567"' in ctx  # >= 10 digits: same number, or a longer international form
    assert "Set(SCD0=15551234567)" in ctx and "${SCD0:-${LEN(${SCID})}}" in ctx  # caller dialled the national form
    assert '"${SCID:0:3}"="900"' in ctx  # prefix
    assert '"${SCID}"="4242"' in ctx  # short: exact
    blk = ctx.split("(scblk)")[1].split("(scok)")[0]
    assert "Reason: blocked" in blk and "PJSIPHangup(603)" in blk and "Dial(" not in blk
    # screening runs before the call is marked as recorded, so `h` does not log it as missed
    assert ctx.index("(scok)") < ctx.index("Set(DD_REC=1)")
    assert ctx.index("SCID") < ctx.index("Set(DD_REC=1)")


def test_special_extensions_stay_exact_and_isolated():
    ctx = inbound(
        conf(
            1,
            screening=scr(
                blocked=["12345"],
                anonymous="reject",
                quiet_enabled=True,
                quiet=[{"days": [0], "start": "22:00", "end": "06:00"}],
                timezone="Europe/Berlin",
            ),
        ),
        conf(2),
    )
    for name in ("p1-in", "p2-in"):
        assert "exten => h,1,GotoIf" in ctx[name]
        assert "exten => i,1,Hangup()" in ctx[name] and "exten => t,1,Hangup()" in ctx[name]
    for body in ctx.values():
        assert "include" not in body.lower()
        for target in re.findall(r"Goto(?:If|IfTime)?\(([^)]*)\)", body):
            assert "," not in target.split("?")[-1], target  # label only, never a cross-context jump
    assert "p2-" not in ctx["p1-in"]


def test_anonymous_policies():
    rej = inbound(conf(1, screening=scr(anonymous="reject")))["p1-in"]
    assert '"${SCID}"=""]?scanon' in rej and '"${SCNAME}"="anonymous"' in rej and '"${SCNAME}"="restricted"' in rej
    assert "FILTER(a-z" in rej
    assert "Reason: anonymous" in rej and "PJSIPHangup(603)" in rej.split("(scanon)")[1].split("(scok)")[0]
    sil = inbound(conf(1, screening=scr(anonymous="silence")))["p1-in"]
    assert "Busy()" in sil.split("(scanon)")[1].split("(scok)")[0]
    assert "scanon" not in inbound(conf(1, screening=scr(blocked=["12345"])))["p1-in"]


def test_quiet_hours_use_timezone_overnight_split_and_486():
    s = scr(
        quiet_enabled=True, timezone="America/New_York",
        quiet=[{"days": [0, 4], "start": "22:00", "end": "07:00"}, {"days": [5], "start": "09:00", "end": "12:30"}],
        bypass=["5551234567"],
    )  # fmt: skip
    ctx = inbound(conf(1, screening=s))["p1-in"]
    assert "GotoIfTime(22:00-23:59,mon,*,*,America/New_York?scquiet)" in ctx
    assert "GotoIfTime(00:00-06:59,tue,*,*,America/New_York?scquiet)" in ctx
    assert "GotoIfTime(22:00-23:59,fri,*,*,America/New_York?scquiet)" in ctx
    assert "GotoIfTime(00:00-06:59,sat,*,*,America/New_York?scquiet)" in ctx
    assert "GotoIfTime(09:00-12:29,sat,*,*,America/New_York?scquiet)" in ctx
    q = ctx.split("(scquiet)")[1].split("(scok)")[0]
    assert "Reason: quiet" in q and "Busy()" in q
    # the bypass check precedes every time check
    assert ctx.index('"${SCID:-10}"="5551234567"') < ctx.index("GotoIfTime")
    # disabled schedule renders nothing
    assert (
        "GotoIfTime"
        not in inbound(
            conf(
                1,
                screening=scr(
                    quiet_enabled=False, quiet=[{"days": [0], "start": "01:00", "end": "02:00"}], blocked=["12345"]
                ),
            )
        )["p1-in"]
    )


@pytest.mark.parametrize(
    "bad",
    ["1;Dial(PJSIP/x)", "12\n;34", "${EXTEN}123", "123,456", "12", "abc123", "1" * 31, "123*4", ""],
)
def test_block_entries_reject_injection(bad):
    with pytest.raises(ValueError):
        scr(blocked=[bad])


def test_other_inputs_rejected():
    for kw in (
        {"timezone": "Not/AZone"},
        {"timezone": "UTC;System(x)"},
        {"timezone": "Europe/Berlin\n"},
        {"anonymous": "reject\nHangup()"},
        {"bypass": ["12;3"]},
        {"quiet_enabled": True, "quiet": [{"days": [7], "start": "01:00", "end": "02:00"}]},
        {"quiet_enabled": True, "quiet": [{"days": [1], "start": "1:00", "end": "02:00"}]},
        {"quiet_enabled": True, "quiet": [{"days": [1], "start": "01:00", "end": "01:00"}]},
        {"quiet_enabled": True, "quiet": [{"days": [1], "start": "01:00,mon", "end": "02:00"}]},
    ):
        with pytest.raises(ValueError):
            scr(**kw)


def test_render_refuses_unvalidated_screening():
    with pytest.raises(ValueError):
        render_profiles([conf(1, screening=Screening(blocked=("1;Dial(x)",)))])
    with pytest.raises(ValueError):
        render_profiles([conf(1, screening=Screening(blocked=("123",), timezone="UTC\nexten=x"))])
    with pytest.raises(ValueError):
        render_profiles([conf(1, screening=Screening(quiet=((1, "01:00", "02:00;x"),)))])


# ---- API ---------------------------------------------------------------------------------------------------------


async def test_block_list_crud_is_per_user(admin, make_user):
    bob = await make_user("bob")
    r = await admin.post("/api/screening/blocked", json={"number": "+1 (555) 123-4567", "label": "Spam"})
    assert r.status_code == 201 and r.json()["number"] == "15551234567"
    bid = r.json()["id"]
    again = await admin.post("/api/screening/blocked", json={"number": "15551234567"})
    assert again.status_code == 201 and again.json()["id"] == bid
    assert [b["number"] for b in (await admin.get("/api/screening")).json()["blocked"]] == ["15551234567"]
    assert (await bob.get("/api/screening")).json()["blocked"] == []
    assert (await bob.delete(f"/api/screening/blocked/{bid}")).status_code == 404
    assert (await admin.delete(f"/api/screening/blocked/{bid}")).status_code == 204
    assert (await admin.delete(f"/api/screening/blocked/{bid}")).status_code == 404


async def test_block_rejects_bad_numbers_and_caps(admin, monkeypatch):
    for bad in ("1;Dial(x)", "12", "x" * 70, "${X}1234"):
        assert (await admin.post("/api/screening/blocked", json={"number": bad})).status_code == 422
    import backend.api.screening as api

    monkeypatch.setattr(api, "MAX_BLOCKED", 2)
    assert (await admin.post("/api/screening/blocked", json={"number": "1000"})).status_code == 201
    assert (await admin.post("/api/screening/blocked", json={"number": "2000"})).status_code == 201
    assert (await admin.post("/api/screening/blocked", json={"number": "3000"})).status_code == 400


async def test_prefs_validation_and_ownership(admin, make_user):
    bob = await make_user("bob")
    good = {
        "anonymous": "reject", "quiet_enabled": True, "timezone": "Europe/Berlin", "bypass_favorites": False,
        "quiet": [{"days": [0, 1], "start": "22:00", "end": "07:00"}],
    }  # fmt: skip
    r = await admin.put("/api/screening/prefs", json=good)
    assert r.status_code == 200 and r.json()["anonymous"] == "reject" and r.json()["quiet"][0]["days"] == [0, 1]
    assert (await admin.get("/api/screening")).json()["prefs"]["timezone"] == "Europe/Berlin"
    assert (await bob.get("/api/screening")).json()["prefs"]["anonymous"] == "allow"
    assert (await admin.put("/api/screening/prefs", json={**good, "timezone": "Mars/Base"})).status_code == 422
    assert (await admin.put("/api/screening/prefs", json={**good, "anonymous": "x"})).status_code == 422
    too_many = [{"days": [0], "start": "01:00", "end": "02:00"}] * 8
    assert (await admin.put("/api/screening/prefs", json={**good, "quiet": too_many})).status_code == 422
    # bypass contacts must be the caller's own
    c = await admin.post(
        "/api/contacts", json={"name": "Mum", "numbers": [{"label": "mobile", "number": "555 123 4567"}]}
    )
    assert c.status_code == 201, c.text
    cid = c.json()["id"]
    assert (await bob.put("/api/screening/prefs", json={"bypass_contacts": [cid]})).status_code == 400
    assert (await admin.put("/api/screening/prefs", json={**good, "bypass_contacts": [cid]})).status_code == 200


async def test_load_screening_is_scoped_to_owner(admin, make_user):
    bob = await make_user("bob")
    await admin.post("/api/screening/blocked", json={"number": "5550001111"})
    await bob.post("/api/screening/blocked", json={"number": "5550002222"})
    await admin.post("/api/favorites", json={"name": "Fav", "number": "5559998888"})
    await admin.put(
        "/api/screening/prefs",
        json={"quiet_enabled": True, "timezone": "UTC", "quiet": [{"days": [0], "start": "01:00", "end": "02:00"}]},
    )
    me = (await admin.get("/api/auth/me")).json()["id"]
    them = (await bob.get("/api/auth/me")).json()["id"]
    async with database.SessionLocal() as db:
        out = await load_screening(db, {me, them})
    assert out[me].blocked == ("5550001111",) and out[me].bypass == ("5559998888",)
    assert out[them].blocked == ("5550002222",) and out[them].bypass == ()


# ---- history -----------------------------------------------------------------------------------------------------


async def test_screened_calls_are_recorded_but_never_missed(admin):
    pid = (await admin.post("/api/profiles", json=PROFILE)).json()["id"]
    for i, reason in enumerate(("blocked", "anonymous", "quiet")):
        await history.handle_event(
            {"UserEvent": "DialDeckScreen", "Profile": str(pid), "Uniqueid": f"u{i}", "Direction": "in",
             "Number": "5551230000", "Name": "Spam%20Bot", "Reason": reason}
        )  # fmt: skip
    await history.handle_event({"UserEvent": "DialDeckScreen", "Profile": str(pid), "Uniqueid": "x", "Reason": "bogus"})
    rows = (await admin.get("/api/history")).json()
    assert sorted(r["disposition"] for r in rows) == ["blocked", "quiet", "screened"]
    assert rows[0]["remote_name"] == "Spam Bot" and rows[0]["direction"] == "in"
    assert (await admin.get("/api/history/unseen?since=0")).json() == {"missed": 0}
    async with database.SessionLocal() as db:
        assert len((await db.scalars(select(CallRecord))).all()) == 3


def test_short_entries_are_exact_only_and_long_ones_match_national_and_international():
    ctx = inbound(conf(1, screening=scr(blocked=["5551234", "5551234567", "15551234567"])))["p1-in"]
    assert '"${SCID}"="5551234"' in ctx and "${SCID:-7}" not in ctx  # a 7-digit entry never blocks by suffix
    assert '"${SCID:-10}"="5551234567"' in ctx  # +1 555... also matches the national entry
    assert "Set(SCD2=15551234567)" in ctx  # the national caller matches the +1 entry


def test_quiet_window_ends_are_inclusive_and_midnight_is_handled():
    s = scr(
        quiet_enabled=True,
        quiet=[{"days": [0], "start": "22:00", "end": "00:00"}, {"days": [1], "start": "00:00", "end": "00:01"}],
    )
    assert s.quiet == ((0, "22:00", "23:59"), (1, "00:00", "00:00"))


async def test_load_screening_keeps_the_block_list_when_bypass_is_bad(admin):
    from backend.models import Favorite

    await admin.post("/api/screening/blocked", json={"number": "5550001111"})
    await admin.put(
        "/api/screening/prefs",
        json={"quiet_enabled": True, "timezone": "UTC", "quiet": [{"days": [0], "start": "01:00", "end": "02:00"}]},
    )
    me = (await admin.get("/api/auth/me")).json()["id"]
    async with database.SessionLocal() as db:
        db.add_all([Favorite(owner_id=me, name="x", number="9" * 40, position=0)])
        db.add_all([Favorite(owner_id=me, name=f"f{i}", number=f"555{i:07d}", position=i + 1) for i in range(1100)])
        await db.commit()
        out = await load_screening(db, {me})
    s = out[me]  # not fail-open: the block list survives, bypass is trimmed to the budget, the 40-digit one dropped
    assert s.blocked == ("5550001111",) and len(s.bypass) == 999 and "9" * 40 not in s.bypass
