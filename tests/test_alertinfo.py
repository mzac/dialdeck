"""Alert-Info / intercom pass-through, caller-ID privacy and contact flags (batch I3)."""

from dataclasses import replace
from pathlib import Path

import pytest

from backend import database, models_contactflags  # noqa: F401  (registers the table before create_all)
from backend.api.contactflags import router
from backend.asterisk.render import render_profiles
from backend.profiles import active_confs
from backend.schemas import validate_cid_prefix
from tests.test_render import conf, contexts

PROFILE = {"label": "Work", "server_host": "pbx.example.com", "username": "1001", "password": "pw-1001"}


def dialplan(*confs):
    return render_profiles(list(confs))["extensions_profiles.conf"]


def test_everything_off_is_unchanged():
    base = render_profiles([conf(1)])
    explicit = render_profiles([replace(conf(1), alert_info="off", cid_privacy="none", cid_prefix="")])
    assert base == explicit
    ctx = contexts(base["extensions_profiles.conf"])
    assert "ddpre" not in ctx["p1-in"] and "Alert-Info" not in ctx["p1-in"]
    assert "X-DialDeck-Privacy" not in ctx["p1-out"]
    assert "trust_id_outbound" not in base["pjsip_profiles.conf"]


@pytest.mark.parametrize("mode", ["ring", "intercom"])
def test_alert_info_is_filtered_truncated_and_local_to_the_profile(mode):
    ctx = contexts(dialplan(replace(conf(1), alert_info=mode), conf(2)))
    inb = ctx["p1-in"]
    # filtered by a whitelist (the `;` is escaped for the config parser), then cut to 128 characters
    assert r"Set(DD_AI=${FILTER(-A-Za-z0-9<>:\;=._/@,${PJSIP_HEADER(read,Alert-Info)})})" in inb
    assert r"Set(DD_CI=${FILTER(-A-Za-z0-9<>:\;=._/@,${PJSIP_HEADER(read,Call-Info)})})" in inb
    assert "Set(DD_AI=${DD_AI:0:128})" in inb and "Set(DD_CI=${DD_CI:0:128})" in inb
    assert "Dial(${TARGETS},45,b(p1-in^ddpre^1))" in inb
    assert "X-DialDeck-Alert-Info" in inb
    # profile 2 (off) never sees any of it
    other = ctx["p2-in"] + ctx["p2-out"]
    assert "Alert-Info" not in other and "ddpre" not in other and "DD_AI" not in other
    assert "p2" not in inb + ctx["p1-out"]
    # the handler exists only in the owner's pN-in and refuses any channel but its own browser leg
    assert "exten => ddpre,1,GotoIf" in inb and 'REGEX("^PJSIP/p1-web-"' in inb
    assert inb.index("exten => ddpre,1") < inb.index("Hangup()", inb.index("exten => ddpre,1"))
    assert "ddpre" not in ctx["p1-out"]


def test_header_values_cannot_inject_dialplan():
    """The raw header only ever sits inside FILTER(); nothing but the whitelist survives into DD_AI."""
    inb = contexts(dialplan(replace(conf(1), alert_info="intercom")))["p1-in"]
    raw = [ln for ln in inb.splitlines() if "PJSIP_HEADER(read," in ln]
    assert len(raw) == 2 and all("FILTER(" in ln for ln in raw)
    flt = raw[0].split("FILTER(")[1].split(",", 1)[0].replace("\\;", ";")
    for bad in (
        ",",
        "$",
        "{",
        "}",
        "[",
        "]",
        "(",
        ")",
        "&",
        "|",
        "\\",
        '"',
        "'",
        " ",
        "\n",
        "^",
        "!",
        "%",
        "#",
        "*",
        "+",
    ):
        assert bad not in flt
    # the only place the stored values are used is the handler's header copy
    uses = [ln for ln in inb.splitlines() if "${AI}" in ln or "${CI}" in ln]
    assert all("Set(PJSIP_HEADER(add,X-DialDeck-" in ln or "GotoIf" in ln for ln in uses)


@pytest.mark.parametrize("mode", ["off", "ring", "intercom"])
def test_special_extensions_stay_exact_in_every_context(mode):
    for body in contexts(dialplan(replace(conf(1), alert_info=mode, cid_privacy="header"))).values():
        for ext in ("h", "i", "t"):
            assert f"exten => {ext},1," in body


