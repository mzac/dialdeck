"""Generated Asterisk config: isolation between profiles, escaping, codec rules."""

import re
from pathlib import Path

import pytest

from backend.asterisk.render import (
    ECHO_TEST_EXTEN,
    DialRules,
    ProfileConf,
    Runtime,
    esc,
    render_base,
    render_profiles,
    validate_rules,
)


def conf(pid: int, **kw) -> ProfileConf:
    base = dict(
        id=pid,
        server_host=f"pbx{pid}.example.com",
        server_port=5060,
        transport="udp",
        username=f"10{pid:02d}",
        auth_username="",
        password=f"secret-{pid}",
        domain="",
        display_name=f"User {pid}",
        codecs=["ulaw", "alaw"],
        expiry=3600,
        web_password=f"web-{pid}",
    )
    base.update(kw)
    return ProfileConf(**base)


def contexts(dialplan: str) -> dict[str, str]:
    """Split a dialplan into {context: body}."""
    out, current = {}, None
    for line in dialplan.splitlines():
        m = re.match(r"^\[([^\]]+)\]", line)
        if m:
            current = m.group(1)
            out[current] = ""
        elif current:
            out[current] += line + "\n"
    return out


def sections(pjsip: str) -> list[tuple[str, dict[str, str]]]:
    out: list[tuple[str, dict[str, str]]] = []
    for line in pjsip.splitlines():
        line = line.strip()
        if not line or line.startswith(";"):
            continue
        m = re.match(r"^\[([^\]]+)\]$", line)
        if m:
            out.append((m.group(1), {}))
        else:
            k, _, v = line.partition("=")
            out[-1][1][k.strip()] = v.strip()
    return out


def test_profile_a_cannot_reach_profile_b_trunk():
    files = render_profiles([conf(1), conf(2)])
    ctx = contexts(files["extensions_profiles.conf"])
    assert set(ctx) == {"p1-out", "p1-in", "p2-out", "p2-in"}
    # outbound context of A only dials A's upstream, never B's
    assert "@p1-up" in ctx["p1-out"] and "p2-" not in ctx["p1-out"]
    assert "@p2-up" in ctx["p2-out"] and "p1-" not in ctx["p2-out"]
    # inbound on A's trunk only rings A's browser
    assert "PJSIP_DIAL_CONTACTS(p1-web)" in ctx["p1-in"] and "p2-" not in ctx["p1-in"]
    # no includes, and gotos only jump to labels inside the same context
    for body in ctx.values():
        assert "include" not in body.lower()
        for target in re.findall(r"Goto(?:If)?\(([^)]*)\)", body):
            assert "," not in target.split("?")[-1], target

    eps = {name: kv for name, kv in sections(files["pjsip_profiles.conf"]) if kv.get("type") == "endpoint"}
    assert eps["p1-web"]["context"] == "p1-out"
    assert eps["p2-web"]["context"] == "p2-out"
    assert eps["p1-up"]["context"] == "p1-in"
    assert eps["p2-up"]["context"] == "p2-in"


def test_outbound_dial_only_uses_filtered_number():
    """`&` or `,` in the dialled extension must never reach Dial() (extra targets / options)."""
    ctx = contexts(render_profiles([conf(1)])["extensions_profiles.conf"])["p1-out"]
    assert "FILTER(0-9A-Za-z+*#,${EXTEN})" in ctx
    assert "Dial(PJSIP/${DIALNUM}@p1-up" in ctx and "Dial(PJSIP/${EXTEN}" not in ctx
    assert "Set(DIALNUM=${NUMBER})" in ctx
    assert "${LEN(${NUMBER})}!=${LEN(${EXTEN})}]?bad" in ctx


def test_upstream_endpoint_not_identified_by_username():
    eps = {
        n: kv for n, kv in sections(render_profiles([conf(1)])["pjsip_profiles.conf"]) if kv.get("type") == "endpoint"
    }
    assert eps["p1-up"]["identify_by"] == "ip"


