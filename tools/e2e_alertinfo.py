"""Alert-Info / intercom auto-answer / hide-my-number checks for tools/e2e.py (round 4, I3). Needs alice (1001) and bob
(1002) signed in and idle on the dialer, and the demo PBX extensions 1998 (intercom), 1999 (internal ring), 7000 (page).

    import e2e_alertinfo
    e2e_alertinfo.checks(browser, alice, bob, sys.modules[__name__])

Prerequisite (integrator): the phone app calls registerIntercom() + refreshIntercomData() at start-up, mounts
IntercomBanner, and wires setRingOverride(ringOverrideFor) and PrivacyToggle.
"""

import json
import subprocess
import time

from playwright.sync_api import expect


def _line(h, page) -> int:
    _, profs = h.api(page, "GET", "/api/profiles")
    return profs[0]["id"]


def _set_line(h, page, **body) -> None:
    st, _ = h.api(page, "PUT", "/api/profiles/%d/settings" % _line(h, page), body)
    assert st == 200, f"settings PUT -> {st}"
    time.sleep(2)  # the dialplan reload


def _allow_intercom(page, mode: str = "all", **extra) -> None:
    s = {"mode": mode, "numbers": [], "contacts": False, "chime": False, "muted": True, "maxSeconds": 60, **extra}
    # the setting is stored per user (dialdeck.intercom.<uid>), see frontend/src/lib/storage.ts
    page.evaluate("async v => { const me = await (await fetch('api/auth/me')).json(); localStorage.setItem('dialdeck.intercom.' + me.id, v); }", json.dumps(s))
    page.reload()
    expect(page.get_by_label("Number", exact=True)).to_be_visible(timeout=15000)


def _idle(page) -> None:
    page.get_by_role("button", name="Phone", exact=True).click()
    if page.get_by_role("button", name="Hang up").count():
        try:
            page.get_by_role("button", name="Hang up").click(timeout=4000)
        except Exception:  # noqa: BLE001  (the call ended by itself while the button was disabled)
            pass
    page.wait_for_timeout(500)
    if page.get_by_role("button", name="Close", exact=True).count():  # the ended ("Busy") screen
        page.get_by_role("button", name="Close", exact=True).click()
    expect(page.get_by_label("Number", exact=True)).to_be_visible(timeout=15000)


def _dial(page, number: str) -> None:
    page.get_by_label("Number", exact=True).fill(number)
    page.get_by_role("button", name="Call", exact=True).click()


def _pbx_log(h, since: str = "30s") -> str:
    r = subprocess.run(["docker", "logs", "--since", since, h.PBX], capture_output=True, text=True)
    return r.stdout + r.stderr


