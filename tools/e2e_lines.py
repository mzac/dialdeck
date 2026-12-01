"""Per-line colour + Settings tab checks for tools/e2e.py (round 3, F3). Needs alice = admin, signed in.

    import e2e_lines
    e2e_lines.checks(browser, alice, bob, sys.modules[__name__])

A new user "erin" gets two accounts (they never need to register): each gets a distinct auto colour, the dialer shows
a colour chip that opens a sheet to switch line, the account form changes the colour, and the old #more hash redirects
to #settings.
"""

import re

from playwright.sync_api import expect


def checks(browser, alice, bob, h) -> None:
    check = h.check
    h.api(alice, "POST", "/api/users", {"username": "erin", "password": "erin-temp-1", "role": "user", "must_change_password": False})
    erin = h.new_page(browser)
    try:
        h.login(erin, "erin", "erin-temp-1")
        expect(erin.get_by_role("button", name="Settings", exact=True)).to_be_visible(timeout=15000)
        for label, user in (("Home", "1004"), ("Work", "1005")):
            st, _ = h.api(erin, "POST", "/api/profiles", {"label": label, "server_host": "pbx", "username": user, "password": "x-" + user, "display_name": "Erin"})
            check(f"erin creates line {label}", st in (200, 201), f"status={st}")
        _, profs = h.api(erin, "GET", "/api/profiles")
        colors = [p.get("color") for p in profs or []]
        check("each line gets a distinct auto colour", len(colors) == 2 and all(colors) and len(set(colors)) == 2, str(colors))

        # old #more bookmark -> #settings
        erin.goto(erin.url.split("#")[0] + "#more")
        try:
            expect(erin.get_by_role("heading", name="Settings", exact=True)).to_be_visible(timeout=15000)
            check("#more opens the Settings page", True)
        except AssertionError:
            check("#more opens the Settings page", False)
        check("#more is rewritten to #settings", erin.url.endswith("#settings"), erin.url)

        # dialer chip
        erin.goto(erin.url.split("#")[0] + "#phone")
        erin.reload()
        chip = erin.get_by_role("button", name="Account", exact=True)
        try:
            expect(chip).to_be_visible(timeout=15000)
            first = chip.get_attribute("data-line-color")
            check("dialer shows a line colour chip", bool(re.match(r"^#[0-9a-f]{6}$", first or "")), str(first))
            chip.click()
            sheet = erin.get_by_role("dialog", name="Choose line")
            other = "Work" if "Home" in chip.inner_text() else "Home"
            sheet.get_by_role("button", name=f"Line {other}").click()
            second = chip.get_attribute("data-line-color")
            check("chip sheet switches the line (colour changes)", second != first, f"{first} -> {second}")
        except AssertionError as e:
            check("dialer shows a line colour chip", False, str(e)[:120])

        # account form colour picker
        try:
            erin.get_by_role("button", name="Accounts", exact=True).click()
            erin.get_by_role("button", name=re.compile(r"^Edit ")).first.click()  # "Edit {account}" (unique names, #182)
            erin.get_by_role("radio", name="Purple line colour").click()
            expect(erin.get_by_role("radio", name="Purple line colour")).to_have_attribute("aria-checked", "true")
            erin.wait_for_timeout(800)
            _, profs = h.api(erin, "GET", "/api/profiles")
            check("account form saves the chosen colour", "#a855f7" in [p.get("color") for p in profs or []], str([p.get("color") for p in profs or []]))
        except Exception as e:  # noqa: BLE001
            check("account form saves the chosen colour", False, str(e)[:160])
        st, _ = h.api(erin, "PUT", "/api/profiles/%d/settings" % profs[0]["id"], {"color": "#123456"})
        check("an off-palette colour is rejected", st == 422, f"status={st}")
    finally:
        erin.close()