def test_tcp_profile_uses_tcp_uris():
    out = render_profiles([conf(1, transport="tcp")])["pjsip_profiles.conf"]
    assert "server_uri=sip:pbx1.example.com:5060;transport=tcp" in out
    assert "contact=sip:pbx1.example.com:5060;transport=tcp" in out
    assert "transport=transport-tcp" in out


def test_hangup_extension_never_dials():
    """`h` would match the catch-all pattern and re-run Dial() on hang-up without an exact match."""
    ctx = contexts(render_profiles([conf(1)])["extensions_profiles.conf"])
    for name in ("p1-out", "p1-in"):
        assert "exten => h,1,GotoIf" in ctx[name]
        assert "exten => i,1,Hangup()" in ctx[name] and "exten => t,1,Hangup()" in ctx[name]
        assert "Dial(" not in ctx[name].split("exten => i,1")[0]  # nothing in `h` can dial


def test_web_leg_rtp_timeouts_reap_dead_calls():
    files = render_profiles([conf(7)])
    eps = {name: kv for name, kv in sections(files["pjsip_profiles.conf"]) if kv.get("type") == "endpoint"}
    assert eps["p7-web"]["rtp_timeout"] == "60" and eps["p7-web"]["rtp_timeout_hold"] == "600"
    assert "rtp_timeout" not in eps["p7-up"]


def test_browser_endpoint_is_webrtc_with_opus_and_g711():
    files = render_profiles([conf(7, codecs=["alaw"])])
    eps = {name: kv for name, kv in sections(files["pjsip_profiles.conf"]) if kv.get("type") == "endpoint"}
    web = eps["p7-web"]
    assert web["webrtc"] == "yes"
    assert web["transport"] == "transport-ws"
    assert web["allow"] == "opus,ulaw,alaw"
    assert web["from_domain"] == "dialdeck"  # never the container hostname (may start with a digit)
    assert eps["p7-up"]["allow"] == "alaw"  # upstream follows the profile


def test_upstream_password_only_in_upstream_auth():
    files = render_profiles([conf(3)])
    auths = {name: kv for name, kv in sections(files["pjsip_profiles.conf"]) if kv.get("type") == "auth"}
    assert auths["p3-up"]["password"] == "secret-3"
    assert auths["p3-web"]["password"] == "web-3"
    assert "secret-3" not in files["extensions_profiles.conf"]


def test_semicolon_in_password_is_escaped():
    files = render_profiles([conf(4, password="a;b")])
    assert r"password=a\;b" in files["pjsip_profiles.conf"]


def test_esc_rejects_newlines():
    with pytest.raises(ValueError):
        esc("x\n[evil]")


def test_ipv6_server():
    files = render_profiles([conf(5, server_host="2001:db8::1")])
    assert "server_uri=sip:[2001:db8::1]:5060" in files["pjsip_profiles.conf"]


def test_snapshot_profile(tmp_path):
    out = render_profiles([conf(1)])["pjsip_profiles.conf"]
    snap = Path(__file__).parent / "snapshots" / "pjsip_profile_1.conf"
    if not snap.exists():
        snap.parent.mkdir(exist_ok=True)
        snap.write_text(out)
    assert out == snap.read_text()


