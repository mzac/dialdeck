from backend.asterisk.manager import _soften


def test_resolver_error_is_softened():
    line = "[2026-11-28 20:52:50] ERROR[39]: res_pjsip/config_system.c:280 system_create_resolver_and_set_nameservers: There are no local system nameservers configured, resorting to system resolution"
    out = _soften(line)
    assert (
        "ERROR[" not in out
        and out.startswith("[2026-11-28 20:52:50] NOTICE[39]")
        and "DialDeck resolves SRV" in out
        and "are unavailable: use an IP" not in out
        and "harmless" not in out
    )


def test_other_errors_untouched():
    line = "[x] ERROR[1]: chan_pjsip.c:1 something: real problem"
    assert _soften(line) == line
