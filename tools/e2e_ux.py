"""UX-kit checks for tools/e2e.py (batch B3). Needs alice signed in with at least one call in her history,
and <Toaster/> mounted in App (integrator hook).

    import e2e_ux
    e2e_ux.checks(browser, alice, bob, sys.modules[__name__])

`mod` is the e2e module (check, shot). Place it after alice has made/received calls.
"""

import re
import time

from playwright.sync_api import expect


def checks(browser, alice, bob, mod):
    check = mod.check
    alice.get_by_role("button", name=re.compile(r"(^|\s)Recents$")).click()
    time.sleep(1)
    # the list is windowed: rows are found by their "More actions for ..." button, never by counting li
    more = re.compile("^More actions for ")
    rows = alice.get_by_label("Recent calls").get_by_role("button", name=more)

    def labels():
        return [rows.nth(i).get_attribute("aria-label") for i in range(rows.count())]

    def api_count():
        return alice.evaluate("fetch('/api/history?limit=1000').then(r => r.json()).then(d => d.length)")

    try:
        expect(rows.first).to_be_visible(timeout=15000)
        before = labels()
        total = api_count()
        check("recents: date section header", alice.get_by_text(re.compile(r"^(Today|Yesterday)$")).first.is_visible())

        # filter chips
        alice.get_by_label("Filter Missed").click()
        pressed = alice.get_by_label("Filter Missed").get_attribute("aria-pressed") == "true"
        missed_rows = alice.get_by_label("Recent calls").locator("li", has=alice.get_by_role("button", name=more))
        only_missed = all("Missed" in missed_rows.nth(i).inner_text() for i in range(missed_rows.count()))
        check("recents: Filter Missed shows only missed rows", pressed and only_missed, f"{missed_rows.count()} rows")
        alice.get_by_label("Filter All").click()
        time.sleep(0.5)
        check("recents: Filter All restores rows", labels() == before)

        # delete via kebab -> Undo restores
        rows.first.click()
        alice.get_by_role("button", name=re.compile("^Delete")).first.click()
        undo = alice.get_by_role("button", name="Undo")
        expect(undo).to_be_visible(timeout=15000)
        check("recents: delete hides the row", labels() != before or len(before) == 1)
        undo.click()
        time.sleep(0.5)
        check("recents: Undo restores the row", labels() == before)

        # delete without undo really deletes after ~5 s
        rows.first.click()
        alice.get_by_role("button", name=re.compile("^Delete")).first.click()
        time.sleep(6.5)
        alice.reload()
        alice.get_by_role("button", name=re.compile(r"(^|\s)Recents$")).click()
        time.sleep(1)
        check("recents: delete is committed after the Undo window", api_count() < total)

        # no horizontal overflow at 390px
        w = alice.evaluate("[document.documentElement.scrollWidth, window.innerWidth]")
        check("recents: no horizontal overflow", w[0] <= w[1], str(w))
    except AssertionError as e:
        check("recents UX", False, str(e).splitlines()[0])
    alice.get_by_role("button", name="Phone", exact=True).click()
