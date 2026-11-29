"""Intercom / Page button checks for tools/e2e.py (round 4, I4: walkie-talkie send side). Needs alice (1001) and bob (1002)
signed in, and the demo PBX paging extension 7000 (Dial()s 1001 and 1002 with Alert-Info info=alert-autoanswer).

    import e2e_intercom
    e2e_intercom.checks(browser, alice, bob, sys.modules[__name__])
"""

import json
import time

from playwright.sync_api import expect


def _bob_calls(h) -> bool:
    return "1002" in h.ast("core show channels concise") and "Up" in h.ast("core show channels concise")


def checks(browser, alice, bob, h) -> None:
    check = h.check
    button = None
    pid = None
    bob_pid = None
    try:
        st, profs = h.api(alice, "GET", "/api/profiles")
        pid = profs[0]["id"]
        _, bprofs = h.api(bob, "GET", "/api/profiles")
        bob_pid = bprofs[0]["id"]

        # bob: intercom allowed from anyone, and the line asks for it via Alert-Info (receive side is a separate batch)
        bob.evaluate("async v => { const me = await (await fetch('api/auth/me')).json(); localStorage.setItem('dialdeck.intercom.' + me.id, v); }", json.dumps({"mode": "all", "numbers": [], "contacts": False, "chime": False, "muted": True, "maxSeconds": 60}))
        h.api(bob, "PUT", f"/api/profiles/{bob_pid}/settings", {"alert_info": "intercom"})
        bob.reload()
        h.wait_ready(bob)

        # alice: a Page button for 7000
        st, button = h.api(alice, "POST", "/api/paging", {"profile_id": pid, "label": "Page", "target": "7000"})
        check("page button created (201)", st == 201, str(st))
        alice.reload()
        h.wait_ready(alice)
        alice.get_by_role("button", name="Phone", exact=True).click()
        btn = alice.get_by_role("button", name="Hold to talk: Page")
        expect(btn).to_be_visible(timeout=15000)
        check("the Page button shows on the phone screen", True)

        # press and hold: the call starts and the mic is live while held
        box = btn.bounding_box()
        alice.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        alice.mouse.down()
        try:
            expect(btn).to_have_attribute("data-phase", "talking", timeout=15000)
            check("holding connects and shows the talking state", True)
        except AssertionError:
            check("holding connects and shows the talking state", False, str(btn.get_attribute("data-phase")))
        time.sleep(1)
        check("the PBX has the paging call up", _bob_calls(h), h.ast("core show channels concise")[:200])
        check(
            "bob answered by himself (a call screen without tapping)",
            bob.get_by_role("button", name="Hang up").count() > 0,
        )

        # release: muted, then the call ends after the delay
        alice.mouse.up()
        try:
            expect(btn).to_have_attribute("data-phase", "closing", timeout=15000)
            check("release shows the closing state", True)
        except AssertionError:
            pass  # a very short delay can already be done
        # pressing again inside the delay continues the same call
        time.sleep(0.4)
        alice.mouse.down()
        try:
            expect(btn).to_have_attribute("data-phase", "talking", timeout=15000)
            check("pressing again within the delay resumes the same call", True)
        except AssertionError:
            check("pressing again within the delay resumes the same call", False, str(btn.get_attribute("data-phase")))
        time.sleep(2.5)  # longer than the delay: still up while held
        check("the call stays up while held", _bob_calls(h))
        alice.mouse.up()
        deadline = time.time() + 8
        while time.time() < deadline and _bob_calls(h):
            time.sleep(0.5)
        check("releasing ends the call after the delay", not _bob_calls(h))
        expect(alice.get_by_label("Number", exact=True)).to_be_visible(timeout=15000)
    except Exception as e:
        check("intercom page button", False, str(e).splitlines()[0])
    finally:
        try:
            alice.mouse.up()
            if alice.get_by_role("button", name="Hang up").count():
                alice.get_by_role("button", name="Hang up").click()
            if button and button.get("id"):
                h.api(alice, "DELETE", f"/api/paging/{button['id']}")
            if bob_pid is not None:
                h.api(bob, "PUT", f"/api/profiles/{bob_pid}/settings", {"alert_info": ""})
            bob.evaluate("async () => { const me = await (await fetch('api/auth/me')).json(); localStorage.removeItem('dialdeck.intercom.' + me.id); }")
        except Exception:
            pass
