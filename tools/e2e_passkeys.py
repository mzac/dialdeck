"""Passkeys (round 4, M1: #196) for tools/e2e.py. Needs bob's password ("bob-temp-1" after the earlier steps).

Chromium's CDP virtual authenticator stands in for a real one (ctap2, resident key, user verification on and passed).
Runs on http://localhost (a secure context for WebAuthn; any other plain-http host is refused by the server).

    import e2e_passkeys
    e2e_passkeys.checks(browser, alice, bob, sys.modules[__name__])
"""

import re

from playwright.sync_api import expect

from settings_nav import ACCOUNT, ADMIN, APPEARANCE, CALLS, CONTACTS, HELP, RINGING, open_settings  # noqa: F401


def _open_account(page) -> None:
    open_settings(page, ACCOUNT)
    page.get_by_role("button", name=re.compile("Your account")).click()
    expect(page.get_by_role("heading", name="Your account")).to_be_visible(timeout=10000)


def checks(browser, alice, bob, h) -> None:
    check = h.check
    page = None
    try:
        page = h.new_page(browser)
        h.login(page, "bob", "bob-temp-1")
        expect(page.get_by_role("button", name="Settings", exact=True)).to_be_visible(timeout=15000)

        cdp = page.context.new_cdp_session(page)
        cdp.send("WebAuthn.enable")
        cdp.send(
            "WebAuthn.addVirtualAuthenticator",
            {
                "options": {
                    "protocol": "ctap2",
                    "transport": "internal",
                    "hasResidentKey": True,
                    "hasUserVerification": True,
                    "isUserVerified": True,
                    "automaticPresenceSimulation": True,
                }
            },
        )

        # ---- add a passkey on the Account page (a fresh sign-in needs no password) ----
        _open_account(page)
        expect(page.get_by_role("heading", name="Passkeys")).to_be_visible(timeout=10000)
        page.get_by_label("Name", exact=True).fill("E2E laptop")
        page.get_by_role("button", name="Add a passkey").click()
        expect(page.get_by_text("E2E laptop")).to_be_visible(timeout=15000)
        status, body = h.api(page, "GET", "/api/passkeys")
        check(
            "passkeys: registered and listed without key material",
            status == 200 and len(body["items"]) == 1 and "public_key" not in str(body),
        )

        # ---- sign out, then sign in with the passkey alone ----
        h.api(page, "POST", "/api/auth/logout")
        page.goto(h.BASE)
        # The virtual authenticator auto-approves, so the login page's passkey autofill (conditional UI) may sign in
        # by itself before the button is clicked: either path is a passkey sign-in.
        signed_in = page.get_by_role("button", name="Settings", exact=True)
        try:
            page.get_by_role("button", name="Sign in with a passkey").click(timeout=5000)
        except Exception:  # noqa: BLE001
            pass
        expect(signed_in).to_be_visible(timeout=15000)
        status, me = h.api(page, "GET", "/api/auth/me")
        check("passkeys: signed in with the passkey (no password typed)", status == 200 and me["username"] == "bob")
        _, body = h.api(page, "GET", "/api/passkeys")
        check("passkeys: last used is recorded", bool(body["items"]) and body["items"][0]["last_used_at"] is not None)

        # ---- delete it again (needs the password; the passkey itself would also do) ----
        item_id = body["items"][0]["id"]
        status, _ = h.api(page, "POST", f"/api/passkeys/{item_id}/delete", {})
        check("passkeys: delete without a password or fresh passkey is refused", status == 401)
        status, _ = h.api(page, "POST", f"/api/passkeys/{item_id}/delete", {"password": "bob-temp-1"})
        check("passkeys: delete with the password", status == 200)
    except Exception as e:  # noqa: BLE001
        check(f"passkeys ({type(e).__name__}: {e})", False)
    finally:
        try:
            if page:
                page.context.close()
        except Exception:  # noqa: BLE001
            pass
