"""Contacts checks for tools/e2e.py (batch B2). Needs alice (1001) and bob (1002) signed in, idle on the Phone page.

Integrator: add the Contacts tab/page first, then call from e2e.py's main(), before the alice -> bob audio call so
bob's incoming screen is checked against his new contact (replace/extend the existing "Alice" caller-ID check):

    import e2e_contacts
    e2e_contacts.checks(browser, alice, bob, sys.modules[__name__])
"""

import time

from playwright.sync_api import expect


def checks(browser, alice, bob, h) -> None:
    check = h.check
    bob.get_by_role("button", name="Contacts", exact=True).click()
    bob.get_by_label("Add contact").click()
    dlg = bob.get_by_role("dialog", name="Add contact")
    expect(dlg).to_be_visible(timeout=15000)
    dlg.get_by_label("Name", exact=True).fill("Alice Demo")
    dlg.get_by_label("Number 1", exact=True).fill("1001")
    dlg.get_by_role("button", name="Save").click()
    expect(dlg).not_to_be_visible(timeout=15000)
    check("bob's new contact 'Alice Demo' appears in the list", bob.get_by_text("Alice Demo").first.is_visible())

    bob.get_by_label("Search contacts").fill("zzz")
    check("contact search hides non-matches", bob.get_by_text("Alice Demo").count() == 0)
    bob.get_by_label("Search contacts").fill("1001")
    check("contact search matches by number", bob.get_by_text("Alice Demo").first.is_visible())
    bob.get_by_label("Search contacts").fill("")

    bob.get_by_text("Alice Demo").first.click()
    check("contact detail shows a call button for 1001", bob.get_by_label("Call mobile 1001").is_visible())
    bob.get_by_label("Back to contacts").click()
    bob.get_by_role("button", name="Phone", exact=True).click()

    # alice calls bob: bob's incoming screen resolves the number to his contact name
    h.wait_ready(alice, 20)
    alice.get_by_label("Number").fill("1002")
    alice.get_by_role("button", name="Call", exact=True).click()
    try:
        inc = bob.get_by_role("dialog", name="Incoming call")
        expect(inc).to_be_visible(timeout=15000)
        check("bob's incoming screen shows the contact name 'Alice Demo'", "Alice Demo" in inc.inner_text())
    finally:
        alice.get_by_role("button", name="Hang up").click()
        time.sleep(1)

    # cleanup so later checks see the original caller name
    bob.get_by_role("button", name="Contacts", exact=True).click()
    bob.get_by_text("Alice Demo").first.click()
    bob.get_by_label("Delete contact").click()
    bob.get_by_role("alertdialog").get_by_role("button", name="Delete").click()
    expect(bob.get_by_text("Alice Demo")).to_have_count(0, timeout=15000)
    bob.get_by_role("button", name="Phone", exact=True).click()
