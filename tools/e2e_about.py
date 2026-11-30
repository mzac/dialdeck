"""Settings > About / Help and the top-row Sign out (batch S1). Needs alice = admin (signed in, phone ready) and bob =
non-admin, both on the Phone page.

Integrator: call from e2e.py's main() once both phones are registered:

    import e2e_about
    e2e_about.checks(browser, alice, bob, sys.modules[__name__])

Covers: About shows the running version and a Copy button; the server panel is admin-only (403 for bob); Help opens and
shows troubleshooting and the Copy diagnostics button; the support contact shows when the admin sets it (and the
one-tap dial button for an extension); Sign out sits in the "Signed in as" row, visible without scrolling at 390px,
and signs out. The last step signs bob out, so run it after the other checks that need bob.
"""

import re

from playwright.sync_api import expect


def _open_settings(page):
    page.get_by_role("button", name="Settings", exact=True).click()
    expect(page.get_by_text("Signed in as")).to_be_visible(timeout=10000)


def checks(browser, alice, bob, h) -> None:
    check = h.check

    # ---- admin-only server panel: API ----------------------------------------------------------------------
    status, _ = h.api(bob, "GET", "/api/about/server")
    check("non-admin gets 403 on /api/about/server", status == 403, f"status={status}")
    status, body = h.api(alice, "GET", "/api/about/server")
    check("admin reads the server panel data", status == 200 and body and "migrations" in body, f"status={status}")
    status, build = h.api(bob, "GET", "/api/about/build")
    check("any user reads the build info", status == 200 and bool(build and build.get("version")), f"status={status}")

    # ---- About ------------------------------------------------------------------------------------------
    _open_settings(alice)
    alice.get_by_role("button", name="About", exact=True).click()
    try:
        expect(alice.get_by_test_id("about-version")).to_have_text(re.compile(r"\S+"), timeout=10000)
        check("About shows the running version", True)
    except AssertionError:
        check("About shows the running version", False)
    check("About has a Copy button", alice.get_by_role("button", name="Copy version info").count() == 1)
    check("About lists the links", alice.get_by_role("link", name="Security policy (report a vulnerability)").count() == 1)
    try:
        expect(alice.get_by_role("region", name="Server (admins)")).to_be_visible(timeout=10000)
        check("admin sees the server panel", True)
    except AssertionError:
        check("admin sees the server panel", False)
    h.shot(alice, "about")
    alice.get_by_role("button", name="Back", exact=True).click()

    _open_settings(bob)
    bob.get_by_role("button", name="About", exact=True).click()
    expect(bob.get_by_test_id("about-version")).to_have_text(re.compile(r"\S+"), timeout=10000)
    check("non-admin does not see the server panel", bob.get_by_role("region", name="Server (admins)").count() == 0)
    bob.get_by_role("button", name="Back", exact=True).click()

    # ---- Help + support contact ------------------------------------------------------------------------
    status, _ = h.api(alice, "PUT", "/api/admin/settings", {"values": {"SUPPORT_CONTACT": "IT desk e2e", "SUPPORT_EXTENSION": "2000"}})
    check("admin sets the support contact", status == 200, f"status={status}")
    bob.reload()
    _open_settings(bob)
    bob.get_by_role("button", name="Help", exact=True).click()
    try:
        expect(bob.get_by_role("heading", name="Help")).to_be_visible(timeout=10000)
        check("Help opens", True)
    except AssertionError:
        check("Help opens", False)
    check("Help shows Troubleshooting", bob.get_by_role("region", name="Troubleshooting").count() == 1)
    check("Help has Copy diagnostics", bob.get_by_role("button", name="Copy diagnostics").count() == 1)
    try:
        expect(bob.get_by_text("IT desk e2e")).to_be_visible(timeout=10000)
        check("Help shows the support contact when set", True)
    except AssertionError:
        check("Help shows the support contact when set", False)
    check("support extension has a one-tap dial button", bob.get_by_role("button", name=re.compile(r"Call support \(2000\)")).count() == 1)
    h.shot(bob, "help")
    h.api(alice, "PUT", "/api/admin/settings", {"values": {"SUPPORT_CONTACT": "", "SUPPORT_EXTENSION": ""}})
    bob.get_by_role("button", name="Back", exact=True).click()

    # ---- Sign out in the top row (390px, no scrolling) -------------------------------------------------
    bob.set_viewport_size({"width": 390, "height": 800})
    _open_settings(bob)
    btn = bob.get_by_role("button", name="Sign out of DialDeck")
    check("top Sign out is in view without scrolling", btn.is_visible() and (btn.bounding_box() or {"y": 9999})["y"] < 400)
    box = btn.bounding_box() or {"height": 0, "x": 0, "width": 0}
    check("top Sign out is at least 44px tall and inside the screen", box["height"] >= 44 and box["x"] + box["width"] <= 390)
    h.shot(bob, "signout-top")
    btn.click()
    try:
        expect(bob.get_by_role("button", name="Sign in")).to_be_visible(timeout=10000)
        check("top Sign out returns to the login screen", True)
    except AssertionError:
        check("top Sign out returns to the login screen", False)
