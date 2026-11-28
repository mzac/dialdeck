"""Incoming-call checks for tools/e2e.py (round 4, I2: #38 #40 #41 #43 ring style, send to voicemail, remind me).
Needs alice (1001) and bob (1002) signed in and idle on the dialer.

    import e2e_incoming
    e2e_incoming.checks(browser, alice, bob, sys.modules[__name__])
"""

import re
import time

from playwright.sync_api import expect

STYLE_KEY = "dialdeck.ringstyle"


def _idle(page) -> None:
    page.get_by_role("button", name="Phone", exact=True).click()
    if page.get_by_role("button", name="Hang up").count():
        try:
            page.get_by_role("button", name="Hang up").click(timeout=4000)
        except Exception:  # noqa: BLE001  (the call ended by itself while the button was disabled)
            pass
    page.wait_for_timeout(500)
    if page.get_by_role("button", name="Close", exact=True).count():  # the "Busy" / ended screen
        page.get_by_role("button", name="Close", exact=True).click()
    expect(page.get_by_label("Number", exact=True)).to_be_visible(timeout=15000)


def _call_bob(alice) -> None:
    alice.get_by_label("Number", exact=True).fill("1002")
    alice.get_by_role("button", name="Call", exact=True).click()


def _set_style(page, style: dict | None) -> None:
    page.evaluate(
        "([k, v]) => { if (v) localStorage.setItem(k, JSON.stringify(v)); else localStorage.removeItem(k); }",
        [STYLE_KEY, style],
    )
    page.reload()
    expect(page.get_by_label("Number", exact=True)).to_be_visible(timeout=15000)


def checks(browser, alice, bob, h) -> None:
    check = h.check
    _idle(alice)
    _idle(bob)
    try:
        # ---- #43: "Vibrate only" on bob's device ----
        _set_style(bob, {"ringMode": "vibrate"})
        h.wait_ready(bob)
        _call_bob(alice)
        try:
            expect(bob.get_by_role("dialog", name="Incoming call")).to_be_visible(timeout=15000)
            time.sleep(0.5)
            check("Vibrate only: the incoming screen shows", True)
            check("Vibrate only: ringtone() reports vibrate", bob.evaluate("window.dialdeck.ringtone()") == "vibrate")
            # ---- #41: Send to voicemail -> caller gets 486 Busy ----
            bob.get_by_role("button", name="Send to voicemail").click()
            try:
                expect(alice.get_by_text(re.compile("busy", re.I)).first).to_be_visible(timeout=15000)
                check("Send to voicemail: the caller hears busy (486)", True)
            except AssertionError as e:
                check("Send to voicemail: the caller hears busy (486)", False, str(e).splitlines()[0])
        except AssertionError as e:
            check("Vibrate only: the incoming screen shows", False, str(e).splitlines()[0])
        _idle(alice)

        # ---- #40: Remind me -> one pending reminder through the API ----
        for r in h.api(bob, "GET", "/api/reminders")[1] or []:
            h.api(bob, "DELETE", f"/api/reminders/{r['id']}")
        _call_bob(alice)
        try:
            expect(bob.get_by_role("dialog", name="Incoming call")).to_be_visible(timeout=15000)
            bob.get_by_role("button", name="Remind me").click()
            bob.get_by_role("button", name="30 minutes").click()
            time.sleep(1)
            rows = h.api(bob, "GET", "/api/reminders")[1] or []
            check("Remind me lists one reminder", len(rows) == 1 and rows[0]["number"] == "1001", str(rows))
        except AssertionError as e:
            check("Remind me lists one reminder", False, str(e).splitlines()[0])
        for r in h.api(bob, "GET", "/api/reminders")[1] or []:
            h.api(bob, "DELETE", f"/api/reminders/{r['id']}")
        _idle(alice)

        # ---- #38: slide to answer on a phone-sized screen ----
        bob.set_viewport_size({"width": 390, "height": 844})
        _set_style(bob, {"slideToAnswer": True})
        h.wait_ready(bob)
        _call_bob(alice)
        try:
            slider = bob.get_by_role("slider", name="Slide to answer")
            expect(slider).to_be_visible(timeout=15000)
            slider.focus()
            bob.keyboard.press("Enter")
            expect(bob.get_by_role("button", name="Hang up")).to_be_visible(timeout=15000)
            check("Slide to answer answers the call (keyboard)", True)
            bob.get_by_role("button", name="Hang up").click()
        except AssertionError as e:
            check("Slide to answer answers the call (keyboard)", False, str(e).splitlines()[0])
    finally:
        _set_style(bob, None)
        _idle(alice)
        _idle(bob)
