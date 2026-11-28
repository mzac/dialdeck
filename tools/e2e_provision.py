"""QR provisioning + invite link checks for tools/e2e.py (batch F1). Needs alice (admin) and bob signed in.

Integrator: call from e2e.py's main(), e.g.
    import e2e_provision
    e2e_provision.checks(browser, alice, bob, sys.modules[__name__])
Adds new_page contexts of its own (they are closed here). Needs the "Sign in another device" entry on the Settings page
(button name "Sign in another device") only for the UI part; the rest drives the API + the #/provision/<token> route.
"""

from playwright.sync_api import expect


def checks(browser, alice, bob, mod) -> None:
    check = mod.check

    # alice mints a sign-in link for her own account; a fresh browser context opens it and is signed in as alice
    st, j = mod.api(alice, "POST", "/api/provision/qr", {})
    check("alice can create a sign-in link", st == 201 and j and j["path"].startswith("/#/provision/"), str(st))
    link = mod.BASE.rstrip("/") + j["path"]
    fresh = mod.new_page(browser)
    try:
        fresh.goto(link)
        expect(fresh.get_by_role("button", name="Sign in on this device")).to_be_visible(timeout=10000)
        fresh.get_by_role("button", name="Sign in on this device").click()
        expect(fresh.get_by_role("button", name="Phone", exact=True)).to_be_visible(timeout=15000)
        st, me = mod.api(fresh, "GET", "/api/auth/me")
        check("the link signs the new device in as alice", st == 200 and me["username"] == "admin", str(me))
        check("the token is gone from the URL", "provision" not in fresh.url)

        # single use
        other = mod.new_page(browser)
        try:
            other.goto(link)
            expect(other.get_by_text("invalid, expired or already used")).to_be_visible(timeout=10000)
            check("a used link is rejected", True)
        finally:
            other.context.close()
    finally:
        fresh.context.close()

    # admin invite for a new user: set a password, land signed in
    st, inv = mod.api(alice, "POST", "/api/provision/invite", {"username": "dave"})
    check("admin can create an invite for a new user", st == 201 and inv["purpose"] == "invite", str(st))
    st, listed = mod.api(alice, "GET", "/api/provision")
    check("the outstanding invite is listed", any(t["id"] == inv["id"] for t in listed))
    st, _ = mod.api(bob, "GET", "/api/provision")
    check("a non-admin does not see it", st == 200 and _ == [])
    invitee = mod.new_page(browser)
    try:
        invitee.goto(mod.BASE.rstrip("/") + inv["path"])
        invitee.get_by_label("New password", exact=True).fill("dave-pass-123")
        invitee.get_by_label("Confirm new password").fill("dave-pass-123")
        invitee.get_by_role("button", name="Set password and sign in").click()
        expect(invitee.get_by_role("button", name="Phone", exact=True)).to_be_visible(timeout=15000)
        st, me = mod.api(invitee, "GET", "/api/auth/me")
        check("the invite sets the password and signs in", st == 200 and me["username"] == "dave", str(me))
    finally:
        invitee.context.close()

    # revoke works
    st, j2 = mod.api(alice, "POST", "/api/provision/qr", {})
    mod.api(alice, "DELETE", f"/api/provision/{j2['id']}")
    chk = mod.new_page(browser)
    try:
        chk.goto(mod.BASE.rstrip("/") + j2["path"])
        expect(chk.get_by_text("invalid, expired or already used")).to_be_visible(timeout=10000)
        check("a revoked link is rejected", True)
    finally:
        chk.context.close()

    # cleanup: remove dave
    st, users = mod.api(alice, "GET", "/api/users")
    for u in users or []:
        if u["username"] == "dave":
            mod.api(alice, "DELETE", f"/api/users/{u['id']}")
