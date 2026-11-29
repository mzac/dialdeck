"""Outbound policy (F2): rendering, isolation, escaping, validators, admin-only API, per-owner attachment."""

import pytest

from backend.asterisk.render import DialRules, OutboundPolicy, render_profiles, validate_policy
from tests.test_render import conf, contexts


def out_ctx(pol: OutboundPolicy | None, **kw) -> tuple[str, str]:
    p1 = conf(1, policy=pol, **kw) if pol else conf(1, **kw)
    ctx = contexts(render_profiles([p1, conf(2)])["extensions_profiles.conf"])
    return ctx["p1-out"], ctx["p2-out"]


def test_open_default_changes_nothing():
    a, b = out_ctx(None)
    assert "DD_EMERG" not in a and "deny" not in a
    assert "DD_EMERG" not in b and "?go" not in a and "okpol" not in a


def test_blocklist_checks_original_and_final_number_before_dial_in_own_context_only():
    a, b = out_ctx(OutboundPolicy("blocklist", blocked_prefixes=("+", "00", "011", "09xx")))
    assert "DD_EMERG" not in b and "deny" not in b
    assert '"^([+]|00|011|09[0-9][0-9])" ${NUMBER}' in a
    assert '"^([+]|00|011|09[0-9][0-9])" ${DIALNUM}' in a
    assert a.index("?bad") < a.index("${NUMBER})}]?deny") < a.index("DialDeckCallStart")
    assert a.index("${DIALNUM})}]?deny") < a.index("Dial(PJSIP/")
    assert "(deny)" in a and "PJSIPHangup(403)" in a


def test_allowlist_requires_match_and_emergency_bypasses_rules_and_policy():
    a, _ = out_ctx(
        OutboundPolicy("allowlist", allow_numbers=("1001", "15xx")), dial_rules=DialRules(plus_replacement="011")
    )
    assert '"^(1001|15[0-9][0-9])$" ${NUMBER}' in a and "?okpol:deny" in a
    assert '"^(911|112|999|000)$" ${NUMBER}' in a
    # emergency flag jumps straight to the Dial, over the dial rules
    assert a.index('"${DD_EMERG}"="1"]?go') < a.index("(drplus)") < a.index("(go),Dial(")
    # the final number is checked too (a rewrite by user settings must still be an allowed number)
    assert "${DIALNUM})}]?fok:deny" in a and a.index("?fok:deny") < a.index("(go),Dial(")


def test_emergency_skips_dial_rules_even_in_open_mode():
    a, _ = out_ctx(None, dial_rules=DialRules(outside_line_prefix="9"))
    assert '"${DD_EMERG}"="1"]?go' in a and "(go),Dial(" in a


def test_allowlist_empty_blocks_everything_but_emergency_and_echo():
    a, _ = out_ctx(OutboundPolicy("allowlist"))
    assert "Goto(deny)" in a and "?emerg" in a
    assert "exten => *7979,1,Answer()" in a  # echo test is its own exact extension, before the policy


def test_special_extensions_still_exact():
    a, _ = out_ctx(OutboundPolicy("allowlist"))
    assert "exten => h,1" in a and "exten => i,1,Hangup()" in a and "exten => t,1,Hangup()" in a


def test_transfer_path_goes_through_the_policy():
    a, _ = out_ctx(OutboundPolicy("allowlist", allow_numbers=("1001",)))
    # blind-transfer REFERs land in TRANSFER_CONTEXT=p1-out on the same catch-all extension, whose policy block
    # precedes the rec/xfer branch
    assert "set_var=TRANSFER_CONTEXT=p1-out" in render_profiles([conf(1)])["pjsip_profiles.conf"]
    assert a.index("(okpol)") < a.index("(xfer)") and a.index("(okpol)") < a.index("(rec)")


def test_custom_emergency_list():
    a, _ = out_ctx(OutboundPolicy("blocklist", blocked_prefixes=("1",), emergency_numbers=("911", "17")))
    assert '"^(911|17)$"' in a


