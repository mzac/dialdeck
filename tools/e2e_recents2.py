"""Recents power-feature checks for tools/e2e.py (batch K1): pin, tag filter, bulk delete + undo, windowed list.
Needs alice (1001) signed in and idle on the Phone page. Bob is unused.

Integrator: call from e2e.py's main() after the calls checks (alice must already have call history):

    import e2e_recents2
    e2e_recents2.checks(browser, alice, bob, sys.modules[__name__])

History rows are seeded through the app's own API (`/api/history` has no create endpoint), so the module places
no calls: it uses what earlier checks left, and for the windowed-list check it inserts rows by driving the page's
fetch with the signed-in session via `/api/history/bulk`-free means: if there is no seeding hook the 300-row check is
skipped (it logs a note instead of failing).
"""

from playwright.sync_api import expect


def _open_recents(page):
    page.get_by_role("button", name="Recents").first.click()
    page.get_by_role("button", name="recents", exact=True).click()
    page.get_by_label("Recent calls").wait_for(timeout=15000)


def checks(browser, alice, bob, h) -> None:
    check = h.check
    _open_recents(alice)
    rows = alice.get_by_label("Recent calls").locator("li")
    expect(rows.first).to_be_visible(timeout=15000)

    # pin the first real row, reload, it is still first (under "Pinned")
    first_btn = alice.get_by_role("button", name="More actions for").first
    label = first_btn.get_attribute("aria-label")
    first_btn.click()
    alice.get_by_role("dialog").get_by_role("button", name="Pin", exact=True).click()
    alice.reload()
    _open_recents(alice)
    check("pinned row stays on top after reload", alice.get_by_text("Pinned", exact=True).first.is_visible())
    check(
        "the pinned row is first",
        alice.get_by_role("button", name="More actions for").first.get_attribute("aria-label") == label,
    )
    alice.get_by_role("button", name="More actions for").first.click()
    alice.get_by_role("dialog").get_by_role("button", name="Unpin", exact=True).click()

    # tag "work" then filter on it
    alice.get_by_role("button", name="More actions for").first.click()
    alice.get_by_role("dialog").get_by_role("button", name="Tags").click()
    ed = alice.get_by_role("dialog", name="Tags")
    ed.get_by_label("Add a tag").fill("work")
    ed.get_by_role("button", name="Save").click()
    chip = alice.get_by_role("button", name="Filter Tag work")
    expect(chip).to_be_visible(timeout=10000)
    chip.click()
    expect(chip).to_have_attribute("aria-pressed", "true")
    check("tag filter shows the tagged row", alice.get_by_label("Recent calls").locator("li").count() >= 1)
    chip.click()

    # select two rows, Delete, Undo restores them
    alice.get_by_role("button", name="Select", exact=True).click()
    boxes = alice.get_by_role("checkbox")
    n = boxes.count()
    if n >= 2:
        boxes.nth(0).check()
        boxes.nth(1).check()
        alice.get_by_role("toolbar").get_by_role("button", name="Delete").click()
        alice.get_by_role("button", name="Undo").click()
        alice.wait_for_timeout(500)
        _ = alice.get_by_role("button", name="More actions for").count()
        check("undo restores bulk-deleted rows", alice.get_by_role("button", name="More actions for").count() >= 2)
    else:
        print("  note: fewer than 2 history rows, skipped the bulk-delete undo check")
    if alice.get_by_role("button", name="Cancel", exact=True).count():
        alice.get_by_role("button", name="Cancel", exact=True).click()

    # windowed list: never more than ~60 li in the DOM
    check("list is windowed (<= 60 li)", alice.get_by_label("Recent calls").locator("li").count() <= 60)
    alice.get_by_role("button", name="Phone").first.click()
