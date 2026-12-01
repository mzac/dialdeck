"""i18n checks for tools/e2e.py (batch G2). Needs alice and bob signed in and idle on Phone, in English.

    import e2e_i18n
    e2e_i18n.checks(browser, alice, bob, sys.modules[__name__])

Bob switches to the pseudo-RTL locale (en-XA): <html dir="rtl">, mirrored tab bar, keypad still left-to-right, the
saved language survives a reload, and date/time formats change. Then he is put back on English (automatic).
Then the same structural smoke in Arabic (ar: dir=rtl, tab bar mirrored, keypad LTR with Latin digits, a call to the
echo test connects). Selectors are roles, ids, CSS classes and DOM geometry only, so the checks do not depend on translated labels.
"""

import re
import time

from playwright.sync_api import expect

TABS = r"nav.md\:hidden button"  # the mobile tab bar: Phone, Recents, Contacts, Accounts, Settings


def _html(page) -> dict:
    return page.evaluate("() => ({dir: document.documentElement.dir, lang: document.documentElement.lang})")


def _x(page, selector: str) -> float:
    box = page.locator(selector).first.bounding_box()
    return box["x"] if box else -1


def _open_settings(page) -> None:
    page.locator(TABS).nth(4).click()
    page.evaluate("location.hash = '#settings/appearance'")  # language-independent: the row names are translated
    expect(page.locator("#lang-select")).to_be_visible(timeout=15000)


def _preview(page) -> str:
    return page.get_by_test_id("lang-preview").inner_text()


