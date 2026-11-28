"""Dialing-action checks for tools/e2e.py (round 4, G3: #25 pause/wait digits, #27 voicemail key, #30 line for this call,
#67 sent tones + long tones). Needs alice (1001, profile id 1) and bob (1002) signed in and idle on the dialer.

    import e2e_dialing
    e2e_dialing.checks(browser, alice, bob, sys.modules[__name__])
"""

import re
import subprocess
import time

from playwright.sync_api import expect


def _heard(h) -> list[str]:
    logs = subprocess.run(["docker", "logs", "--since", "40s", h.PBX], capture_output=True, text=True)
    return re.findall(r"DTMF received: (\S*)", logs.stdout + logs.stderr)


def _hangup(page) -> None:
    if page.get_by_role("button", name="Hang up").count():
        try:  # 602 hangs up by itself after reading the digits: the button may already be disabled (call ending)
            page.get_by_role("button", name="Hang up").click(timeout=3000)
        except Exception:  # noqa: BLE001
            pass
    expect(page.get_by_label("Number")).to_be_visible(timeout=15000)


def _long_press(page, locator, ms: int = 800) -> None:
    locator.scroll_into_view_if_needed()  # mouse events hit whatever is at the point, so it must be on screen
    box = locator.bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    time.sleep(ms / 1000)
    page.mouse.up()


