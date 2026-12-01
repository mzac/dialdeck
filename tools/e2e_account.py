"""Account page, settings sync and export/import checks for tools/e2e.py (round 4, P1: #190 #191 #192).
Needs alice (admin) and bob signed in. It creates a third user, carol, and a second browser context for bob.
Requires the integrator's Settings row that opens the Account page and the call to syncOnSignIn() after sign-in.

    import e2e_account
    e2e_account.checks(browser, alice, bob, sys.modules[__name__])
"""

import json
import re

from playwright.sync_api import expect

from settings_nav import ACCOUNT, ADMIN, APPEARANCE, CALLS, CONTACTS, HELP, RINGING, open_settings  # noqa: F401


def _open_account(page) -> None:
    open_settings(page, ACCOUNT)
    page.get_by_role("button", name=re.compile("Your account")).click()
    expect(page.get_by_role("heading", name="Your account")).to_be_visible(timeout=10000)


def _secret_key_names(node, found: list[str]) -> None:
    """Every KEY (not value) in the document that names a password, ciphertext or secret."""
    if isinstance(node, dict):
        for k, v in node.items():
            if re.search(r"password|ciphertext|secret|encrypted", k, re.I):
                found.append(k)
            _secret_key_names(v, found)
    elif isinstance(node, list):
        for v in node:
            _secret_key_names(v, found)


def checks(browser, alice, bob, h) -> None:
    check = h.check
    ctx2 = None

    # ---- #191: a setting changed on one browser reaches a second browser signed in as the same user ----
    try:
        bob.evaluate("localStorage.setItem('dialdeck.theme', 'light')")
        bob.wait_for_timeout(3000)  # debounce (1.5 s) + request
        status, body = h.api(bob, "GET", "/api/account/ui-prefs")
        check("settings sync: the server holds the change", status == 200 and body["data"].get("dialdeck.theme") == "light")
        p2 = h.new_page(browser)
        ctx2 = p2.context
        h.login(p2, "bob", "bob-temp-1")
        p2.wait_for_timeout(2500)
        check("settings sync: a second browser gets the theme", p2.evaluate("localStorage.getItem('dialdeck.theme')") == "light")
        leaked = p2.evaluate("Object.keys(localStorage).filter(k => /dialdeck\\.(dev|audio|applock)/.test(k)).length")
        check("settings sync: device keys are not synced", leaked == 0)
        _, doc = h.api(bob, "GET", "/api/account/ui-prefs")
        check("settings sync: nothing device-specific on the server", not any(re.search(r"\.(dev|audio|applock)", k) for k in doc["data"]))
    except Exception as e:  # noqa: BLE001
        check(f"settings sync ({type(e).__name__})", False)
    finally:
        try:
            if ctx2:
                ctx2.close()
        except Exception:  # noqa: BLE001
            pass

    # ---- #190: display name ----
    try:
        _open_account(bob)
        bob.get_by_label("Display name").fill("Bobby")
        bob.get_by_role("button", name="Save", exact=True).click()
        h.wait_until(lambda: (h.api(bob, "GET", "/api/account")[1] or {}).get("display_name") == "Bobby", timeout=10, interval=0.5)
        status, body = h.api(bob, "GET", "/api/account")
        check("account: display name saved", status == 200 and body["display_name"] == "Bobby")
    except Exception as e:  # noqa: BLE001
        check(f"account page ({type(e).__name__})", False)

    # ---- #192: export from bob, import into carol after her own preview + confirm ----
    try:
        h.api(alice, "POST", "/api/users", {"username": "carol", "password": "carol-temp-1", "role": "user", "must_change_password": False})
        for i, n in enumerate(("Ann", "Bo", "Cy")):
            h.api(bob, "POST", "/api/contacts", {"name": n, "numbers": [{"label": "mobile", "number": f"5550010{i}"}]})
        status, doc = h.api(bob, "GET", "/api/account/export")
        doc.pop("re_enter", None)  # the "re-enter" list names passwords on purpose; the data must not hold any
        bad: list[str] = []
        _secret_key_names(doc, bad)
        check("export: three contacts and no secret fields", len(doc.get("contacts", [])) >= 3 and not bad, f"{bad}")
        carol = h.new_page(browser)
        h.login(carol, "carol", "carol-temp-1")
        expect(carol.get_by_role("button", name="Settings", exact=True)).to_be_visible(timeout=15000)
        _open_account(carol)
        carol.get_by_label("Import from a file").set_input_files(
            files=[{"name": "dialdeck-export.json", "mimeType": "application/json", "buffer": json.dumps({**doc, "re_enter": []}).encode()}]
        )
        expect(carol.get_by_role("region", name="What this file would add")).to_be_visible(timeout=10000)
        _, before = h.api(carol, "GET", "/api/contacts")
        check("import: preview writes nothing", len(before) == 0)
        carol.get_by_role("button", name="Import", exact=True).click()
        h.wait_until(lambda: len(h.api(carol, "GET", "/api/contacts")[1] or []) >= 3, timeout=15, interval=0.5)
        _, after = h.api(carol, "GET", "/api/contacts")
        check("import: carol has bob's contacts after confirming", len(after) >= 3)
        carol.context.close()
    except Exception as e:  # noqa: BLE001
        check(f"export / import ({type(e).__name__})", False)