def test_base_config_runtime_values():
    rt = Runtime(
        run_dir=Path("/tmp/x"),
        sip_port=5070,
        rtp_start=20000,
        rtp_end=20099,
        ami_secret="s3",
        external_ip="203.0.113.5",
        local_ips=("172.18.0.2",),
        local_nets=("172.18.0.0/16",),
        stun_host="stun.example.com:3478",
        http_port=8099,
        ami_port=5039,
    )
    files = render_base(rt)
    assert "astetcdir => /tmp/x/etc" in files["asterisk.conf"]
    assert "rtpstart = 20000" in files["rtp.conf"] and "rtpend = 20099" in files["rtp.conf"]
    assert "172.18.0.2 => 203.0.113.5,include_local_address" in files["rtp.conf"]
    assert "stunaddr=stun.example.com:3478" in files["rtp.conf"]
    assert "bind = 0.0.0.0:5070" in files["pjsip.conf"]
    # PBX side also learns the external address, except for peers on the container network
    assert files["pjsip.conf"].count("external_media_address = 203.0.113.5") == 2
    assert files["pjsip.conf"].count("external_signaling_address = 203.0.113.5") == 2
    assert "external_signaling_port = 5070" in files["pjsip.conf"]
    assert "local_net = 172.18.0.0/16" in files["pjsip.conf"]
    no_nat = render_base(Runtime(run_dir=Path("/tmp/x"), sip_port=5060, rtp_start=1, rtp_end=2, ami_secret="s"))
    assert "external_media_address" not in no_nat["pjsip.conf"] and ";@NAT@" not in no_nat["pjsip.conf"]
    assert "secret = s3" in files["manager.conf"] and "port = 5039" in files["manager.conf"]
    assert "bindport = 8099" in files["http.conf"]
    assert "bindaddr = 127.0.0.1" in files["http.conf"] and "bindaddr = 127.0.0.1" in files["manager.conf"]
    assert "#include pjsip_profiles.conf" in files["pjsip.conf"]


def test_inbound_waits_for_a_device_and_announces_it():
    ctx = contexts(render_profiles([conf(4)])["extensions_profiles.conf"])["p4-in"]
    assert "UserEvent(DialDeckIncomingOffline,Profile: 4," in ctx
    assert "Ringing()" in ctx and "Wait(1)" in ctx
    assert "PJSIP_DIAL_CONTACTS(p4-web)" in ctx and "p1-" not in ctx


def test_call_history_events_are_per_profile():
    ctx = contexts(render_profiles([conf(1), conf(2)])["extensions_profiles.conf"])
    out, inn = ctx["p2-out"], ctx["p2-in"]
    assert "UserEvent(DialDeckCallStart,Profile: 2,Uniqueid: ${UNIQUEID},Direction: out," in out
    assert "UserEvent(DialDeckCallStart,Profile: 2,Uniqueid: ${UNIQUEID},Direction: in," in inn
    for body in (out, inn):
        assert "UserEvent(DialDeckCallEnd,Profile: 2," in body and "Profile: 1" not in body
        assert "Status: ${DIALSTATUS}" in body and "Answered: ${ANSWEREDTIME}" in body
    # outbound only records calls that began on this profile's own browser leg
    assert 'REGEX("^PJSIP/p2-web-"' in out
    # free text from the caller is URI-encoded so a comma can't inject extra UserEvent fields
    assert "URIENCODE(${CALLERID(name)})" in inn
    # the offline-push event still fires, with caller data URI-encoded (a ",Profile: 2" in a name can't inject a header)
    assert "UserEvent(DialDeckIncomingOffline,Profile: 2,Uniqueid: ${UNIQUEID},Channel: ${CHANNEL}," in inn
    assert "CallerNum: ${DD_NUM},CallerName: ${DD_NAME})" in inn
    assert "Set(DD_NAME=${URIENCODE(${CALLERID(name)})})" in inn and "Set(DD_NUM=${URIENCODE(${CALLERID(num)})})" in inn
    assert "CallerName: ${CALLERID" not in inn


def test_upstream_endpoint_refuses_refer():
    pj = render_profiles([conf(1)])["pjsip_profiles.conf"]
    up = pj.split("[p1-up]\ntype=endpoint")[1].split("type=registration")[0]
    assert "allow_transfer=no" in up
    web = pj.split("[p1-web]\ntype=endpoint")[1]
    assert "allow_transfer=yes" in web