def checks(browser, alice, bob, h) -> None:
    check = h.check
    # the suite may leave alice on another tab (Recents) or in a call: start from an idle dialer
    alice.get_by_role("button", name="Phone", exact=True).click()
    if alice.get_by_role("button", name="Hang up").count():
        alice.get_by_role("button", name="Hang up").click()
    expect(alice.get_by_label("Number")).to_be_visible(timeout=15000)
    # the "new sign-in" banner eats the height the in-call keypad needs at 390x844 (keys end up under the tab bar)
    if alice.get_by_role("button", name="Dismiss new sign-in").count():
        alice.get_by_role("button", name="Dismiss new sign-in").click()

    # ---- #25 + #67: "602,4242#" rings 602, then sends 4242# after connect; the keypad shows the sent tones ----
    try:
        alice.get_by_label("Number").fill("602,4242#")
        alice.get_by_role("button", name="Call", exact=True).click()
        expect(alice.get_by_role("button", name="Keypad")).to_be_enabled(timeout=15000)
        time.sleep(7)  # 0.8 s settle + 2 s pause + tones + PBX log delay
        got = h.wait_until(lambda: "4242" in _heard(h) and _heard(h), 20, 1) or _heard(h)
        check("dial string 602,4242# sends 4242 after connect (pause digit)", "4242" in got, f"PBX heard: {got[-1] if got else 'nothing'}")
        # 602 hangs up once it has read the digits: repeat on the echo line (stays up) to inspect the keypad
        try:
            _hangup(alice)
        except AssertionError:
            pass
        alice.get_by_label("Number").fill("600,4242")  # Echo() ends on "#", so no terminator here
        alice.get_by_role("button", name="Call", exact=True).click()
        expect(alice.get_by_role("button", name="Keypad")).to_be_enabled(timeout=15000)
        time.sleep(5)
        alice.get_by_role("button", name="Keypad").click()
        sent = alice.get_by_label("Sent tones")
        expect(sent).to_be_visible(timeout=15000)
        check("keypad shows the tones already sent", "4242" in (sent.inner_text() or ""), sent.inner_text())
        # a held key sends a long tone and is added to the history
        one = alice.get_by_role("button", name="1", exact=True).last  # the in-call keypad is the top one
        _long_press(alice, one, 700)
        time.sleep(0.5)
        check("long-press on an in-call key is recorded once", (sent.inner_text() or "").endswith("1"), sent.inner_text())
    except Exception as e:  # Playwright timeouts are not AssertionErrors
        check("dial string with pause digit", False, str(e).splitlines()[0])
        print("DEBUG alice:", alice.url, alice.inner_text("body")[:400].replace("\n", " | "))
    try:
        _hangup(alice)
    except AssertionError:
        pass

    # ---- #25: ";" waits for confirmation ----
    try:
        alice.get_by_label("Number").fill("602;4242#")
        alice.get_by_role("button", name="Call", exact=True).click()
        send = alice.get_by_role("button", name=re.compile(r"^Send tones 4242#"))
        expect(send).to_be_visible(timeout=15000)
        before = _heard(h).count("4242")
        send.click()
        h.wait_until(lambda: _heard(h).count("4242") > before, 20, 1)
        check("';' waits, then 'Send tones' sends the digits", _heard(h).count("4242") > before, "no new 4242 at the PBX")
        _hangup(alice)
    except AssertionError as e:
        check("wait digit (;)", False, str(e).splitlines()[0])
        try:
            _hangup(alice)
        except AssertionError:
            pass

    # ---- #27: long-press 1 dials the line's voicemail number ----
    rules = {"plus_replacement": "", "strip_country_code": "", "outside_line_prefix": "", "min_length_for_prefix": 7}
    try:
        h.api(alice, "PUT", "/api/profiles/1/settings", {"voicemail_number": "600", "dial_rules": rules})
        alice.reload()
        expect(alice.get_by_label("Number")).to_be_visible(timeout=15000)
        h.wait_ready(alice)
        _long_press(alice, alice.get_by_role("button", name="1", exact=True), 800)
        try:
            expect(alice.get_by_role("button", name="Hang up")).to_be_visible(timeout=15000)
            check("long-press 1 dials the voicemail number (600)", alice.get_by_text("600", exact=True).count() > 0)
            _hangup(alice)
        except AssertionError as e:
            check("long-press 1 dials the voicemail number (600)", False, str(e).splitlines()[0])
        check("long-press 1 does not type a 1", alice.get_by_label("Number").input_value() == "")
        # without a voicemail number: a toast, no call
        h.api(alice, "PUT", "/api/profiles/1/settings", {"voicemail_number": "", "dial_rules": rules})
        _long_press(alice, alice.get_by_role("button", name="1", exact=True), 800)
        time.sleep(1)
        check("no voicemail number: long-press 1 places no call", alice.get_by_role("button", name="Hang up").count() == 0)
    finally:
        h.api(alice, "PUT", "/api/profiles/1/settings", {"voicemail_number": "", "dial_rules": rules})

    # ---- #30: long-press Call -> choose a line for this call only ----
    second = None
    try:
        st, prof = h.api(alice, "POST", "/api/profiles", {"label": "Second", "server_host": "pbx", "username": "1003", "password": "demo-1003", "display_name": "Alice 2"})
        check("alice adds a second line", st in (200, 201), f"status={st}")
        second = (prof or {}).get("id")
        alice.reload()
        expect(alice.get_by_label("Number")).to_be_visible(timeout=15000)
        h.wait_ready(alice)
        alice.get_by_label("Number").fill("600")
        _long_press(alice, alice.get_by_role("button", name="Call", exact=True), 800)
        sheet = alice.get_by_role("dialog", name="Choose line for this call")
        expect(sheet).to_be_visible(timeout=15000)
        check("long-press Call opens the line sheet", True)
        sheet.get_by_role("button", name="Call with Second").click()
        expect(alice.get_by_role("button", name="Hang up")).to_be_visible(timeout=15000)
        check("call is placed on the chosen line", alice.get_by_text("Second").count() > 0)
        _hangup(alice)
        check("the active line did not change", "Second" not in (alice.get_by_role("button", name="Account", exact=True).inner_text() or ""))
        # a plain tap still calls on the active line
        alice.get_by_label("Number").fill("600")
        alice.get_by_role("button", name="Call", exact=True).click()
        expect(alice.get_by_role("button", name="Hang up")).to_be_visible(timeout=15000)
        _hangup(alice)
    except AssertionError as e:
        check("line sheet for this call", False, str(e).splitlines()[0])
        print("DEBUG alice:", alice.url, alice.inner_text("body")[:500].replace("\n", " | "))
        try:
            _hangup(alice)
        except AssertionError:
            pass
    finally:
        if second:
            h.api(alice, "DELETE", f"/api/profiles/{second}")
        alice.reload()
        expect(alice.get_by_label("Number")).to_be_visible(timeout=15000)
        h.wait_ready(alice)
