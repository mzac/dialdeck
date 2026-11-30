"""Account page, settings sync and export/import checks for tools/e2e.py (round 4, P1: #190 #191 #192).
Needs bob signed in on `bob` (a page) and a second browser context factory. Requires the integrator's Settings row
that opens the Account page and the call to syncOnSignIn() after sign-in.

    import e2e_account
    e2e_account.checks(browser, bob, carol_page_factory, sys.modules[__name__])

`carol_page_factory()` returns a page signed in as a second user with no data; `bob_second_context()` is built here
from `bob.context.browser`.
"""

import json
import re

from playwright.sync_api import expect


def _open_account(page) -> None:
    page.get_by_role("button", name="More", exact=True).click()
    page.get_by_role("button", name=re.compile("Your account")).click()
    expect(page.get_by_role("heading", name="Your account")).to_be_visible(timeout=10000)


def checks(browser, bob, carol_page_factory, h) -> None:
    check = h.check

    # ---- #191: accent set on one browser context reaches a second context signed in as the same user ----
    try:
        # N1's accent picker stores its choice under a synced key; theme is the key that exists today
        bob.evaluate("localStorage.setItem('dialdeck.theme', 'dark')")
        bob.wait_for_timeout(2500)  # debounce (1.5 s) + request
        status, body = h.api(bob, "GET", "/api/account/ui-prefs")
        check("settings sync: the server holds the change", status == 200 and body["data"].get("dialdeck.theme") == "dark")
        ctx2 = browser.new_context()
        try:
            p2 = ctx2.new_page()
            h.login(p2, "bob")  # the e2e module's sign-in helper
            p2.wait_for_timeout(2000)
            theme = p2.evaluate("localStorage.getItem('dialdeck.theme')")
            check("settings sync: a second browser gets the theme", theme == "dark")
            leaked = p2.evaluate("Object.keys(localStorage).filter(k => /dialdeck\\.(dev|audio|applock)/.test(k)).length")
            check("settings sync: device keys are not synced", leaked == 0)
        finally:
            ctx2.close()
    except Exception as e:  # noqa: BLE001
        check(f"settings sync ({type(e).__name__})", False)

    # ---- #190: display name ----
    try:
        _open_account(bob)
        bob.get_by_label("Display name").fill("Bobby")
        bob.get_by_role("button", name="Save", exact=True).click()
        status, body = h.api(bob, "GET", "/api/account")
        check("account: display name saved", status == 200 and body["display_name"] == "Bobby")
    except Exception as e:  # noqa: BLE001
        check(f"account page ({type(e).__name__})", False)

    # ---- #192: export from bob, import into carol after her own preview + confirm ----
    try:
        for n in ("Ann", "Bo", "Cy"):
            status, _ = h.api(bob, "POST", "/api/contacts", {"name": n, "numbers": [{"label": "mobile", "number": "55500" + str(ord(n[0]))}]})
        status, doc = h.api(bob, "GET", "/api/account/export")
        text = json.dumps(doc).lower()
        check("export: three contacts and no secrets", len(doc.get("contacts", [])) >= 3 and "ciphertext" not in text and "password" not in text.replace("re-enter", ""))
        carol = carol_page_factory()
        _open_account(carol)
        carol.get_by_label("Import from a file").set_input_files(
            files=[{"name": "dialdeck-export.json", "mimeType": "application/json", "buffer": json.dumps(doc).encode()}]
        )
        expect(carol.get_by_role("region", name="What this file would add")).to_be_visible(timeout=10000)
        _, before = h.api(carol, "GET", "/api/contacts")
        check("import: preview writes nothing", len(before) == 0)
        carol.get_by_role("button", name="Import", exact=True).click()
        h.wait_until(lambda: len(h.api(carol, "GET", "/api/contacts")[1]) >= 3, timeout=15, interval=0.5)
        _, after = h.api(carol, "GET", "/api/contacts")
        check("import: carol has bob's contacts after confirming", len(after) >= 3)
    except Exception as e:  # noqa: BLE001
        check(f"export / import ({type(e).__name__})", False)
