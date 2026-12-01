"""Keyboard-only lifecycle for tools/e2e.py (#183). Needs alice (admin, 1001) and bob (1002) signed in and idle.

    import e2e_keyboard
    e2e_keyboard.checks(browser, alice, bob, sys.modules[__name__])

A fresh desktop session for the admin user is driven with the keyboard alone (Tab / Shift+Tab / Enter / Space / Esc;
there is no mouse click on the page): sign in, dial 600, mute, hold, hang up, open Recents, call
the number back (a Recents row fills the dialer and switches to Phone), then bob calls and the admin answers with Enter; a second call from bob is declined with Esc.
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


def _step(h, name: str, fn) -> bool:
    """Run one step; a failure is reported as a failed check and never aborts the shard."""
    try:
        fn()
        h.check(name, True)
        return True
    except Exception as e:  # noqa: BLE001  (AssertionError, Playwright timeouts, a Tab that never arrives)
        h.check(name, False, (str(e).splitlines() or [""])[0][:200])
        return False


def _visible(page, name: str, timeout: int = 15000) -> None:
    expect(page.get_by_role("button", name=name, exact=True)).to_be_visible(timeout=timeout)


def _leave_call(page) -> None:
    """Always get back to an idle dialer: Esc hangs up, Esc again dismisses the ended screen."""
    for _ in range(3):
        if page.get_by_role("button", name="Hang up", exact=True).count() or page.get_by_role("button", name="Close", exact=True).count():
            page.keyboard.press("Escape")
            time.sleep(1.2)
    if page.get_by_role("button", name="Close", exact=True).count():
        page.get_by_role("button", name="Close", exact=True).click()


def checks(browser, alice, bob, h) -> None:
    kb = h.new_page(browser, mobile=False)
    try:
        _step(h, "keyboard: sign in with Tab/Enter", lambda: (_sign_in(kb, h), expect(kb.get_by_label("Number", exact=True)).to_be_visible(timeout=30000)))
        if not h.wait_ready(kb, 30):
            h.check("keyboard: phone is ready", False)
            return

        # ---- dial 600 ----
        def dial():
            _tab_to(kb, r"^Number$")
            kb.keyboard.type("600")
            _press_on(kb, r"^Call$")
            _visible(kb, "Hang up")
            s = h.wait_media(kb, 3)
            assert s.get("bytesReceived", 0) > 0, f"recv={s.get('bytesReceived')}B"

        if _step(h, "keyboard: dial 600 (Tab, type, Enter on Call) and audio flows", dial):
            # Space on a focused Mute/Hold button must activate it (push-to-talk must not swallow it)
            _step(h, "keyboard: Space on Mute mutes", lambda: (_press_on(kb, r"^Mute$", key="Space"), _visible(kb, "Unmute", 5000)))
            _step(h, "keyboard: Space on Unmute unmutes", lambda: (_press_on(kb, r"^Unmute$", key="Space"), _visible(kb, "Mute", 5000)))
            _step(h, "keyboard: Space on Hold holds", lambda: (_press_on(kb, r"^Hold$", key="Space"), _visible(kb, "Resume", 8000)))
            _step(h, "keyboard: Space on Resume resumes", lambda: (_press_on(kb, r"^Resume$", key="Space"), _visible(kb, "Hold", 8000)))
            _step(h, "keyboard: Enter on Hang up ends the call", lambda: (_press_on(kb, r"^Hang up$"), expect(kb.get_by_role("button", name="Hang up", exact=True)).to_have_count(0, timeout=15000)))
        _leave_call(kb)

        # ---- Recents: tapping a row fills the dialer and switches to Phone; then Enter on Call calls back ----
        def recents():
            _press_on(kb, r"Recents$")
            expect(kb.get_by_role("heading", name="Recents")).to_be_visible(timeout=15000)

        if _step(h, "keyboard: Enter on the Recents tab opens it", recents):

            def call_back():
                _press_on(kb, r"Echo test|600")  # the row (setup favourites 600 as "Echo test")
                expect(kb.get_by_label("Number", exact=True)).to_be_visible(timeout=15000)
                assert "600" in re.sub(r"\D", "", kb.get_by_label("Number", exact=True).input_value())
                _press_on(kb, r"^Call$")
                _visible(kb, "Hang up")

            _step(h, "keyboard: call back from a Recents row (Enter, then Enter on Call)", call_back)
        _leave_call(kb)

        # ---- incoming from bob: Enter answers; a second call is declined with Esc ----
        def to_phone():
            _press_on(kb, r"Phone$")
            expect(kb.get_by_label("Number", exact=True)).to_be_visible(timeout=15000)
            kb.evaluate("() => (document.activeElement instanceof HTMLElement) && document.activeElement.blur()")

        def bob_calls():
            bob.get_by_label("Number", exact=True).fill("1001")
            bob.get_by_role("button", name="Call", exact=True).click()

        def answer():
            to_phone()
            bob_calls()
            expect(kb.get_by_role("dialog", name="Incoming call")).to_be_visible(timeout=20000)
            kb.keyboard.press("Enter")
            _visible(kb, "Hang up")

        _step(h, "keyboard: Enter answers the incoming call from bob", answer)
        _leave_call(kb)
        _bob_idle(bob)

        def decline():
            to_phone()
            bob_calls()
            expect(kb.get_by_role("dialog", name="Incoming call")).to_be_visible(timeout=20000)
            kb.keyboard.press("Escape")
            expect(kb.get_by_role("dialog", name="Incoming call")).to_be_hidden(timeout=10000)

        _step(h, "keyboard: Esc declines the incoming call", decline)
        _leave_call(kb)
        _bob_idle(bob)
        try:
            h.shot(kb, "keyboard-done")
        except Exception:  # noqa: BLE001
            pass
    finally:
        try:
            kb.context.close()
        except Exception:  # noqa: BLE001
            pass
        _bob_idle(bob)


def _bob_idle(bob) -> None:
    """Bob back on an idle dialer for the next module (hang up / dismiss whatever the last call left)."""
    try:
        time.sleep(1.0)
        for _ in range(2):
            if bob.get_by_role("button", name="Hang up", exact=True).count():
                bob.get_by_role("button", name="Hang up", exact=True).click()
                time.sleep(1.0)
            if bob.get_by_role("button", name="Close", exact=True).count():
                bob.get_by_role("button", name="Close", exact=True).click()
        bob.get_by_role("button", name="Phone", exact=True).click()
        expect(bob.get_by_label("Number", exact=True)).to_be_visible(timeout=15000)
    except Exception:  # noqa: BLE001
        pass