def test_privacy_header_mode():
    files = render_profiles([replace(conf(1), cid_privacy="header"), conf(2)])
    ctx = contexts(files["extensions_profiles.conf"])
    out = ctx["p1-out"]
    assert 'GotoIf($["${PJSIP_HEADER(read,X-DialDeck-Privacy)}"!="1"]?pvend)' in out
    assert "Set(CALLERID(pres)=prohib)" in out
    assert out.index("CALLERID(pres)") < out.index("n(go),Dial(")
    assert "Privacy" not in ctx["p2-out"]
    pj = files["pjsip_profiles.conf"]
    assert pj.count("trust_id_outbound=yes") == 1  # only the header-mode profile's upstream endpoint


def test_privacy_prefix_mode_applies_to_normal_numbers():
    out = contexts(dialplan(replace(conf(1), cid_privacy="prefix", cid_prefix="*67")))["p1-out"]
    assert "Set(DIALNUM=*67${DIALNUM})" in out
    assert "CALLERID(pres)" not in out
    assert out.index("Set(DIALNUM=*67") < out.index("n(go),Dial(")
    # no prefix configured: nothing rendered
    assert "X-DialDeck-Privacy" not in contexts(dialplan(replace(conf(1), cid_privacy="prefix")))["p1-out"]


@pytest.mark.parametrize("kw", [{"cid_privacy": "prefix", "cid_prefix": "*67"}, {"cid_privacy": "header"}])
def test_privacy_skips_emergency_numbers_with_open_policy_and_no_rules(kw):
    """Open policy + no dial rules renders no policy guard; the privacy block must still check for emergency numbers."""
    p = replace(conf(1), **kw)
    assert (
        not p.policy.enforcing
        and "n(go),Dial(" in contexts(dialplan(p))["p1-out"]
        and "?emerg)" not in contexts(dialplan(p))["p1-out"]
    )
    out = contexts(dialplan(p))["p1-out"]
    lines = out.splitlines()
    pv = next(i for i, ln in enumerate(lines) if "X-DialDeck-Privacy" in ln)
    act = next(i for i, ln in enumerate(lines) if "CALLERID(pres)=prohib" in ln or "Set(DIALNUM=*67" in ln)
    emerg = [i for i, ln in enumerate(lines) if "^(911|112|999|000)$" in ln and "?pvend)" in ln]
    chan = [i for i, ln in enumerate(lines) if "^PJSIP/p1-web-" in ln and "?pvend)" in ln]
    assert emerg and chan and max(emerg + chan) < pv < act < next(i for i, ln in enumerate(lines) if "n(go)," in ln)
    assert "${NUMBER}" in lines[emerg[0]] and "${DIALNUM}" in lines[emerg[0]]


def test_privacy_emergency_list_is_the_owners():
    from backend.asterisk.render import OutboundPolicy

    pol = OutboundPolicy(emergency_numbers=("100", "15"))
    out = contexts(dialplan(replace(conf(1), cid_privacy="header", policy=pol)))["p1-out"]
    assert "^(100|15)$" in out and "911" not in out


def test_privacy_block_sits_after_the_emergency_jump():
    from backend.asterisk.render import OutboundPolicy

    pol = OutboundPolicy(mode="blocklist", blocked_prefixes=("900",))
    out = contexts(dialplan(replace(conf(1), cid_privacy="header", policy=pol)))["p1-out"]
    assert out.index("?go)") < out.index("X-DialDeck-Privacy") < out.index("n(go),Dial(")


@pytest.mark.parametrize(
    "kw", [{"alert_info": "x"}, {"cid_privacy": "all"}, {"cid_privacy": "prefix", "cid_prefix": "a;b"}]
)
def test_render_refuses_unvalidated_values(kw):
    with pytest.raises(ValueError):
        render_profiles([replace(conf(1), **kw)])


@pytest.mark.parametrize("bad", ["abc", "*67\n", "1234567", "*6;7", "${X}", "+1"])
def test_prefix_validator_rejects(bad):
    with pytest.raises(ValueError):
        validate_cid_prefix(bad)


def test_prefix_validator_accepts():
    assert validate_cid_prefix(" *67 ") == "*67" and validate_cid_prefix("") == ""
    assert validate_cid_prefix("#31#") == "#31#"


