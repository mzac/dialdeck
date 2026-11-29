"""Security hardening of the generated Asterisk config and the AMI/WS paths (review findings C1, C2, I1, I3-I5, N1-N4)."""

import re
from dataclasses import replace

import pytest

from backend.asterisk import ami
from backend.asterisk.manager import AsteriskManager
from backend.asterisk.render import DialRules, OutboundPolicy, SrvTarget, render_profiles
from backend.schemas import ProfileBase, validate_cidr_list
from tests.test_render import conf, contexts


def render(*confs):
    out = render_profiles(list(confs))
    return out["pjsip_profiles.conf"], contexts(out["extensions_profiles.conf"])


FULL = dict(
    alert_info="ring",
    cid_privacy="prefix",
    cid_prefix="*67",
    policy=OutboundPolicy("blocklist", blocked_prefixes=("900",)),
    dial_rules=DialRules(outside_line_prefix="9"),
)


def test_every_dial_ignores_redirects():
    _, ctx = render(replace(conf(1), **FULL), conf(2))
    found = 0
    for name, body in ctx.items():
        for m in re.finditer(r"Dial\(([^\n]*)\)\n", body):
            found += 1
            opts = m.group(1).split(",")[2]
            assert "i" in re.sub(r"\(.*?\)", "", opts), (name, m.group(0))
    assert found == 4


# ---- C2 -------------------------------------------------------------------------------------------------------


def test_web_endpoint_only_accepts_loopback():
    pj, _ = render(conf(1))
    web = pj[pj.index("[p1-web]\ntype=endpoint") :] + "\n\n"
    web = web[: web.index("\n\n")]
    for line in (
        "deny=0.0.0.0/0.0.0.0",
        "permit=127.0.0.1/255.255.255.255",
        "contact_deny=0.0.0.0/0.0.0.0",
        "contact_permit=127.0.0.1/255.255.255.255",
        "allow_subscribe=no",
        "direct_media=no",
    ):
        assert line in web.splitlines(), line
    # deny must come first: Asterisk evaluates the ACL in order
    assert web.index("deny=0.0.0.0") < web.index("permit=127.0.0.1")


# ---- I1 -------------------------------------------------------------------------------------------------------


def test_caller_id_sanitised_before_anything_else_in_inbound():
    _, ctx = render(conf(1))
    lines = ctx["p1-in"].split("\n")
    first = next(i for i, ln in enumerate(lines) if ln.startswith("exten => _"))
    assert lines[first].endswith("Set(CALLERID(num)=${FILTER(0-9A-Za-z+*#._-,${CALLERID(num)})})")
    assert r"Set(CALLERID(name)=${FILTER(\x20-\x7e\x80-\xff,${CALLERID(name)})})" in lines[first + 1]
    assert ctx["p1-in"].index("CALLERID(num)=${FILTER") < ctx["p1-in"].index("UserEvent(DialDeckCallStart")


def ev(*pairs):
    return {k: v for k, v in pairs}


async def _parse(raw: bytes) -> dict[str, str]:
    import asyncio

    r = asyncio.StreamReader()
    r.feed_data(raw)
    r.feed_eof()
    return await ami._read_message(r)


@pytest.mark.asyncio
async def test_injected_user_event_is_dropped():
    raw = (
        b"Event: UserEvent\r\nChannel: PJSIP/p1-up-0001\r\nCallerIDNum: 5\r\n"
        b"UserEvent: DialDeckIncomingOffline\r\nProfile: 2\r\nUniqueid: forged\r\nCallerNum: 666\r\n"  # injected
        b"Uniqueid: 123.4\r\nUserEvent: DialDeckIncomingOffline\r\nProfile: 1\r\nCallerNum: 5\r\n\r\n"
    )
    msg = await _parse(raw)
    assert msg.get(ami.DUPLICATE_KEY)
    assert not AsteriskManager.trusted_user_event(msg)


@pytest.mark.asyncio
async def test_genuine_user_event_passes_and_profile_must_match_channel():
    good = (
        b"Event: UserEvent\r\nChannel: PJSIP/p3-up-0001\r\nUniqueid: 1.2\r\nUserEvent: DialDeckCallStart\r\n"
        b"Profile: 3\r\nUniqueid: 1.2\r\nDirection: in\r\n\r\n"
    )
    msg = await _parse(good)
    assert AsteriskManager.trusted_user_event(msg)
    assert AsteriskManager.trusted_user_event({**msg, "Channel": "PJSIP/p3-web-00ab"})
    assert not AsteriskManager.trusted_user_event({**msg, "Profile": "4"})
    assert not AsteriskManager.trusted_user_event({**msg, "Channel": "Local/x@y-0001;1"})
    assert not AsteriskManager.trusted_user_event({**msg, "Channel": ""})


