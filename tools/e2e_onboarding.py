"""Demo mode, contextual help and shortcuts (batch N3). Needs alice = admin (signed in).

Integrator: call from e2e.py's main() after the other checks (it only creates and removes its own user "dana"):

    import e2e_onboarding
    e2e_onboarding.checks(browser, alice, sys.modules[__name__])

Covers: a fresh user with no account taps "Try demo" and the call screen shows "Demo caller" within 8 s (nothing is
dialled for real); answering gives a timer; "Exit demo" removes the banner and leaves no row in Recents; "?" opens
"Keyboard shortcuts"; a HelpTip on the account form opens and closes.
"""

import re

from playwright.sync_api import expect


def checks(browser, alice, h) -> None:
    """Each part is wrapped, so one timeout fails its own check and the run goes on."""
    dana = None
    try:
        st, _ = h.api(alice, "POST", "/api/users", {"username": "dana", "password": "dana-temp-1", "role": "user", "must_change_password": False})
        dana = h.new_page(browser, mobile=False)  # desktop viewport: the keyboard shortcut needs a keyboard
        h.login(dana, "dana", "dana-temp-1")
        expect(dana.get_by_role("button", name="Settings", exact=True)).to_be_visible(timeout=15000)
        h.check("onboarding: fresh user created", st in (200, 201, 409), f"status={st}")
    except Exception as e:  # noqa: BLE001
        h.check("onboarding: fresh user created", False, str(e).splitlines()[0] if str(e) else type(e).__name__)
        return
    for name, part in (("demo call", _demo), ("shortcuts", _shortcuts), ("help tip", _helptip)):
        try:
            part(dana, h)
        except Exception as e:  # noqa: BLE001 (playwright timeouts, assertion errors)
            h.check(f"onboarding: {name}", False, str(e).splitlines()[0] if str(e) else type(e).__name__)
    try:
        dana.context.close()
        _, users = h.api(alice, "GET", "/api/users")
        for u in users or []:
            if u.get("username") == "dana":
                h.api(alice, "DELETE", f"/api/users/{u['id']}")
    except Exception:  # noqa: BLE001 (cleanup is best effort)
        pass


def _demo(page, h) -> None:
    check = h.check
    page.get_by_role("button", name="Accounts", exact=True).click()
    page.get_by_role("button", name="Try demo").click()
    expect(page.get_by_text("Demo mode", exact=True)).to_be_visible(timeout=5000)
    check("onboarding: demo banner shows", True)
    # the scripted incoming call arrives after 5 s
    expect(page.get_by_text("Demo caller").first).to_be_visible(timeout=8000)
    check("onboarding: Demo caller rings within 8 s", True)
    page.get_by_role("button", name="Answer").first.click()
    expect(page.get_by_text(re.compile(r"^0:0[1-9]$")).first).to_be_visible(timeout=6000)
    check("onboarding: demo call is answered and the timer runs", True)
    page.get_by_role("button", name="Hang up").first.click()
    page.get_by_role("button", name="Exit demo").click()
    expect(page.get_by_text("Demo mode", exact=True)).to_have_count(0, timeout=5000)
    page.get_by_role("button", name="Recents", exact=True).click()
    expect(page.get_by_text("Demo caller")).to_have_count(0)
    check("onboarding: Exit demo leaves no recents row", True)


def _shortcuts(page, h) -> None:
    page.get_by_role("button", name="Phone", exact=True).click()
    page.locator("body").click(position={"x": 5, "y": 300})
    page.keyboard.press("?")
    expect(page.get_by_role("dialog", name="Keyboard shortcuts")).to_be_visible(timeout=5000)
    h.check("onboarding: ? opens Keyboard shortcuts", True)
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog", name="Keyboard shortcuts")).to_have_count(0)


def _helptip(page, h) -> None:
    page.get_by_role("button", name="Accounts", exact=True).click()
    page.get_by_role("button", name="Add", exact=True).click()
    page.get_by_role("button", name="Advanced").click()
    page.get_by_role("button", name="Help: Transport").click()
    expect(page.get_by_role("note").filter(has_text="UDP")).to_be_visible(timeout=5000)
    page.keyboard.press("Escape")
    expect(page.get_by_role("note").filter(has_text="UDP")).to_have_count(0)
    h.check("onboarding: HelpTip opens and closes", True)
