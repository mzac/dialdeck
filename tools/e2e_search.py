"""Dialer search checks for tools/e2e.py (batch D2). Needs alice (1001) and bob (1002) signed in, idle on the Phone page.

Integrator: call from e2e.py's main() once both phones are registered (before or after the audio calls):

    import e2e_search
    e2e_search.checks(browser, alice, bob, sys.modules[__name__])

alice creates a contact "Echo Tester" = 600 through the API, then:
 - typing 3-2-4-6 (E-C-H-O) shows "Suggestion Echo Tester 600"; tapping it calls the echo test with audio
 - the same contact is found by name in the global search sheet
 - bob misses a call from alice and the "Call back" chip shows on his empty dialer
"""

import time

from playwright.sync_api import expect


def checks(browser, alice, bob, h) -> None:
    check = h.check
    h.wait_ready(alice, 20)
    status, created = h.api(alice, "POST", "/api/contacts", {"name": "Echo Tester", "numbers": [{"label": "mobile", "number": "600"}]})
    check("create contact Echo Tester 600 via API", status in (200, 201), f"status={status}")
    cid = (created or {}).get("id")
    alice.reload()
    h.wait_ready(alice, 30)
    try:
        num = alice.get_by_label("Number")
        for k in "3246":
            alice.get_by_role("button", name=k, exact=True).click()
        sug = alice.get_by_label("Suggestion Echo Tester 600")
        try:
            expect(sug).to_be_visible(timeout=5000)
            check("T9 3246 suggests Echo Tester", True)
        except AssertionError:
            check("T9 3246 suggests Echo Tester", False)
        check("recognised-number hint is hidden until the number matches", alice.get_by_label("Contact Echo Tester").count() == 0)

        # keyboard: ArrowDown selects, Enter calls
        num.focus()
        alice.keyboard.press("ArrowDown")
        check("ArrowDown marks the first suggestion selected", sug.get_attribute("aria-selected") == "true")

        sug.click()
        try:
            expect(alice.get_by_role("button", name="Hang up")).to_be_visible(timeout=8000)
            s = h.wait_media(alice, 3)
            check("tapping the suggestion calls the echo test with audio", s.get("bytesReceived", 0) > 0, f"recv={s.get('bytesReceived')}B")
            alice.get_by_role("button", name="Hang up").click()
            expect(alice.get_by_label("Number")).to_be_visible(timeout=5000)
        except AssertionError as e:
            check("tapping the suggestion calls the echo test with audio", False, str(e).splitlines()[0])

        # recognised number: typing the full number shows the contact name
        alice.get_by_label("Number").fill("600")
        check("typing 600 shows the contact name under the field", alice.get_by_label("Contact Echo Tester").is_visible())
        alice.get_by_label("Number").fill("")

        # global search
        alice.get_by_label("Search", exact=True).click()
        dlg = alice.get_by_role("dialog", name="Global search")
        expect(dlg).to_be_visible(timeout=5000)
        dlg.get_by_label("Search everything").fill("echo")
        check("global search finds Echo Tester by name", dlg.get_by_label("Result Echo Tester 600").is_visible())
        alice.keyboard.press("Escape")
        expect(dlg).not_to_be_visible(timeout=3000)
        alice.get_by_label("Number").blur()
        alice.keyboard.press("/")
        check("'/' opens the global search", dlg.is_visible())
        alice.keyboard.press("Escape")

        # call-back chip: alice rings bob and hangs up before he answers
        h.wait_ready(bob, 20)
        alice.get_by_label("Number").fill("1002")
        alice.get_by_role("button", name="Call", exact=True).click()
        try:
            expect(bob.get_by_role("dialog", name="Incoming call")).to_be_visible(timeout=15000)
        finally:
            alice.get_by_role("button", name="Hang up").click()
        time.sleep(1)
        chip = bob.get_by_label("Call back", exact=False)
        try:
            expect(chip.first).to_be_visible(timeout=25000)
            check("call-back chip appears after a missed call", "missed" in chip.first.inner_text())
        except AssertionError:
            check("call-back chip appears after a missed call", False)
    finally:
        if cid:
            h.api(alice, "DELETE", f"/api/contacts/{cid}")
