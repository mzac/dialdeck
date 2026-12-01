"""CardDAV contact-sync checks for tools/e2e.py (batch H1). Needs alice (1001) and bob (1002) signed in and idle.

Stack requirements (the integrator's `fixtures` container): OUTBOUND_ALLOWED_HOSTS=fixtures,
OUTBOUND_ALLOW_PRIVATE=true, CARDDAV_CA_PEM=<fixture CA>, and AddressBooksSection mounted in Settings.
The fixture serves /dav/bob/ (user bob, password demo-pass) with a card "Dora CardDAV" holding number 1001.

    import e2e_carddav
    e2e_carddav.checks(browser, alice, bob, sys.modules[__name__])
"""

from playwright.sync_api import expect

from settings_nav import ACCOUNT, ADMIN, APPEARANCE, CALLS, CONTACTS, HELP, RINGING, open_settings  # noqa: F401

BOOK = "Fixtures"


def checks(browser, alice, bob, mod) -> None:
    check = mod.check
    try:
        open_settings(bob, CONTACTS)
        bob.get_by_role("button", name="Add address book").click()
        bob.get_by_label("Address book name").fill(BOOK)
        bob.get_by_label("Address book URL").fill("https://fixtures:8443/dav/bob/")
        bob.get_by_label("Address book username").fill("bob")
        bob.get_by_label("Address book app password").fill("demo-pass")
        bob.get_by_role("button", name="Add and sync").click()
        expect(bob.get_by_text("2 contacts")).to_be_visible(timeout=20000)
        check("carddav: bob's address book syncs 2 contacts", True)
        mod.shot(bob, "70-carddav-settings")

        pw_leak = bob.evaluate(
            "fetch('/api/carddav/accounts').then(r => r.text()).then(t => t.includes('demo-pass'))"
        )
        check("carddav: password is never returned by the API", pw_leak is False)

        bob.get_by_role("button", name=f"Sync address book {BOOK}").click()
        expect(bob.get_by_role("status", name=f"Sync error for {BOOK}")).to_have_count(0)
        check("carddav: Sync now succeeds without an error", True)

        bob.get_by_role("button", name="Contacts", exact=True).click()
        expect(bob.get_by_text("Dora CardDAV").first).to_be_visible(timeout=15000)
        check("carddav: Dora CardDAV shows in Contacts", True)
        check("carddav: remote contact carries the address-book badge", bob.get_by_text(BOOK).count() > 0)
        mod.shot(bob, "71-carddav-contacts")

        bob.get_by_role("button", name="Phone", exact=True).click()
        alice.get_by_role("button", name="Phone", exact=True).click()
        alice.get_by_label("Number").fill("1002")
        alice.get_by_role("button", name="Call", exact=True).click()
        incoming = bob.get_by_role("dialog", name="Incoming call")
        expect(incoming).to_be_visible(timeout=15000)
        check("carddav: incoming screen shows the CardDAV name", "Dora CardDAV" in incoming.inner_text())
        mod.shot(bob, "72-carddav-incoming")
        alice.get_by_role("button", name="Hang up").click()
    except Exception as e:  # noqa: BLE001
        check("carddav: flow completed", False, repr(e)[:200])
    finally:
        # clean up so a rerun starts fresh
        bob.evaluate(
            "fetch('/api/carddav/accounts').then(r => r.json()).then(j => Promise.all(j.accounts.map(a => "
            "fetch('/api/carddav/accounts/' + a.id, {method: 'DELETE'}))))"
        )
        bob.reload()  # drop the cached CardDAV contacts so later modules label calls normally
        mod.wait_ready(bob, 30)
