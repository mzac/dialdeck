"""The /ws-sip Replaces guard: a browser may only name dialogs it has seen on its own websocket."""

from backend.api.phone import ReplacesGuard, forbidden_response, parse_sip


def msg(first: str, headers: list[str], body: str = "") -> str:
    return first + "\r\n" + "\r\n".join(headers) + "\r\n\r\n" + body


def invite_from_browser(call_id: str, tag: str = "ftag") -> str:
    return msg(
        "INVITE sip:1003@pbx SIP/2.0",
        [
            "Via: SIP/2.0/WSS x.invalid;branch=z9hG4bK1",
            f"From: <sip:1002@pbx>;tag={tag}",
            "To: <sip:1003@pbx>",
            f"Call-ID: {call_id}",
            "CSeq: 1 INVITE",
        ],
    )


def ok_from_asterisk(call_id: str, ftag: str = "ftag", ttag: str = "ttag") -> str:
    return msg(
        "SIP/2.0 200 OK",
        [f"From: <sip:1002@pbx>;tag={ftag}", f"To: <sip:1003@pbx>;tag={ttag}", f"Call-ID: {call_id}", "CSeq: 1 INVITE"],
    )


def refer(refer_to: str, name: str = "Refer-To", extra: list[str] | None = None) -> str:
    return msg(
        "REFER sip:1001@pbx SIP/2.0",
        [
            "Via: SIP/2.0/WSS x.invalid;branch=z9hG4bK2",
            "From: <sip:1002@pbx>;tag=abc",
            "To: <sip:1001@pbx>;tag=def",
            "Call-ID: referid",
            "CSeq: 5 REFER",
            f"{name}: {refer_to}",
            *(extra or []),
        ],
    )


def guard_with_dialog(call_id="mine@host") -> ReplacesGuard:
    g = ReplacesGuard()
    g.from_browser(invite_from_browser(call_id))
    g.from_asterisk(ok_from_asterisk(call_id))
    return g


def allowed(g: ReplacesGuard, raw: str) -> bool:
    return g.from_browser(raw)[0]


def test_own_call_id_allowed_plain_and_encoded():
    g = guard_with_dialog()
    assert allowed(g, refer("<sip:1003@pbx?Replaces=mine%40host%3Bto-tag%3Dttag%3Bfrom-tag%3Dftag>"))
    assert allowed(g, refer("<sip:1003@pbx?Replaces=mine@host;to-tag=ttag;from-tag=ftag>"))


def test_foreign_call_id_blocked():
    g = guard_with_dialog()
    ok, headers, start = g.from_browser(refer("<sip:1003@pbx?Replaces=victim%40host%3Bto-tag%3Dx%3Bfrom-tag%3Dy>"))
    assert not ok and start.startswith("REFER")
    resp = forbidden_response(start, headers)
    assert resp and resp.startswith("SIP/2.0 403") and "Call-ID: referid" in resp and "CSeq: 5 REFER" in resp
    assert "branch=z9hG4bK2" in resp and ";tag=def" in resp


def test_known_call_id_with_foreign_tags_blocked():
    g = guard_with_dialog()
    assert not allowed(g, refer("<sip:1003@pbx?Replaces=mine%40host%3Bto-tag%3Dguess%3Bfrom-tag%3Dftag>"))


def test_case_compact_folding_and_encoding_variants_are_blocked():
    g = guard_with_dialog()
    foreign = "other%40host%3Bto-tag%3Dx%3Bfrom-tag%3Dy"
    assert not allowed(g, refer(f"<sip:1003@pbx?REPLACES={foreign}>"))
    assert not allowed(g, refer(f"<sip:1003@pbx?Replaces={foreign}>", name="r"))
    assert not allowed(g, refer(f"<sip:1003@pbx?Replaces={foreign}>", name="REFER-TO"))
    assert not allowed(g, refer(f"<sip:1003@pbx?Replaces={foreign}>", name="refer-to "))
    # folded header
    folded = refer("<sip:1003@pbx").replace(
        "Refer-To: <sip:1003@pbx", f"Refer-To: <sip:1003@pbx\r\n ?Replaces={foreign}>"
    )
    assert not allowed(g, folded)
    # percent-encoded name and equals sign, double encoded value
    assert not allowed(g, refer("<sip:1003@pbx?Replaces%3Dother%2540host%253Bto-tag%253Dx>"))
    assert not allowed(g, refer("<sip:1003@pbx?%52eplaces=other%40host>"))
    # bare LF line endings
    assert not allowed(g, refer(f"<sip:1003@pbx?Replaces={foreign}>").replace("\r\n", "\n"))


def test_compact_call_id_is_tracked_and_allowed():
    g = ReplacesGuard()
    raw = invite_from_browser("compact@h").replace("Call-ID:", "i:").replace("From:", "f:")
    assert allowed(g, raw)
    g.from_asterisk(ok_from_asterisk("compact@h").replace("Call-ID:", "I :"))
    assert allowed(g, refer("<sip:1003@pbx?Replaces=compact%40h%3Bto-tag%3Dttag%3Bfrom-tag%3Dftag>", name="R"))


