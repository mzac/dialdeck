"""Recents power-feature checks for tools/e2e.py (batch K1): pin, tag filter, bulk delete + undo.
Needs alice (1001) signed in and idle on the Phone page, with at least 2 history rows.

Integrator: call from e2e.py's main() after the calls checks (alice must already have call history):

    import e2e_recents2
    e2e_recents2.checks(browser, alice, bob, sys.modules[__name__])

Not covered here: the "300 seeded rows, at most ~60 li in the DOM" check. There is no endpoint to create history rows
and the module places no calls, so it is covered by the vitest `windowRange` tests instead.
"""

import re
import time

from playwright.sync_api import expect

MORE = re.compile("^More actions for ")


def _open_recents(page):
    page.get_by_role("button", name=re.compile(r"(^|\s)Recents$")).first.click()
    # The sub-tab's text is lowercase ("recents", capitalised by CSS); the tab bar's is "Recents". Exact + case match.
    page.get_by_role("button", name="recents", exact=True).click()
    page.get_by_label("Recent calls").wait_for(timeout=15000)


def checks(browser, alice, bob, h) -> None:
    check = h.check
    try:
        _open_recents(alice)
        rows = alice.get_by_label("Recent calls").get_by_role("button", name=MORE)
        expect(rows.first).to_be_visible(timeout=15000)

        def labels():
            return [rows.nth(i).get_attribute("aria-label") for i in range(rows.count())]

        # pin the first row, reload: it is still first, under "Pinned"
        label = rows.first.get_attribute("aria-label")
        rows.first.click()
        alice.get_by_role("dialog").get_by_role("button", name="Pin", exact=True).click()
        time.sleep(1)
        alice.reload()
        _open_recents(alice)
        expect(rows.first).to_be_visible(timeout=15000)
        check("pinned: header shown", alice.get_by_text("Pinned", exact=True).first.is_visible())
        check("pinned: row is still first after reload", rows.first.get_attribute("aria-label") == label)
        rows.first.click()
        alice.get_by_role("dialog").get_by_role("button", name="Unpin", exact=True).click()
        time.sleep(1)

        # tag the first row "work", filter on it: that row is shown
        label = rows.first.get_attribute("aria-label")
        rows.first.click()
        alice.get_by_role("dialog").get_by_role("button", name="Tags").click()
        ed = alice.get_by_role("dialog", name="Tags")
        ed.get_by_label("Add a tag").fill("work")
        ed.get_by_role("button", name="Save").click()
        chip = alice.get_by_role("button", name="Filter Tag work")
        expect(chip).to_be_visible(timeout=10000)
        chip.click()
        expect(chip).to_have_attribute("aria-pressed", "true")
        time.sleep(1)
        check("tag filter: the tagged row is shown", label in labels())
        chip.click()
        time.sleep(1)

        # select two rows, Delete, Undo: the same rows come back
        before = labels()
        alice.get_by_role("button", name="Select", exact=True).click()
        boxes = alice.get_by_role("checkbox")
        if boxes.count() >= 2:
            boxes.nth(0).check()
            boxes.nth(1).check()
            alice.get_by_role("toolbar").get_by_role("button", name="Delete").click()
            expect(alice.get_by_role("button", name="Undo")).to_be_visible(timeout=10000)
            check("bulk delete: rows are hidden", labels() != before)
            alice.get_by_role("button", name="Undo").click()
            time.sleep(1)
            check("bulk delete: Undo brings the same rows back", labels() == before)
        else:
            print("  note: fewer than 2 history rows, skipped the bulk-delete undo check")
        if alice.get_by_role("button", name="Cancel", exact=True).count():
            alice.get_by_role("button", name="Cancel", exact=True).click()

        # clean up the "work" tag
        for _ in range(5):
            tagged = alice.get_by_label("Recent calls").locator("li", has_text="work")
            if not tagged.count():
                break
            tagged.first.get_by_role("button", name=MORE).click()
            alice.get_by_role("dialog").get_by_role("button", name="Tags").click()
            ed = alice.get_by_role("dialog", name="Tags")
            ed.get_by_role("button", name="Remove tag work").click()
            ed.get_by_role("button", name="Save").click()
            time.sleep(1)
    except Exception as e:
        check("recents power features", False, str(e).splitlines()[0])
    alice.get_by_role("button", name="Phone", exact=True).click()
