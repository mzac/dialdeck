"""Motion / sheet / first-tab checks for tools/e2e.py (batch N2). Needs alice (1001) and bob (1002) signed in, idle on Phone.

Integrator: call from e2e.py's main() after the Contacts checks:

    import e2e_motion
    e2e_motion.checks(browser, alice, bob, sys.modules[__name__])
"""

import time

from playwright.sync_api import expect

from settings_nav import ACCOUNT, ADMIN, APPEARANCE, CALLS, CONTACTS, HELP, RINGING, open_settings  # noqa: F401


def checks(browser, alice, bob, h) -> None:
    check = h.check

    # ---- Transfer sheet: opens, Esc closes it, focus returns to the trigger -----------------------------------
    try:
        h.wait_ready(alice, 20)
        alice.get_by_label("Number").fill("1002")
        alice.get_by_role("button", name="Call", exact=True).click()
        expect(bob.get_by_role("dialog", name="Incoming call")).to_be_visible(timeout=15000)
        bob.get_by_role("button", name="Answer", exact=True).click()
        trigger = bob.get_by_role("button", name="Transfer", exact=True)
        expect(trigger).to_be_visible(timeout=15000)
        trigger.click()
        dlg = bob.get_by_role("dialog", name="Transfer call")
        expect(dlg).to_be_visible(timeout=10000)
        check("Transfer sheet: aria-modal dialog", dlg.get_attribute("aria-modal") == "true")
        bob.keyboard.press("Escape")
        expect(dlg).not_to_be_visible(timeout=5000)
        check(
            "Transfer sheet: Esc closes it and focus returns to the Transfer button",
            bob.evaluate("() => (document.activeElement?.textContent || '').includes('Transfer')"),
        )
    except Exception as e:
        check("Transfer sheet: Esc + focus return", False, " | ".join(str(e).splitlines()[:3]))
    finally:
        try:
            alice.get_by_role("button", name="Hang up").click()
        except Exception:
            pass
        time.sleep(1)

    # ---- First tab: Recents, reload at `/` (no hash) opens Recents --------------------------------------------
    try:
        open_settings(bob, APPEARANCE)
        sel = bob.get_by_label("Open this tab first")
        expect(sel).to_be_visible(timeout=10000)
        sel.select_option(label="Recents")
        base = bob.url.split("#")[0]
        bob.goto(base)  # no hash
        bob.reload()
        expect(bob.get_by_role("heading", name="Recents")).to_be_visible(timeout=15000)
        check("first tab: Recents opens at / with no hash", bob.url.endswith("#recents"))
    except Exception as e:
        check("first tab: Recents opens at /", False, " | ".join(str(e).splitlines()[:3]))
    finally:
        # restore the default so later checks start on Phone
        try:
            open_settings(bob, APPEARANCE)
            bob.get_by_label("Open this tab first").select_option(label="Phone")
            bob.get_by_role("button", name="Phone", exact=True).first.click()
        except Exception:
            pass

    # ---- Empty Contacts for a new user shows the Import action ------------------------------------------------
    try:
        bob.get_by_role("button", name="Contacts", exact=True).first.click()
        empty = bob.get_by_text("No contacts yet")
        if empty.count():
            btn = bob.get_by_role("button", name="Import", exact=True)
            expect(btn).to_be_visible(timeout=5000)
            btn.click()
            expect(bob.get_by_role("dialog", name="Import contacts")).to_be_visible(timeout=10000)
            check("empty Contacts: Import action opens the import dialog", True)
            bob.keyboard.press("Escape")
        else:
            check("empty Contacts: Import action (skipped, bob already has contacts)", True)
    except Exception as e:
        check("empty Contacts: Import action", False, " | ".join(str(e).splitlines()[:3]))
    finally:
        try:
            bob.get_by_role("button", name="Phone", exact=True).first.click()
        except Exception:
            pass