def test_transferred_inbound_call_is_closed_as_answered_in_out_context():
    out = contexts(render_profiles([conf(1), conf(2)])["extensions_profiles.conf"])["p2-out"]
    lines = [ln.strip() for ln in out.splitlines()]
    i = next(i for i, ln in enumerate(lines) if "n(xfer)" in ln)
    j = next(i for i, ln in enumerate(lines) if "n(dial)" in ln)
    assert i < j
    block = "\n".join(lines[i:j])
    assert 'GotoIf($["${DD_REC}"!="1"]?dial)' in block
    assert "UserEvent(DialDeckCallEnd,Profile: 2," in block and "Status: ANSWER" in block
    assert "Answered: ${ANSWEREDTIME}" in block and "Set(DD_REC=)" in block
    # web-leg calls skip the xfer block (they jump to dial after recording the start)
    assert any(ln.endswith("Goto(dial)") for ln in lines[:i])
    assert "Goto(p" not in out.replace("Goto(dial)", "")  # same-context labels only


def test_blind_transfer_is_pinned_to_own_context():
    files = render_profiles([conf(1), conf(2)])
    eps = {name: kv for name, kv in sections(files["pjsip_profiles.conf"]) if kv.get("type") == "endpoint"}
    for pid in (1, 2):
        assert eps[f"p{pid}-web"]["allow_transfer"] == "yes"
        assert eps[f"p{pid}-web"]["set_var"] == f"TRANSFER_CONTEXT=p{pid}-out"
    mods = render_base(Runtime(run_dir=Path("/tmp/x"), sip_port=1, rtp_start=1, rtp_end=2, ami_secret="s"))
    assert "load => res_pjsip_refer.so" in mods["modules.conf"]


def test_dialplan_functions_have_their_modules_loaded():
    """Every dialplan function we use must come from a module listed in modules.conf."""
    modules = (Path(__file__).parent.parent / "backend/asterisk/templates/modules.conf").read_text()
    dialplan = render_profiles([conf(1)])["extensions_profiles.conf"]
    needs = {
        "URIENCODE": "func_uri.so",
        "FILTER": "func_strings.so",
        "PJSIP_DIAL_CONTACTS": "chan_pjsip.so",
        "CALLERID": "func_callerid.so",
        "IF": "func_logic.so",
        "UserEvent": "app_userevent.so",
        "Dial": "app_dial.so",
        "Echo": "app_echo.so",
        "LEN": "func_strings.so",
    }
    for fn, mod in needs.items():
        if f"{fn}(" in dialplan:
            assert f"load => {mod}" in modules, f"{fn} needs {mod}"


def test_echo_test_extension_is_local_and_per_profile():
    ctx = contexts(render_profiles([conf(1), conf(2)])["extensions_profiles.conf"])
    assert set(ctx) == {"p1-out", "p1-in", "p2-out", "p2-in"}
    for pid in (1, 2):
        out = ctx[f"p{pid}-out"]
        block = out.split(f"exten => {ECHO_TEST_EXTEN},1,Answer()")[1].split("exten => _")[0]
        assert "Echo()" in block and "Dial(" not in block and "p1-" not in block.replace(f"p{pid}-", "")
        # exact match is listed before the catch-all pattern
        assert out.index(f"exten => {ECHO_TEST_EXTEN},1") < out.index("exten => _[")
        assert ECHO_TEST_EXTEN not in ctx[f"p{pid}-in"]
    assert ECHO_TEST_EXTEN != "*43"


def test_mwi_mailbox_pinned_per_profile():
    files = render_profiles([conf(1), conf(2)])
    eps = {name: kv for name, kv in sections(files["pjsip_profiles.conf"]) if kv.get("type") == "endpoint"}
    assert eps["p1-up"]["incoming_mwi_mailbox"] == "p1@dialdeck"
    assert eps["p2-up"]["incoming_mwi_mailbox"] == "p2@dialdeck"
    assert "incoming_mwi_mailbox" not in eps["p1-web"]
    mods = (Path(__file__).parent.parent / "backend/asterisk/templates/modules.conf").read_text()
    assert "load => res_pjsip_mwi.so" in mods and "load => app_echo.so" in mods


