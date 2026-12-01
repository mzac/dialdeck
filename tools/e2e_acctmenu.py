"""Desktop account menu (>= md) and the Account page's 2FA / Devices links (batch L1). Needs alice signed in on a page
with the header.

Integrator: call from e2e.py's main() once alice is registered (it does not sign anyone out):

    import e2e_acctmenu
    e2e_acctmenu.checks(browser, alice, bob, sys.modules[__name__])

Covers: the header avatar button opens role="menu" with Your account / Settings / Sign out; Esc closes it and focus
returns to the button; "Your account" opens the Account page; its "Two-factor sign-in and password" link opens Settings at the
two-factor section.
"""

from playwright.sync_api import expect


def checks(browser, alice, bob, h) -> None:
    try:
        alice.set_viewport_size({"width": 1100, "height": 800})
        _menu(alice, h)
    except Exception as e:  # noqa: BLE001 (playwright timeouts, assertion errors)
        h.check("account menu", False, str(e).splitlines()[0] if str(e) else type(e).__name__)
    finally:
        alice.set_viewport_size({"width": 390, "height": 844})
        try:  # leave alice where the other modules expect her: on the Phone tab
            alice.get_by_role("button", name="Phone", exact=True).click()
        except Exception:  # noqa: BLE001
            pass


def _menu(alice, h) -> None:
    check = h.check
    btn = alice.locator("button[aria-haspopup='menu']").first
    btn.click()
    menu = alice.get_by_role("menu")
    expect(menu).to_be_visible(timeout=5000)
    names = [m.inner_text().strip() for m in menu.get_by_role("menuitem").all()]
    check("account menu lists Your account, Settings, Sign out", names == ["Your account", "Settings", "Sign out"], str(names))
    alice.keyboard.press("Escape")
    expect(menu).to_have_count(0, timeout=5000)
    check("Esc closes the account menu and focus returns to the button", btn.evaluate("e => e === document.activeElement"))
    btn.click()
    menu.get_by_role("menuitem", name="Your account").click()
    expect(alice.get_by_role("heading", name="Your account")).to_be_visible(timeout=10000)
    alice.get_by_role("button", name="Two-factor sign-in and password").click()
    focused = True
    try:
        expect(alice.locator("#settings-twofa")).to_be_focused(timeout=5000)
    except Exception:  # noqa: BLE001 (Playwright TimeoutError is not an AssertionError)
        focused = False
    check("Account > 2FA link opens Settings at the two-factor section", focused)