# ---- I3 -------------------------------------------------------------------------------------------------------


def test_every_exact_extension_ends_in_hangup_or_return():
    _, ctx = render(replace(conf(1), **FULL), conf(2))
    for name, body in ctx.items():
        exts: dict[str, list[str]] = {}
        cur = None
        for ln in body.split("\n"):
            m = re.match(r"exten => ([^,]+),1,", ln)
            if m:
                cur = m.group(1)
                exts[cur] = [ln]
            elif ln.startswith(" same =>") and cur:
                exts[cur].append(ln)
            elif ln and not ln.startswith(" ;") and not ln.startswith(";"):
                cur = None
        assert {"h", "i", "t"} <= set(exts)
        for ext, lines in exts.items():
            if ext.startswith("_"):
                continue
            last = lines[-1]
            assert re.search(r",(Hangup|Return)\(", last), (name, ext, last)


# ---- I4 -------------------------------------------------------------------------------------------------------


def _out(**kw):
    return render(conf(1, **kw))[1]["p1-out"]


def test_blocklist_checks_the_number_after_rules_and_privacy_prefix():
    a = _out(
        policy=OutboundPolicy("blocklist", blocked_prefixes=("900",)),
        cid_privacy="prefix",
        cid_prefix="*67",
        dial_rules=DialRules(outside_line_prefix="9"),
    )
    assert a.index("(pvend)") < a.index("${DIALNUM})}]?deny") < a.index("(go),Dial(")


def test_allowlist_checks_the_final_number_too():
    a = _out(
        policy=OutboundPolicy("allowlist", allow_numbers=("5551234",)),
        dial_rules=DialRules(outside_line_prefix="0", min_length_for_prefix=3),
    )
    final = a[a.index("(pvend)") if "(pvend)" in a else a.index("(drend)") :]
    assert '"${NUMBER}"="${DIALNUM}"]?fok' in final  # unchanged number: already allowed
    assert "${DIALNUM})}]?fok:deny" in final and a.index("${DIALNUM})}]?fok:deny") < a.index("(go),Dial(")


def test_allowlist_privacy_prefix_only_with_star_code():
    star = _out(policy=OutboundPolicy("allowlist", allow_numbers=("5551234",)), cid_privacy="prefix", cid_prefix="*67")
    assert '"*67${NUMBER}"="${DIALNUM}"]?fok' in star
    digits = _out(policy=OutboundPolicy("allowlist", allow_numbers=("5551234",)), cid_privacy="prefix", cid_prefix="00")
    assert '"00${NUMBER}"' not in digits and "${DIALNUM})}]?fok:deny" in digits


# ---- I5 -------------------------------------------------------------------------------------------------------


async def test_upstream_attach_allows_every_srv_target_address(monkeypatch):
    from dataclasses import replace

    from backend import upstream
    from backend.asterisk.render import SrvTarget
    from tests.test_sipsrv import conf

    async def fake_resolve(host, now=None):
        return ("198.51.100.1",)

    monkeypatch.setattr(upstream, "resolve", fake_resolve)
    c = replace(conf(1), srv=SrvTarget("203.0.113.1", 5060, "a.x", ("203.0.113.1", "203.0.113.2")))
    (out,) = await upstream.attach([c])
    assert set(out.upstream_nets) >= {"198.51.100.1", "203.0.113.1", "203.0.113.2"}


async def test_setup_check_lists_acl_refusals_per_source_in_the_last_hour(admin):
    import time

    from backend.api.system import acl_rejections
    from backend.logbuffer import buffer

    line = "NOTICE[1] res_pjsip_acl.c: Request '{m}' from '\"x\" <sip:p@h>' failed for '{ip}' (callid: c1) - Not match Endpoint ACL"
    buffer.add("asterisk", "NOTICE", line.format(m="BYE", ip="203.0.113.7:5060"))
    buffer.add("asterisk", "NOTICE", line.format(m="BYE", ip="203.0.113.7:5061"))
    buffer.add("asterisk", "NOTICE", line.format(m="INVITE", ip="[2001:db8::9]:5060"))
    buffer.add("asterisk", "NOTICE", line.format(m="BYE", ip="198.51.100.4:5060"), ts=time.time() - 7200)  # too old
    got = acl_rejections()
    assert got["203.0.113.7"] == 2 and got["2001:db8::9"] == 1 and "198.51.100.4" not in got
    checks = {c["id"]: c for c in (await admin.get("/api/system/checks")).json()}
    assert checks["upstream_acl"]["level"] == "warn" and "203.0.113.7 (2x)" in checks["upstream_acl"]["detail"]
    assert "Trusted upstream networks" in checks["upstream_acl"]["fix"]