def rules_ctx(**kw) -> str:
    return contexts(render_profiles([conf(1, dial_rules=DialRules(**kw)), conf(2)])["extensions_profiles.conf"])[
        "p1-out"
    ]


def test_no_rules_adds_no_dialplan():
    assert "DIALNUM:" not in rules_ctx() and "(drend)" not in rules_ctx()


def test_dial_rules_render_inside_own_context_after_the_guard():
    out = rules_ctx(plus_replacement="011", strip_country_code="1", outside_line_prefix="9", min_length_for_prefix=7)
    assert (
        out.index("${LEN(${NUMBER})}!=${LEN(${EXTEN})}]?bad")
        < out.index("Set(DIALNUM=${NUMBER})")
        < out.index("(drplus)")
    )
    assert out.index("(drend)") < out.index("Dial(PJSIP/${DIALNUM}@p1-up")
    assert '"${DIALNUM:0:2}"!="+1"' in out and "Set(DIALNUM=${DIALNUM:2})" in out
    assert "Set(DIALNUM=011${DIALNUM:1})" in out
    assert "Set(DIALNUM=9${DIALNUM})" in out and ">= 7]?drpfx:drend" in out
    # history keeps what the user typed, not the rewritten number
    assert "Set(DD_NUM=${NUMBER})" in out
    assert "p2-" not in out and "Goto(p" not in out.replace("Goto(dial)", "")
    for line in out.splitlines():
        if "Goto" in line:  # jump targets are same-context labels (no "context,exten" form)
            assert "," not in line.rsplit("?", 1)[-1].rsplit("Goto(", 1)[-1]


@pytest.mark.parametrize(
    "bad",
    [
        {"plus_replacement": "0)\nexten => x,1,System(id)"},
        {"outside_line_prefix": "9,Hangup()"},
        {"strip_country_code": "1;"},
        {"plus_replacement": "1234567"},
        {"outside_line_prefix": "${SHELL(id)}"},
        {"strip_country_code": "+1"},
        {"min_length_for_prefix": 0},
        {"min_length_for_prefix": "7"},
        {"min_length_for_prefix": True},
        {"surprise": "x"},
        {"plus_replacement": 1},
    ],
)
def test_dial_rules_reject_anything_but_digits(bad):
    with pytest.raises(ValueError):
        validate_rules(bad)


def test_render_refuses_unvalidated_rules():
    with pytest.raises(ValueError):
        render_profiles([conf(1, dial_rules=DialRules(outside_line_prefix="9)\nexten => x,1,Hangup()"))])
    with pytest.raises(ValueError):
        render_profiles([conf(1, dial_rules=DialRules(plus_replacement="0${X}"))])


# ---- video (batch A2) ----------------------------------------------------------------------------


def _eps(**kw):
    files = render_profiles([conf(1, **kw), conf(2)])
    return {n: kv for n, kv in sections(files["pjsip_profiles.conf"]) if kv.get("type") == "endpoint"}


def test_video_off_adds_no_video_codecs():
    eps = _eps()
    assert eps["p1-web"]["allow"] == "opus,ulaw,alaw" and eps["p1-up"]["allow"] == "ulaw,alaw"
    assert "max_video_streams" not in eps["p1-web"] and "max_video_streams" not in eps["p1-up"]
    assert "vp8" not in render_profiles([conf(1)])["pjsip_profiles.conf"]


def test_video_on_allows_same_video_codecs_on_both_legs_only_for_that_profile():
    eps = _eps(video=True)
    assert eps["p1-web"]["allow"] == "opus,ulaw,alaw,vp8,h264"
    assert eps["p1-up"]["allow"] == "ulaw,alaw,vp8,h264"
    assert eps["p1-web"]["max_video_streams"] == eps["p1-up"]["max_video_streams"] == "1"
    assert eps["p1-web"]["bundle"] == "yes" and "bundle" not in eps["p1-up"]  # one transport for audio+video
    # isolation: the other profile is untouched
    assert eps["p2-web"]["allow"] == "opus,ulaw,alaw" and eps["p2-up"]["allow"] == "ulaw,alaw"
    assert "max_video_streams" not in eps["p2-web"] and "bundle" not in eps["p2-web"]