def test_dialplan_functions_have_their_modules_loaded():
    modules = (Path(__file__).parent.parent / "backend/asterisk/templates/modules.conf").read_text()
    dp = dialplan(replace(conf(1), alert_info="intercom", cid_privacy="header"))
    for fn, mod in {
        "PJSIP_HEADER": "res_pjsip_header_funcs.so",
        "MASTER_CHANNEL": "func_channel.so",
        "Return": "app_stack.so",
    }.items():
        assert f"{fn}(" in dp and f"load => {mod}" in modules


async def test_settings_roundtrip_validation_and_isolation(make_user):
    alice, bob = await make_user("alice"), await make_user("bob")
    pid = (await alice.post("/api/profiles", json=PROFILE)).json()["id"]
    s = (await alice.get(f"/api/profiles/{pid}/settings")).json()
    assert (s["alert_info"], s["cid_privacy"], s["cid_prefix"]) == ("off", "none", "")
    r = await alice.put(f"/api/profiles/{pid}/settings", json={"alert_info": "intercom", "cid_privacy": "prefix"})
    assert r.status_code == 422  # a prefix is required in prefix mode
    r = await alice.put(f"/api/profiles/{pid}/settings", json={"cid_privacy": "prefix", "cid_prefix": "*67;"})
    assert r.status_code == 422
    r = await alice.put(f"/api/profiles/{pid}/settings", json={"alert_info": "bogus"})
    assert r.status_code == 422
    r = await alice.put(
        f"/api/profiles/{pid}/settings", json={"alert_info": "intercom", "cid_privacy": "prefix", "cid_prefix": "*67"}
    )
    assert r.status_code == 200 and r.json()["alert_info"] == "intercom" and r.json()["cid_prefix"] == "*67"
    # a client that omits the fields leaves them alone
    r = await alice.put(f"/api/profiles/{pid}/settings", json={"video": True})
    assert r.json()["alert_info"] == "intercom"
    # bob cannot read or change alice's line, and his own line is not affected
    assert (await bob.put(f"/api/profiles/{pid}/settings", json={"alert_info": "off"})).status_code == 404
    bid = (await bob.post("/api/profiles", json={**PROFILE, "username": "2002"})).json()["id"]
    async with database.SessionLocal() as db:
        confs = {c.id: c for c in await active_confs(db)}
    assert (confs[pid].alert_info, confs[pid].cid_privacy, confs[pid].cid_prefix) == ("intercom", "prefix", "*67")
    assert (confs[bid].alert_info, confs[bid].cid_privacy) == ("off", "none")
    ctx = contexts(render_profiles([confs[pid], confs[bid]])["extensions_profiles.conf"])
    assert f"p{bid}-" not in ctx[f"p{pid}-in"] + ctx[f"p{pid}-out"]
    assert "Alert-Info" not in ctx[f"p{bid}-in"] and "*67" not in ctx[f"p{bid}-out"]


async def test_contact_flags(make_user):
    from backend.main import app as _app

    alice, bob = await make_user("alice"), await make_user("bob")
    if not any(getattr(r, "path", "").startswith("/api/contact-flags") for r in _app.routes):
        n = len(_app.router.routes)
        _app.include_router(router)  # the integrator does this in main.py
        new = _app.router.routes[n:]
        del _app.router.routes[n:]
        _app.router.routes[:0] = new  # ahead of the SPA catch-all
    cid = (
        await alice.post("/api/contacts", json={"name": "Door", "numbers": [{"label": "sip", "number": "1998"}]})
    ).json()["id"]
    assert (await alice.get("/api/contact-flags")).json() == {}
    assert (await alice.put(f"/api/contact-flags/{cid}", json={"auto_answer": "muted"})).json() == {
        "auto_answer": "muted"
    }
    assert (await alice.get("/api/contact-flags")).json() == {str(cid): "muted"}
    assert (await alice.put(f"/api/contact-flags/{cid}", json={"auto_answer": "loud"})).status_code == 422
    assert (await bob.put(f"/api/contact-flags/{cid}", json={"auto_answer": "open"})).status_code == 404
    assert (await bob.get("/api/contact-flags")).json() == {}
    assert (await alice.get("/api/contact-flags")).json() == {str(cid): "muted"}