def test_invite_with_replaces_header():
    g = guard_with_dialog()
    base = invite_from_browser("new@host", tag="n1")
    mine = base.replace("CSeq: 1 INVITE", "CSeq: 1 INVITE\r\nReplaces: mine@host;to-tag=ttag;from-tag=ftag")
    theirs = base.replace("CSeq: 1 INVITE", "CSeq: 1 INVITE\r\nReplaces: victim@host;to-tag=a;from-tag=b")
    assert allowed(g, mine)
    ok, headers, start = g.from_browser(theirs)
    assert not ok and start.startswith("INVITE")
    assert forbidden_response(start, headers).startswith("SIP/2.0 403")


def test_forged_invite_cannot_claim_a_foreign_dialog():
    g = ReplacesGuard()
    # the attacker starts a dialog with the victim's Call-ID: only their own tag is recorded
    assert allowed(g, invite_from_browser("victim@host", tag="evil"))
    assert not allowed(g, refer("<sip:1003@pbx?Replaces=victim%40host%3Bto-tag%3Dvt%3Bfrom-tag%3Dvf>"))


def test_incoming_call_dialog_is_trackable():
    g = ReplacesGuard()
    g.from_asterisk(
        msg(
            "INVITE sip:1002@x SIP/2.0",
            ["From: <sip:1001@pbx>;tag=a1", "To: <sip:1002@pbx>", "Call-ID: inbound", "CSeq: 1 INVITE"],
        )
    )
    g.from_browser(
        msg(
            "SIP/2.0 200 OK",
            ["From: <sip:1001@pbx>;tag=a1", "To: <sip:1002@pbx>;tag=b1", "Call-ID: inbound", "CSeq: 1 INVITE"],
        )
    )
    assert allowed(g, refer("<sip:1003@pbx?Replaces=inbound%3Bto-tag%3Da1%3Bfrom-tag%3Db1>"))


def test_normal_traffic_untouched():
    g = guard_with_dialog()
    assert allowed(g, "\r\n\r\n")  # keep-alive
    assert allowed(g, "\r\n")
    assert allowed(g, refer("<sip:1003@pbx>"))  # blind transfer
    assert allowed(
        g, msg("BYE sip:x SIP/2.0", ["Call-ID: mine@host", "CSeq: 2 BYE", "From: <a>;tag=ftag", "To: <b>;tag=ttag"])
    )
    assert allowed(g, msg("SIP/2.0 200 OK", ["Call-ID: whatever", "CSeq: 1 NOTIFY"]))
    # a body that says "replaces" (SDP) is not a header
    assert allowed(
        g,
        msg(
            "INVITE sip:x@y SIP/2.0", ["Call-ID: z@h", "CSeq: 1 INVITE", "Content-Length: 19"], "s=Replaces=nobody\r\n"
        ),
    )
    # junk that smuggles Replaces is refused, junk without it is forwarded
    assert allowed(g, "hello")
    assert not allowed(g, "garbage Replaces: victim@host")


def test_unreadable_replaces_in_refer_to_blocked():
    g = guard_with_dialog()
    assert not allowed(g, refer("<sip:1003@pbx?Replaces>"))


def test_lru_cap_and_missing_dialog_after_eviction():
    g = ReplacesGuard()
    for i in range(600):
        g.from_browser(invite_from_browser(f"c{i}"))
        g.from_asterisk(ok_from_asterisk(f"c{i}"))
    assert len(g.dialogs) == 500
    both = "%3Bto-tag%3Dttag%3Bfrom-tag%3Dftag"
    assert not allowed(g, refer(f"<sip:1003@pbx?Replaces=c0{both}>"))
    assert allowed(g, refer(f"<sip:1003@pbx?Replaces=c599{both}>"))


def test_forbidden_response_not_for_ack_or_incomplete():
    assert forbidden_response("ACK sip:x SIP/2.0", {"via": ["v"]}) is None
    assert forbidden_response("REFER sip:x SIP/2.0", {"via": ["v"]}) is None


def test_parse_sip_folding_and_compact():
    start, h = parse_sip("INVITE sip:a@b SIP/2.0\r\nv: SIP/2.0/WSS h\r\nSubject: a\r\n b\r\ni: id1\r\n\r\nbody")
    assert start == "INVITE sip:a@b SIP/2.0"
    assert h["via"] == ["SIP/2.0/WSS h"] and h["subject"] == ["a b"] and h["call-id"] == ["id1"]
    assert parse_sip("\r\n\r\n") is None