def test_video_profile_web_leg_has_no_asterisk_rtp_timeout():
    """Asterisk's rtp_timeout also times the bundled video stream, whose packets it never counts: it hung up every video
    call after 60 s. Video profiles are reaped by AsteriskManager instead; audio-only profiles keep the Asterisk timer.
    """
    eps = _eps(video=True)
    assert "rtp_timeout" not in eps["p1-web"] and "rtp_timeout_hold" not in eps["p1-web"]
    assert eps["p2-web"]["rtp_timeout"] == "60" and eps["p2-web"]["rtp_timeout_hold"] == "600"


STATS = """
                                             ...........Receive......... .........Transmit..........
 BridgeId ChannelId ........ UpTime.. Codec.   Count    Lost Pct  Jitter   Count    Lost Pct  Jitter RTT....
 ===========================================================================================================

 470d80d9 p1-up-0000000a     00:00:43 ulaw     2151       0    0   0.000      8       0    0   0.000   0.001
 470d80d9 p1-web-00000009    00:00:43 opus     {rx1}       0    0   0.000   2151       0    0   0.000   0.000
 56bb5669 p2-web-0000000c    00:00:43 slin48   {rx2}       0    0   0.000      8       0    0   0.000   0.000
          p1-web-0000000d    00:00:03 opus        0       0    0   0.000      0       0    0   0.000   0.000

Objects found: 4
"""


def test_reaper_hangs_up_video_legs_whose_audio_stopped():
    from backend.asterisk.manager import silent_web_legs

    seen: dict = {}
    held: set = set()
    assert silent_web_legs(STATS.format(rx1=8, rx2=5), {1}, seen, held, 0) == []
    assert set(seen) == {"p1-web-00000009"}  # p2 is audio-only (Asterisk times it), unbridged p1 leg is ringing
    assert silent_web_legs(STATS.format(rx1=8, rx2=5), {1}, seen, held, 59) == []
    assert silent_web_legs(STATS.format(rx1=8, rx2=5), {1}, seen, held, 60) == ["p1-web-00000009"]
    # packets still arriving: never reaped
    seen.clear()
    for t in range(0, 300, 15):
        assert silent_web_legs(STATS.format(rx1=100 + t, rx2=5 + t), {1, 2}, seen, held, t) == []
    # on hold: the longer limit
    seen.clear()
    held.add("PJSIP/p1-web-00000009")
    silent_web_legs(STATS.format(rx1=8, rx2=5), {1}, seen, held, 0)
    assert silent_web_legs(STATS.format(rx1=8, rx2=5), {1}, seen, held, 120) == []
    assert silent_web_legs(STATS.format(rx1=8, rx2=5), {1}, seen, held, 600) == ["p1-web-00000009"]
    # a channel that is gone is forgotten
    silent_web_legs("Objects found: 0", {1}, seen, held, 601)
    assert seen == {}


def test_reaper_reads_asterisks_thousands_format():
    """Above 100000 packets Asterisk prints the count as "102K": the row must still be parsed (and K means x1000)."""
    from backend.asterisk.manager import silent_web_legs

    seen: dict = {}
    assert silent_web_legs(STATS.format(rx1="102K", rx2=5), {1}, seen, set(), 0) == []
    assert seen == {"p1-web-00000009": (102000, 0)}
    assert silent_web_legs(STATS.format(rx1="102K", rx2=5), {1}, seen, set(), 60) == ["p1-web-00000009"]
    assert silent_web_legs(STATS.format(rx1="103K", rx2=5), {1}, seen, set(), 61) == []  # still arriving


def test_video_format_modules_are_loaded():
    modules = (Path(__file__).parent.parent / "backend/asterisk/templates/modules.conf").read_text()
    assert "load => res_format_attr_h264.so" in modules and "load => res_format_attr_vp8.so" in modules