@pytest.mark.parametrize(
    "bad",
    [
        {"mode": "x"},
        {"mode": "allowlist", "allow_numbers": ["1001)\nexten => x,1,System(id)"]},
        {"blocked_prefixes": ["0;"]},
        {"blocked_prefixes": ["${SHELL(id)}"]},
        {"blocked_prefixes": ["abc"]},
        {"blocked_prefixes": ["1" * 21]},
        {"allow_numbers": "1001"},
        {"allow_numbers": [1001]},
        {"emergency_numbers": []},
        {"emergency_numbers": ["9x1"]},
        {"emergency_numbers": ["1"]},
    ],
)
def test_validate_policy_rejects_injection(bad):
    with pytest.raises(ValueError):
        validate_policy(bad)


def test_render_refuses_unvalidated_policy():
    with pytest.raises(ValueError):
        render_profiles([conf(1, policy=OutboundPolicy("blocklist", blocked_prefixes=('0")}]\nexten=>x',)))])
    with pytest.raises(ValueError):
        render_profiles(
            [conf(1, policy=OutboundPolicy("blocklist", blocked_prefixes=("1",), emergency_numbers=("9)",)))]
        )


# ---- API --------------------------------------------------------------------------------------------------------


async def _uid(admin, name):
    return next(u["id"] for u in (await admin.get("/api/users")).json() if u["username"] == name)


async def test_defaults_and_admin_only(admin, make_user):
    bob = await make_user("bob")
    bid = await _uid(admin, "bob")
    r = await admin.get(f"/api/users/{bid}/policy")
    assert r.status_code == 200 and r.json()["mode"] == "open"
    assert r.json()["emergency_numbers"] == ["911", "112", "999", "000"]
    assert (await bob.get(f"/api/users/{bid}/policy")).status_code == 403
    assert (await bob.put(f"/api/users/{bid}/policy", json={"mode": "open"})).status_code == 403
    assert (await admin.get("/api/users/9999/policy")).status_code == 404
    assert (await admin.put("/api/users/9999/policy", json={"mode": "open"})).status_code == 404
    assert (await bob.get("/api/policy")).json()["restricted"] is False
    assert (await bob.get("/api/policy/presets")).status_code == 200


async def test_put_validates_and_user_sees_own_read_only(admin, make_user):
    bob = await make_user("bob")
    bid = await _uid(admin, "bob")
    bad = await admin.put(f"/api/users/{bid}/policy", json={"mode": "blocklist", "blocked_prefixes": ["0;x"]})
    assert bad.status_code == 422
    ok = await admin.put(
        f"/api/users/{bid}/policy", json={"mode": "allowlist", "allow_numbers": ["1001", "1001", " 1002 "]}
    )
    assert ok.status_code == 200 and ok.json()["allow_numbers"] == ["1001", "1002"]
    mine = (await bob.get("/api/policy")).json()
    assert mine["restricted"] is True and mine["mode"] == "allowlist"
    assert (await bob.put("/api/policy", json={"mode": "open"})).status_code == 405


async def test_policy_attached_only_to_owners_profiles(admin, make_user):
    from backend import database
    from backend.profiles import active_confs
    from tests.conftest import PROFILE

    bob = await make_user("bob")
    carol = await make_user("carol")
    pb = (await bob.post("/api/profiles", json=PROFILE)).json()["id"]
    pc = (await carol.post("/api/profiles", json={**PROFILE, "username": "1003"})).json()["id"]
    bid = await _uid(admin, "bob")
    await admin.put(f"/api/users/{bid}/policy", json={"mode": "blocklist", "blocked_prefixes": ["00"]})
    async with database.SessionLocal() as db:
        by = {c.id: c for c in await active_confs(db)}
    assert by[pb].policy.mode == "blocklist" and by[pc].policy.mode == "open"