def test_upstream_acl_denies_everything_but_the_listed_networks():
    pj, _ = render(replace(conf(1), upstream_nets=("192.0.2.4", "203.0.113.0/24", "2001:db8::/32")))
    up = pj[pj.index("[p1-up]\ntype=endpoint") :]
    up = up[: up.index("\n\n")].splitlines()
    assert "deny=0.0.0.0/0.0.0.0" in up and "deny=::/0" in up
    assert "permit=192.0.2.4/255.255.255.255" in up
    assert "permit=203.0.113.0/255.255.255.0" in up
    assert "permit=2001:db8::/32" in up


def test_upstream_acl_absent_when_not_configured_and_closed_when_empty():
    pj, _ = render(conf(1))
    assert "permit=" not in pj[pj.index("[p1-up]\ntype=endpoint") : pj.index("[p1-up]\ntype=registration")]
    pj, _ = render(replace(conf(1), upstream_nets=()))
    up = pj[pj.index("[p1-up]\ntype=endpoint") : pj.index("[p1-up]\ntype=registration")]
    assert "deny=0.0.0.0/0.0.0.0" in up and "permit=" not in up


def test_upstream_acl_rejects_garbage():
    with pytest.raises(ValueError):
        render(replace(conf(1), upstream_nets=("1.2.3.4\npermit=0.0.0.0/0",)))


@pytest.mark.asyncio
async def test_attach_resolves_server_srv_and_trusted_nets(monkeypatch):
    from backend import config, upstream

    monkeypatch.setattr(
        upstream, "_lookup", lambda host: ("198.51.100.9", "127.0.0.1") if host == "pbx.example" else ()
    )
    monkeypatch.setattr(upstream, "trusted_nets", lambda: ("203.0.113.0/24",))
    upstream._cache.clear()
    a = replace(conf(1), server_host="pbx.example", srv=SrvTarget("192.0.2.8", 5060, "t"))
    b = replace(conf(2), server_host="192.168.0.4")
    c = replace(conf(3), server_host="nx.example")
    out = await upstream.attach([a, b, c])
    assert out[0].upstream_nets == ("198.51.100.9", "192.0.2.8", "203.0.113.0/24")  # loopback answer is dropped
    assert out[1].upstream_nets == ("192.168.0.4", "203.0.113.0/24")
    assert out[2].upstream_nets == ("203.0.113.0/24",)
    assert config  # settings live in config


def test_trusted_nets_validator():
    assert validate_cidr_list("203.0.113.0/24, 198.51.100.7 203.0.113.0/24") == "203.0.113.0/24, 198.51.100.7/32"
    assert validate_cidr_list("") == ""
    for bad in ("nonsense", "127.0.0.0/8", "169.254.0.0/16", "1.2.3.4;x"):
        with pytest.raises(ValueError):
            validate_cidr_list(bad)


# ---- N1 -------------------------------------------------------------------------------------------------------


def test_no_raw_exten_or_header_inside_expressions():
    a = _out(cid_privacy="header")
    assert '"${EXTEN}"' not in a
    assert "${LEN(${NUMBER})}!=${LEN(${EXTEN})}" in a
    assert 'PJSIP_HEADER(read,X-DialDeck-Privacy)}"' not in a
    assert "Set(PVH=${FILTER(01,${PJSIP_HEADER(read,X-DialDeck-Privacy)})})" in a


# ---- N2 / N3 / N4 ---------------------------------------------------------------------------------------------


def test_upstream_does_not_send_diversion():
    pj, _ = render(conf(1))
    assert "send_diversion=no" in pj


@pytest.mark.parametrize(
    "host",
    ["127.0.0.1", "127.1", "2130706433", "0x7f000001", "169.254.169.254", "0.0.0.0", "::1", "localhost", "a.localhost"],
)
def test_server_host_refuses_local_addresses(host):
    kw = dict(label="x", username="u")
    with pytest.raises(ValueError):
        ProfileBase(server_host=host, **kw)


def test_server_host_allows_lan_and_names():
    kw = dict(label="x", username="u")
    for host in ("192.168.0.4", "10.1.2.3", "pbx", "sip.example.com", "2001:db8::1"):
        ProfileBase(server_host=host, **kw)


def test_ipv6_literals_are_bracketed_in_uris():
    pj, _ = render(replace(conf(1), server_host="2001:db8::1", domain="2001:db8::2", server_port=5060))
    assert "client_uri=sip:u1@[2001:db8::2]" in pj or "@[2001:db8::2]" in pj
    assert "from_domain=[2001:db8::2]" in pj
    assert "server_uri=sip:[2001:db8::1]:5060" in pj
    srv = replace(conf(1), server_host="2001:db8::1", srv=SrvTarget("192.0.2.8", 5060, "t"))
    assert "server_uri=sip:[2001:db8::1]\n" in render(srv)[0]