def checks(browser, alice, bob, h) -> None:
    check = h.check
    h.wait_ready(bob, 20)
    bob.evaluate("sessionStorage.setItem('dialdeck.pseudo', '1')")  # the pseudo locale is hidden from the picker otherwise
    bob.reload()
    h.wait_ready(bob, 20)
    try:
        # ---- English baseline ----
        bob.locator(TABS).nth(0).click()
        check(
            "i18n: English tab label unchanged", bob.get_by_role("button", name="Phone", exact=True).first.is_visible()
        )
        base = _html(bob)
        check("i18n: English page is ltr", base["dir"] == "ltr" and base["lang"].startswith("en"), str(base))
        phone_x_ltr = _x(bob, f"{TABS}:nth-child(1)")
        _open_settings(bob)
        en_preview = _preview(bob)
        bob.locator("#hour-cycle").select_option("h12")
        time.sleep(0.5)
        check("i18n: 12-hour clock shows AM/PM", re.search(r"\b[AP]M\b", _preview(bob)) is not None, _preview(bob))
        bob.locator("#hour-cycle").select_option("h23")
        time.sleep(0.5)
        check("i18n: 24-hour clock drops AM/PM", re.search(r"\b[AP]M\b", _preview(bob)) is None, _preview(bob))
        bob.locator("#hour-cycle").select_option("")
        time.sleep(0.5)

        # ---- pseudo-RTL ----
        bob.locator("#lang-select").select_option("en-XA")
        bob.wait_for_function("() => document.documentElement.dir === 'rtl'", timeout=10000)
        info = _html(bob)
        check("i18n: en-XA sets html dir=rtl and lang", info["dir"] == "rtl" and info["lang"] == "en-XA", str(info))
        xa_preview = _preview(bob)
        check(
            "i18n: date/time format changes with the locale",
            xa_preview != en_preview,
            f"{en_preview!r} -> {xa_preview!r}",
        )
        check("i18n: UI strings are pseudo-translated", bob.locator("h1").first.inner_text() != "Settings")
        h.shot(bob, "i18n-rtl-settings")

        bob.reload()
        h.wait_ready(bob, 20)
        check("i18n: saved language survives a reload", _html(bob)["dir"] == "rtl")

        bob.locator(TABS).nth(0).click()
        time.sleep(0.5)
        phone_x_rtl = _x(bob, f"{TABS}:nth-child(1)")
        settings_x_rtl = _x(bob, f"{TABS}:nth-child(5)")
        check(
            "i18n: tab bar is mirrored in RTL",
            phone_x_rtl > settings_x_rtl and phone_x_rtl > phone_x_ltr,
            f"{phone_x_ltr} -> {phone_x_rtl}",
        )
        key1 = bob.get_by_role("button", name=re.compile(r"^1( |$)")).first.bounding_box()["x"]
        key3 = bob.get_by_role("button", name=re.compile(r"^3( |$)")).first.bounding_box()["x"]
        check("i18n: keypad stays left-to-right", 0 <= key1 < key3, f"1 at {key1}, 3 at {key3}")
        check("i18n: keypad island is dir=ltr", bob.locator('[dir="ltr"]').filter(has=bob.get_by_role("button", name=re.compile(r"^1( |$)"))).count() > 0)
        check("i18n: number field is dir=ltr", bob.locator('input[type="tel"][dir="ltr"]').count() > 0)
        h.shot(bob, "i18n-rtl-phone")

        # ---- back to English (automatic) ----
        _open_settings(bob)
        bob.locator("#lang-select").select_option("")
        bob.wait_for_function("() => document.documentElement.dir === 'ltr'", timeout=10000)
        time.sleep(0.5)
        back = _html(bob)
        check("i18n: reset restores ltr and English", back["dir"] == "ltr" and back["lang"].startswith("en"), str(back))
        bob.locator(TABS).nth(0).click()
        check("i18n: English labels are back", bob.get_by_role("button", name="Phone", exact=True).first.is_visible())
        check("i18n: tab bar mirrors back", abs(_x(bob, f"{TABS}:nth-child(1)") - phone_x_ltr) < 2)

        # ---- Arabic (a real RTL locale; the catalog may still be English while it is in beta: structure only) ----
        _open_settings(bob)
        bob.locator("#lang-select").select_option("ar")
        bob.wait_for_function("() => document.documentElement.dir === 'rtl'", timeout=15000)
        info = _html(bob)
        check("i18n: ar sets html dir=rtl and lang=ar", info["dir"] == "rtl" and info["lang"] == "ar", str(info))
        bob.locator(TABS).nth(0).click()
        expect(bob.locator(".dialpad")).to_be_visible(timeout=15000)
        time.sleep(0.5)
        check(
            "i18n: ar tab bar is mirrored",
            _x(bob, f"{TABS}:nth-child(1)") > _x(bob, f"{TABS}:nth-child(5)"),
            f"{_x(bob, f'{TABS}:nth-child(1)')} vs {_x(bob, f'{TABS}:nth-child(5)')}",
        )
        keys = bob.locator(".dialpad .dialpad-key")
        k1, k3 = keys.nth(0).bounding_box()["x"], keys.nth(2).bounding_box()["x"]
        check("i18n: ar keypad stays left-to-right", 0 <= k1 < k3, f"1 at {k1}, 3 at {k3}")
        digits = [bob.locator(".dialpad .dialpad-digit").nth(i).inner_text() for i in range(3)]
        check("i18n: ar keypad digits are Latin", digits == ["1", "2", "3"], str(digits))
        check("i18n: ar number field is dir=ltr", bob.locator('input[type="tel"][dir="ltr"]').count() > 0)
        h.shot(bob, "i18n-ar-phone")
        # a call screen still works in RTL: dial the echo test (Enter in the number field), see audio, Escape hangs up
        num = bob.locator('input[type="tel"]').first
        num.fill("600")
        num.press("Enter")
        try:
            s = h.wait_media(bob, 3)
            check("i18n: ar call connects and audio flows", s.get("bytesReceived", 0) > 0, f"recv={s.get('bytesReceived')}B")
            check("i18n: ar call screen is rtl", _html(bob)["dir"] == "rtl")
            h.shot(bob, "i18n-ar-call")
        finally:
            bob.keyboard.press("Escape")
            time.sleep(1.5)
        expect(bob.locator('input[type="tel"]').first).to_be_visible(timeout=15000)
    finally:
        try:  # leave bob on automatic language / 24h-auto for later modules
            h.api(bob, "PUT", "/api/me/prefs", {"language": "", "hour_cycle": "", "week_start": -1})
            bob.reload()
            h.wait_ready(bob, 20)
        except Exception:  # noqa: BLE001
            pass
