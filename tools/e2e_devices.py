"""Devices / sessions checks for tools/e2e.py (batch E1). Needs alice signed in and idle (any page).

Integrator: mount <SignInBanner /> (exported from pages/Devices.tsx) in Layout, then call from e2e.py's main():

    import e2e_devices
    e2e_devices.checks(browser, alice, bob, sys.modules[__name__])

alice is the demo admin, password "admin-pass-1" (set by the first-run login in e2e.py).
"""

import time

from playwright.sync_api import expect

from settings_nav import ACCOUNT, ADMIN, APPEARANCE, CALLS, CONTACTS, HELP, RINGING, open_settings  # noqa: F401


def checks(browser, alice, bob, h) -> None:
    check = h.check
    _, before = h.api(alice, "GET", "/api/devices")  # earlier checks left sessions behind
    before = (before or {}).get("devices", []) if isinstance(before, dict) else []  # {"current": id, "devices": [...]}
    n0 = len(before)
    ids0 = {d.get("id") for d in before}
    second = h.new_page(browser)
    try:
        h.login(second, "admin", "admin-pass-1")
        expect(second.get_by_role("button", name="Phone", exact=True)).to_be_visible(timeout=15000)

        # alice's first page notices the new sign-in (the banner polls; focus triggers an immediate check)
        alice.evaluate("window.dispatchEvent(new Event('focus'))")
        banner = alice.get_by_role("status", name="New sign-in")
        try:
            expect(banner).to_be_visible(timeout=15000)
        except AssertionError:
            alice.reload()
            expect(banner).to_be_visible(timeout=15000)
        check("alice sees a 'New sign-in' banner after a second device signs in", "New sign-in" in banner.inner_text())
        alice.get_by_label("Dismiss new sign-in").click()
        check("dismissing the banner hides it", banner.count() == 0)

        # Devices list: This device + the new one
        open_settings(alice, ACCOUNT)
        devices = alice.get_by_label("Devices", exact=True)
        expect(devices).to_be_visible(timeout=15000)
        # Compare with what the API says now rather than a count taken earlier: the number of sessions left behind by
        # earlier modules depends on which modules ran in this shard.
        _, now = h.api(alice, "GET", "/api/devices")
        now = (now or {}).get("devices", []) if isinstance(now, dict) else []
        n1 = len(now)
        try:
            expect(devices.locator("li")).to_have_count(n1, timeout=15000)
        except AssertionError:  # the list may have been fetched before the second sign-in: reload it once
            alice.reload()
            h.wait_ready(alice)
            open_settings(alice, ACCOUNT)
            devices = alice.get_by_label("Devices", exact=True)
            expect(devices.locator("li")).to_have_count(n1, timeout=30000)
        new_ids = {d.get("id") for d in now} - ids0
        check("Devices lists the new session", bool(new_ids) and devices.locator("li").count() == n1, f"{n0} -> {n1} sessions")
        check("one of them is flagged 'This device'", devices.get_by_text("This device").count() == 1)

        # Revoke the second device from the first
        devices.get_by_role("button", name="Sign out", exact=False).first.click()
        devices.get_by_role("button", name="Sign out", exact=False).first.click()  # confirm
        expect(devices.locator("li")).to_have_count(n1 - 1, timeout=15000)
        check("revoked device disappears from the list", devices.locator("li").count() == n1 - 1)

        # the second device's next API call bounces it to the login page; the first stays signed in
        time.sleep(0.5)
        status, _ = h.api(second, "GET", "/api/devices")
        check("revoked device gets 401 from the API", status == 401, f"status={status}")
        second.reload()
        expect(second.get_by_role("button", name="Sign in", exact=True)).to_be_visible(timeout=15000)
        check("revoked device is back on the login page", True)
        status, _ = h.api(alice, "GET", "/api/devices")
        check("alice's first device stays signed in", status == 200, f"status={status}")
    finally:
        second.context.close()
        alice.get_by_role("button", name="Phone", exact=True).click()
