"""Directory checks for tools/e2e.py (batch H3): household directory, user directory + quick-call, duplicate merge.
Needs alice (1001, admin) and bob (1002) signed in and idle on Phone.

Integrator: call from e2e.py's main() after e2e_contacts2.checks, before e2e_calls (bob must have no "Al" contacts):

    import e2e_directory
    e2e_directory.checks(browser, alice, bob, sys.modules[__name__])

Needs the H3 router mounted (backend/main.py), DirectorySection mounted in Settings and the household admin page
(AdminDirectory) mounted for admins. This script drives the household entry and the opt-in through the API (the
same calls the UI makes), then checks the UI in bob's browser. "carol" is a third user whose listed extension is
alice's 1001, so tapping Call on carol's row rings alice (the demo PBX has no 1003 phone).
"""

from playwright.sync_api import expect

from settings_nav import ADMIN, open_settings


def checks(browser, alice, bob, h) -> None:
    try:
        _checks(browser, alice, bob, h)
    finally:  # leave no household entries, no carol and no "Al" contacts behind
        _, d = h.api(alice, "GET", "/api/directory")
        for e in (d or {}).get("shared", []):
            h.api(alice, "DELETE", f"/api/admin/directory/shared/{e['id']}")
        _, users = h.api(alice, "GET", "/api/users")
        for u in users or []:
            if u["username"] == "carol":
                h.api(alice, "DELETE", f"/api/users/{u['id']}")
        _, cs = h.api(bob, "GET", "/api/contacts")
        for c in cs or []:
            if c["name"] in ("Al", "Albert"):
                h.api(bob, "DELETE", f"/api/contacts/{c['id']}")
        for pg in (alice, bob):  # drop the cached directory (carol, Plumber) so later modules see a clean app
            pg.reload()
            h.wait_ready(pg, 30)


def _checks(browser, alice, bob, h) -> None:
    check = h.check

    # ---- household directory (#7): admin writes, bob reads --------------------------------------------------
    st, _ = h.api(alice, "POST", "/api/admin/directory/shared", {"name": "Plumber", "numbers": [{"label": "work", "number": "5550100"}]})
    check("admin adds a household entry", st == 201, str(st))
    st, _ = h.api(bob, "POST", "/api/admin/directory/shared", {"name": "Hacker", "numbers": []})
    check("a non-admin cannot write the household directory", st == 403, str(st))
    bob.get_by_role("button", name="Contacts", exact=True).click()
    bob.reload()
    bob.get_by_role("button", name="Contacts", exact=True).click()
    row = bob.get_by_role("button", name="Plumber")
    expect(row).to_be_visible(timeout=15000)
    check("bob sees the household entry with its badge", "Household" in row.inner_text(), row.inner_text())
    row.click()
    check("household entries are read-only (copy, no edit)", bob.get_by_label("Copy to my contacts").is_visible() and bob.get_by_label("Edit contact").count() == 0)
    bob.get_by_label("Back to contacts").click()

    # ---- user directory (#8) + quick-call (#102) ------------------------------------------------------------
    st, _ = h.api(alice, "POST", "/api/users", {"username": "carol", "password": "carol-temp-1", "must_change_password": False})
    carol = h.new_page(browser)
    h.login(carol, "carol", "carol-temp-1")
    expect(carol.get_by_role("button", name="Settings", exact=True).first).to_be_visible(timeout=15000)  # signed in
    st0, d0 = h.api(carol, "GET", "/api/directory")
    check("an unlisted user is not in the directory", st0 == 200 and all(u["name"] != "carol" for u in d0["users"]))
    st, _ = h.api(carol, "PUT", "/api/me/directory", {"listed": True, "display_name": "carol", "extension": "1001"})
    check("carol opts in to the directory", st == 200, str(st))
    bob.reload()
    bob.get_by_role("button", name="Contacts", exact=True).click()
    expect(bob.get_by_role("button", name="carol User")).to_be_visible(timeout=15000)
    check("bob sees carol with her extension", "1001" in bob.get_by_role("button", name="carol User").inner_text())
    bob.get_by_role("button", name="Call carol 1001").click()
    try:
        expect(alice.get_by_role("dialog", name="Incoming call")).to_be_visible(timeout=15000)
        ok = True
    except AssertionError:
        ok = False
    check("quick-call from the user directory rings the extension", ok)
    if ok:
        bob.get_by_role("button", name="Hang up").first.click()
    carol.context.close()

    # ---- duplicate merge (#14) ---------------------------------------------------------------------------------
    for n in ("Al", "Albert"):
        h.api(bob, "POST", "/api/contacts", {"name": n, "numbers": [{"label": "mobile", "number": "5550777"}], "notes": n})
    bob.reload()
    bob.get_by_role("button", name="Contacts", exact=True).click()
    expect(bob.get_by_role("button", name="Merge", exact=True)).to_be_visible(timeout=15000)
    bob.get_by_role("button", name="Merge", exact=True).click()
    dlg = bob.get_by_role("dialog", name="Merge contacts")
    expect(dlg).to_be_visible()
    dlg.get_by_role("button", name="Merge", exact=True).click()
    expect(dlg).to_be_hidden(timeout=15000)
    st, lst = h.api(bob, "GET", "/api/contacts")
    left = [c for c in lst if c["name"] in ("Al", "Albert")]
    check("merging two duplicates leaves one contact", len(left) == 1 and len(left[0]["numbers"]) == 1, str(left))
    if left:
        h.api(bob, "DELETE", f"/api/contacts/{left[0]['id']}")
    h.api(alice, "GET", "/api/directory")

    # #85: the household directory page (opened from Settings) has a Back button that returns to Settings
    try:
        open_settings(alice, ADMIN)
        alice.get_by_role("button", name="Household directory").click()
        expect(alice.get_by_role("heading", name="Household directory")).to_be_visible(timeout=15000)
        alice.get_by_role("button", name="Back", exact=True).click()
        expect(alice.get_by_role("heading", level=1, name="Admin", exact=True)).to_be_visible(timeout=15000)
        check("household directory: Back returns to Settings", True)
    except Exception as e:  # noqa: BLE001
        check("household directory: Back returns to Settings", False, str(e).splitlines()[0])
    finally:  # later modules expect alice on the Phone screen
        alice.get_by_role("button", name="Phone", exact=True).first.click()
        expect(alice.get_by_label("Number", exact=True)).to_be_visible(timeout=15000)
