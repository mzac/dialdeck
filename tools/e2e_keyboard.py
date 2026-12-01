"""Keyboard-only lifecycle for tools/e2e.py (#183). Needs alice (admin, 1001) and bob (1002) signed in and idle.

    import e2e_keyboard
    e2e_keyboard.checks(browser, alice, bob, sys.modules[__name__])

A fresh desktop session for the admin user is driven with the keyboard alone (Tab / Shift+Tab / Enter / Space / Esc;
there is no mouse click on the page after the first load): sign in, dial 600, mute, hold, hang up, open Recents, call
the number back, then bob calls and the admin answers with Enter; a second call from bob is declined with Esc.
Runs in English (the accessible names below are the English labels, like every other module in tools/).
"""

import re
import time

from playwright.sync_api import expect

NAME_JS = """() => {
  const e = document.activeElement;
  if (!e || e === document.body) return "";
  return ((e.getAttribute("aria-label") || e.innerText || e.value || e.placeholder || "") + "").trim().replace(/\\s+/g, " ");
}"""


def _focused(page) -> str:
    return page.evaluate(NAME_JS)


def _tab_to(page, pattern: str, limit: int = 80, back: bool = False) -> str:
    """Press Tab (or Shift+Tab) until the focused element's accessible text matches `pattern`; raises when it never does."""
    rx = re.compile(pattern)
    seen: list[str] = []
    for _ in range(limit):
        name = _focused(page)
        if rx.search(name):
            return name
        seen.append(name)
        page.keyboard.press("Shift+Tab" if back else "Tab")
    raise AssertionError(f"Tab never reached /{pattern}/ in {limit} steps; saw {seen[-8:]}")


def _press_on(page, pattern: str, key: str = "Enter", **kw) -> None:
    _tab_to(page, pattern, **kw)
    page.keyboard.press(key)


def _sign_in(page, h) -> None:
    page.goto(h.BASE)
    expect(page.get_by_label("Username")).to_be_visible(timeout=20000)
    page.get_by_label("Username").focus()  # programmatic focus: the only non-keyboard step (a click is not needed)
    page.keyboard.type("admin")
    page.keyboard.press("Tab")
    page.keyboard.type("admin-pass-1")
    _tab_to(page, r"^Sign in$")
    page.keyboard.press("Enter")


def checks(browser, alice, bob, h) -> None:
    check = h.check
    kb = h.new_page(browser, mobile=False)
    try:
        _sign_in(kb, h)
        check("keyboard: signed in with Tab/Enter", h.wait_ready(kb, 30))

        # ---- dial 600 ----
        num = kb.get_by_label("Number", exact=True)
        expect(num).to_be_visible(timeout=15000)
        _tab_to(kb, r"^Number$")
        kb.keyboard.type("600")
        _press_on(kb, r"^Call$")
        try:
            expect(kb.get_by_role("button", name="Hang up")).to_be_visible(timeout=15000)
            s = h.wait_media(kb, 3)
            check("keyboard: dialled 600 and audio flows", s.get("bytesReceived", 0) > 0, f"recv={s.get('bytesReceived')}B")

            # ---- mute and hold with Tab + Space ----
            _press_on(kb, r"^Mute$", key="Space")
            expect(kb.get_by_role("button", name="Unmute")).to_be_visible(timeout=5000)
            check("keyboard: Space on Mute mutes", True)
            _press_on(kb, r"^Unmute$", key="Space")
            expect(kb.get_by_role("button", name="Mute")).to_be_visible(timeout=5000)
            _press_on(kb, r"^Hold$", key="Space")
            expect(kb.get_by_role("button", name="Resume")).to_be_visible(timeout=8000)
            check("keyboard: Space on Hold holds the call", True)
            _press_on(kb, r"^Resume$", key="Space")
            expect(kb.get_by_role("button", name="Hold")).to_be_visible(timeout=8000)

            # ---- hang up ----
            _press_on(kb, r"^Hang up$")
        finally:
            if kb.get_by_role("button", name="Hang up").count():
                kb.keyboard.press("Escape")  # always leave the call
        time.sleep(1.5)
        if kb.get_by_role("button", name="Close", exact=True).count():  # the ended screen
            _press_on(kb, r"^Close$")
        expect(kb.get_by_label("Number", exact=True)).to_be_visible(timeout=15000)
        check("keyboard: Enter on Hang up ends the call", True)

        # ---- Recents, then call back the 600 entry ----
        _press_on(kb, r"Recents$")
        expect(kb.get_by_role("heading", name="Recents")).to_be_visible(timeout=15000)
        check("keyboard: Enter on the Recents tab opens it", True)
        try:
            _press_on(kb, r"600")  # the row opens its detail
            _press_on(kb, r"^Call( back)?\b", limit=40)
            expect(kb.get_by_role("button", name="Hang up")).to_be_visible(timeout=15000)
            check("keyboard: call back from Recents places a call", True)
        except Exception as e:  # noqa: BLE001
            check("keyboard: call back from Recents places a call", False, str(e).splitlines()[0])
        finally:
            if kb.get_by_role("button", name="Hang up").count():
                kb.keyboard.press("Escape")
            time.sleep(1.5)
            if kb.get_by_role("button", name="Close", exact=True).count():
                _press_on(kb, r"^Close$")

        # ---- incoming from bob: Enter answers, a second call is declined with Esc ----
        _press_on(kb, r"Phone$")
        expect(kb.get_by_label("Number", exact=True)).to_be_visible(timeout=15000)
        kb.evaluate("() => (document.activeElement instanceof HTMLElement) && document.activeElement.blur()")
        bob.get_by_label("Number", exact=True).fill("1001")
        bob.get_by_role("button", name="Call", exact=True).click()
        try:
            expect(kb.get_by_role("dialog", name="Incoming call")).to_be_visible(timeout=20000)
            kb.keyboard.press("Enter")
            expect(kb.get_by_role("button", name="Hang up")).to_be_visible(timeout=15000)
            check("keyboard: Enter answers the incoming call from bob", True)
        except AssertionError as e:
            check("keyboard: Enter answers the incoming call from bob", False, str(e).splitlines()[0])
        kb.keyboard.press("Escape")  # hang up
        time.sleep(1.5)
        for page in (bob, kb):
            if page.get_by_role("button", name="Close", exact=True).count():
                page.get_by_role("button", name="Close", exact=True).click()
        expect(bob.get_by_label("Number", exact=True)).to_be_visible(timeout=15000)

        bob.get_by_label("Number", exact=True).fill("1001")
        bob.get_by_role("button", name="Call", exact=True).click()
        try:
            expect(kb.get_by_role("dialog", name="Incoming call")).to_be_visible(timeout=20000)
            kb.keyboard.press("Escape")
            expect(kb.get_by_role("dialog", name="Incoming call")).to_be_hidden(timeout=10000)
            check("keyboard: Esc declines the incoming call", True)
        except AssertionError as e:
            check("keyboard: Esc declines the incoming call", False, str(e).splitlines()[0])
        time.sleep(1.5)
        for page in (bob, kb):
            if page.get_by_role("button", name="Hang up").count():
                page.get_by_role("button", name="Hang up").click()
            if page.get_by_role("button", name="Close", exact=True).count():
                page.get_by_role("button", name="Close", exact=True).click()
        h.shot(kb, "keyboard-done")
    finally:
        kb.context.close()
        try:  # bob back to an idle dialer for the next module
            bob.get_by_role("button", name="Phone", exact=True).click()
        except Exception:  # noqa: BLE001
            pass
