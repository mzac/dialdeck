"""PWA / OS-integration checks for tools/e2e.py (batch E2).

Needs alice (1001) and bob (1002) signed in and idle on the dialer. Call it from e2e.py's main():

    import e2e_pwa
    e2e_pwa.checks(browser, alice, bob, sys.modules[__name__])
"""

import json
import re

from playwright.sync_api import expect


def checks(browser, alice, bob, mod):
    check = mod.check

    # manifest
    base = alice.url.split("#")[0].split("?")[0]
    m = json.loads(alice.request.get(base.rstrip("/") + "/manifest.webmanifest").text())
    names = [s.get("name") for s in m.get("shortcuts", [])]
    check("pwa: manifest shortcuts", {"Dialpad", "Recents", "Contacts"} <= set(names), str(names))
    check("pwa: manifest share_target + id", m.get("share_target", {}).get("method") == "GET" and bool(m.get("id")), str(m.get("share_target")))

    # share target prefills the dialer
    alice.goto(base + "?share=call%20me%20on%20%2B15551234567")
    mod.wait_ready(alice, 30)
    try:
        expect(alice.get_by_label("Number")).to_have_value(re.compile(r"\+?1[\s().-]*555[\s().-]*123[\s().-]*4567"), timeout=15000)
        check("pwa: ?share= prefills the dialer", True)
    except AssertionError as e:
        check("pwa: ?share= prefills the dialer", False, str(e)[:200])
    alice.get_by_label("Number").fill("")

    # in a call: tab title, return bar mute / hang up
    alice.get_by_label("Number").fill("1002")
    alice.get_by_role("button", name="Call", exact=True).click()
    expect(bob.get_by_role("dialog", name="Incoming call")).to_be_visible(timeout=15000)
    check("pwa: callee tab title shows ringing", "Ringing" in bob.title(), bob.title())
    bob.get_by_role("button", name="Answer", exact=True).click()
    expect(alice.get_by_role("button", name="Hang up")).to_be_visible(timeout=15000)
    try:
        expect(alice.get_by_role("button", name="Mute", exact=True)).to_be_enabled(timeout=15000)
    except AssertionError:
        pass
    check("pwa: tab title shows in call", "In call" in alice.title(), alice.title())

    alice.get_by_role("button", name=re.compile(r"(^|\s)Recents$")).click()
    bar = alice.get_by_role("group", name="Return to call")
    try:
        expect(bar).to_be_visible(timeout=15000)
        bar.get_by_role("button", name="Mute", exact=True).click()
        expect(bar.get_by_role("button", name="Unmute", exact=True)).to_be_visible(timeout=15000)
        alice.get_by_role("button", name="Phone", exact=True).click()
        expect(alice.get_by_role("button", name="Unmute", exact=True)).to_be_visible(timeout=15000)
        check("pwa: return bar Mute toggles the call", True)
        alice.get_by_role("button", name=re.compile(r"(^|\s)Recents$")).click()
        bar.get_by_role("button", name="Hang up").click()
        expect(bob.get_by_role("button", name="Hang up")).to_have_count(0, timeout=15000)
        check("pwa: return bar Hang up ends the call", True)
    except AssertionError as e:
        check("pwa: return bar Mute / Hang up", False, str(e)[:200])
        for p in (alice, bob):
            if p.get_by_role("button", name="Hang up").count():
                p.get_by_role("button", name="Hang up").first.click()
    alice.get_by_role("button", name="Phone", exact=True).click()
    expect(alice.get_by_label("Number")).to_be_visible(timeout=15000)
    check("pwa: title restored when idle", "In call" not in alice.title() and "Ringing" not in alice.title(), alice.title())