def test_pipelined_messages_in_one_frame_are_rejected():
    g = guard_with_dialog()
    opt = msg("OPTIONS sip:x SIP/2.0", ["Via: SIP/2.0/WSS a;branch=z9hG4bK9", "From: <sip:a@b>;tag=1", "To: <sip:a@b>",
                                          "Call-ID: o1", "CSeq: 1 OPTIONS", "Content-Length: 0"])  # fmt: skip
    evil = refer("<sip:1003@pbx?Replaces=victim%40host%3Bto-tag%3Dvt%3Bfrom-tag%3Dvf>")
    ok, headers, start = g.from_browser(opt + evil)
    assert not ok and g.reject == 400
    assert forbidden_response(start, headers, g.reject).startswith("SIP/2.0 400")
    # a body longer than Content-Length hides a second message the same way
    body = msg("INVITE sip:x SIP/2.0", ["Call-ID: b1", "CSeq: 1 INVITE", "Content-Length: 4"], "abcd") + evil
    assert not g.from_browser(body)[0]
    assert allowed(g, opt)  # exactly one message is fine
    assert allowed(g, msg("INVITE sip:x SIP/2.0", ["Call-ID: b2", "CSeq: 1 INVITE", "Content-Length: 4"], "abcd"))
    assert not allowed(g, msg("INVITE sip:x SIP/2.0", ["Call-ID: b3", "CSeq: 1 INVITE", "Content-Length: 9"], "abcd"))


def test_tags_cannot_be_laundered_through_forged_invites():
    g = ReplacesGuard()
    # two browser INVITEs with the victim's Call-ID and made-up tags, never confirmed by Asterisk
    assert allowed(g, invite_from_browser("victim@host", tag="vf"))
    assert allowed(g, invite_from_browser("victim@host", tag="vt"))
    assert not allowed(g, refer("<sip:1003@pbx?Replaces=victim%40host%3Bto-tag%3Dvt%3Bfrom-tag%3Dvf>"))
    # a confirmed dialog needs the exact tag pair (either orientation); mixing tags of different dialogs fails
    g = guard_with_dialog("mine@host")
    g.from_browser(invite_from_browser("mine@host", tag="f2"))
    g.from_asterisk(ok_from_asterisk("mine@host", ftag="f2", ttag="t2"))
    assert allowed(g, refer("<sip:1003@pbx?Replaces=mine%40host%3Bto-tag%3Dttag%3Bfrom-tag%3Dftag>"))
    assert allowed(g, refer("<sip:1003@pbx?Replaces=mine%40host%3Bto-tag%3Dftag%3Bfrom-tag%3Dttag>"))
    assert not allowed(g, refer("<sip:1003@pbx?Replaces=mine%40host%3Bto-tag%3Dttag%3Bfrom-tag%3Df2>"))
    assert not allowed(g, refer("<sip:1003@pbx?Replaces=mine%40host%3Bto-tag%3Dttag>"))  # one tag is not enough


# ---- whitespace-only line: pjsip keeps parsing headers after it, the proxy must not stop there ------------------


def _ws_frame(hidden: str) -> str:
    return (
        "REFER sip:1001@pbx SIP/2.0\r\nVia: SIP/2.0/WSS x.invalid;branch=z9hG4bK2\r\nFrom: <sip:1002@pbx>;tag=abc\r\n"
        "To: <sip:1001@pbx>;tag=def\r\nCall-ID: referid\r\nCSeq: 5 REFER\r\nContent-Length: 80\r\nX-A: a\r\n \r\n"
        + hidden
        + "\r\n\r\n"
        + "\r\n" * 40
    )


def test_whitespace_only_line_hides_replaces_header():
    g = guard_with_dialog()
    assert not allowed(g, _ws_frame("Replaces: victim@host;to-tag=a;from-tag=b"))
    assert g.reject == 400


def test_whitespace_only_line_hides_refer_to():
    g = guard_with_dialog()
    assert not allowed(g, _ws_frame("Refer-To: <sip:1003@pbx?Replaces=victim%40host%3Bto-tag%3Da%3Bfrom-tag%3Db>"))


def test_whitespace_only_line_with_tab_and_bare_lf():
    g = guard_with_dialog()
    raw = "REFER sip:1001@pbx SIP/2.0\nCall-ID: x\nCSeq: 1 REFER\n\t\nReplaces: v;to-tag=a;from-tag=b\n\n"
    assert not allowed(g, raw)


def test_replaces_backstop_outside_known_headers():
    g = guard_with_dialog()
    assert not allowed(g, refer("<sip:1003@pbx>", name="X-Evil", extra=["X-More: replaces"]))
    assert not allowed(g, msg("OPTIONS sip:a@b SIP/2.0", ["Call-ID: z", "CSeq: 1 OPTIONS", "X-Y: %52eplaces"]))
    # option tags are fine
    assert allowed(
        g, msg("OPTIONS sip:a@b SIP/2.0", ["Call-ID: z", "CSeq: 1 OPTIONS", "Supported: replaces, outbound"])
    )


def test_folded_header_is_still_allowed():
    g = guard_with_dialog()
    assert allowed(g, msg("OPTIONS sip:a@b SIP/2.0", ["Call-ID: z", "CSeq: 1 OPTIONS", "X-A: one", " two"]))