def checks(browser, alice, bob, h) -> None:
    check = h.check
    _idle(alice)
    _idle(bob)

    # ---- 1998: intercom. Line = intercom and intercom allowed -> bob's call answers itself, mic muted ----
    try:
        _set_line(h, bob, alert_info="intercom")
        _allow_intercom(bob, "all")
        _dial(alice, "1998")
        banner = bob.get_by_role("region", name="Intercom")
        expect(banner).to_be_visible(timeout=15000)
        check("intercom call is answered by itself with the Intercom banner", "1001" in banner.inner_text() or "Alice" in banner.inner_text(), banner.inner_text()[:80])
        try:
            expect(banner.get_by_role("button", name="Talk")).to_have_count(1, timeout=15000)  # shown once the call is active
            check("auto-answered intercom starts muted (Talk offered)", True)
        except AssertionError as e:
            check("auto-answered intercom starts muted (Talk offered)", False, str(e).splitlines()[0])
        banner.get_by_role("button", name="Talk").click()
        expect(banner.get_by_role("button", name="Mute")).to_be_visible(timeout=15000)
        check("Talk unmutes the microphone", True)
        banner.get_by_role("button", name="End").click()
        expect(bob.get_by_role("region", name="Intercom")).to_have_count(0, timeout=15000)
        check("End hangs the intercom call up", True)
    except Exception as e:  # Playwright timeouts are not AssertionErrors
        check("intercom auto-answer", False, str(e).splitlines()[0])
    for p in (alice, bob):
        try:
            _idle(p)
        except Exception:  # noqa: BLE001
            pass

    # ---- the allow list: a number that is not listed rings normally ----
    try:
        _allow_intercom(bob, "listed", numbers=["9999"])
        _dial(alice, "1998")
        expect(bob.get_by_role("button", name="Answer", exact=True)).to_be_visible(timeout=15000)
        check("intercom from a number not on the list rings normally", bob.get_by_role("region", name="Intercom").count() == 0)
        bob.get_by_role("button", name="Decline").click()
    except Exception as e:  # noqa: BLE001
        check("intercom allow list", False, str(e).splitlines()[0])
    _idle(alice)

    # ---- never while another call is up: bob is on the echo line, 1998 must not take over ----
    try:
        _allow_intercom(bob, "all")
        _dial(bob, "600")
        expect(bob.get_by_role("button", name="Hang up")).to_be_visible(timeout=15000)
        _dial(alice, "1998")
        time.sleep(6)
        check("no auto-answer while another call is active", bob.get_by_role("region", name="Intercom").count() == 0)
    except Exception as e:  # noqa: BLE001
        check("no auto-answer while busy", False, str(e).splitlines()[0])
    for p in (alice, bob):
        try:
            _idle(p)
        except Exception:  # noqa: BLE001
            pass

    # ---- line off: 1998 rings normally ----
    try:
        _set_line(h, bob, alert_info="off")
        bob.reload()
        expect(bob.get_by_label("Number", exact=True)).to_be_visible(timeout=15000)
        _dial(alice, "1998")
        expect(bob.get_by_role("button", name="Answer", exact=True)).to_be_visible(timeout=15000)
        check("line set to off: 1998 rings normally", bob.get_by_role("region", name="Intercom").count() == 0)
        bob.get_by_role("button", name="Decline").click()
    except Exception as e:  # noqa: BLE001
        check("alert-info off", False, str(e).splitlines()[0])
    _idle(alice)

    # ---- 1999: internal ring hint reaches the phone (line = ring) and rings, no auto-answer ----
    try:
        _set_line(h, bob, alert_info="ring")
        bob.reload()
        expect(bob.get_by_label("Number", exact=True)).to_be_visible(timeout=15000)
        _dial(alice, "1999")
        expect(bob.get_by_role("button", name="Answer", exact=True)).to_be_visible(timeout=15000)
        check("distinctive-ring call (1999) still rings and is not auto-answered", bob.get_by_role("region", name="Intercom").count() == 0)
        bob.get_by_role("button", name="Decline").click()
    except Exception as e:  # noqa: BLE001
        check("internal ring", False, str(e).splitlines()[0])
    _idle(alice)
    try:
        _set_line(h, bob, alert_info="off")
    except Exception:  # noqa: BLE001
        pass

    # ---- hide my number: alice's line sends "Privacy: id" when the toggle is on ----
    try:
        _set_line(h, alice, cid_privacy="header")
        alice.reload()
        expect(alice.get_by_label("Number", exact=True)).to_be_visible(timeout=15000)
        toggle = alice.get_by_label("Hide my number for this call")
        expect(toggle).to_be_visible(timeout=15000)
        toggle.click()
        _dial(alice, "1002")
        expect(bob.get_by_role("button", name="Answer", exact=True)).to_be_visible(timeout=15000)
        time.sleep(1)
        log = _pbx_log(h)
        check("hide my number sends a Privacy header", "DD-PRIVACY hdr=[id" in log or "pres=[prohib" in log or "pres=[Presentation" in log, log.count("DD-PRIVACY"))
        bob.get_by_role("button", name="Decline").click()
        _idle(alice)
        check("the toggle applies to one call only", alice.get_by_label("Hide my number for this call").get_attribute("aria-pressed") == "false")
    except Exception as e:  # noqa: BLE001
        check("hide my number", False, str(e).splitlines()[0])
    try:
        _set_line(h, alice, cid_privacy="none")
    except Exception:  # noqa: BLE001
        pass
    for p in (alice, bob):
        try:
            _idle(p)
        except Exception:  # noqa: BLE001
            pass
