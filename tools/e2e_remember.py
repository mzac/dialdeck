"""Login "Keep me signed in" (#91) for tools/e2e.py. Needs alice = admin (signed in) and bob's password ("bob-temp-1").

    import e2e_remember
    e2e_remember.checks(browser, alice, bob, sys.modules[__name__])

Covers: the checkbox shows "Keep me signed in for N days" and starts unticked on a desktop browser; the session cookie's
expiry reflects the choice (unticked = SESSION_HOURS, ticked = REMEMBER_ME_DAYS); the checkbox disappears when the admin
turns REMEMBER_ME_ENABLED off (and a forged `remember` is then ignored). Always puts the setting back.
"""

import time

from playwright.sync_api import expect


def _fill_login(page, h, remember: bool | None) -> None:
    page.goto(h.BASE)
    page.get_by_label("Username").fill("bob")
    page.get_by_label("Password").fill("bob-temp-1")
    if remember is not None:
        box = page.get_by_label("Keep me signed in", exact=False)
        box.set_checked(remember)


def _sign_in(page, h) -> None:
    with page.expect_response(lambda r: r.url.endswith("/api/auth/login") and r.request.method == "POST", timeout=15000):
        page.get_by_role("button", name="Sign in", exact=True).click()
    expect(page.get_by_label("Username")).to_be_hidden(timeout=15000)


def _cookie_days(page) -> float:
    for c in page.context.cookies():
        if c["name"] == "dialdeck_session":
            return (c["expires"] - time.time()) / 86400
    return -1


def checks(browser, alice, bob, h) -> None:
    check = h.check
    page = None
    try:
        h.api(alice, "PUT", "/api/admin/settings", {"values": {"REMEMBER_ME_ENABLED": True, "REMEMBER_ME_DAYS": 30}})
        page = h.new_page(browser)
        page.goto(h.BASE)
        box = page.get_by_label("Keep me signed in", exact=False)
        expect(box).to_be_visible(timeout=10000)
        check("remember: checkbox shows the admin's N days", page.get_by_text("Keep me signed in for 30 days").count() == 1)
        check("remember: unticked by default on desktop", not box.is_checked())

        _fill_login(page, h, False)
        _sign_in(page, h)
        d = _cookie_days(page)
        check("remember: unticked = standard session cookie (about 7 days)", 6 < d < 8, f"days={d:.1f}")
        page.context.clear_cookies()

        _fill_login(page, h, True)
        _sign_in(page, h)
        d = _cookie_days(page)
        check("remember: ticked = N-day session cookie (about 30 days)", 29 < d < 31, f"days={d:.1f}")
        page.context.clear_cookies()

        h.api(alice, "PUT", "/api/admin/settings", {"values": {"REMEMBER_ME_ENABLED": False}})
        page.goto(h.BASE)
        expect(page.get_by_label("Username")).to_be_visible(timeout=10000)
        check("remember: checkbox hidden when the admin turns it off", page.get_by_label("Keep me signed in", exact=False).count() == 0)
        status, _ = h.api(page, "POST", "/api/auth/login", {"username": "bob", "password": "bob-temp-1", "remember": True})
        d = _cookie_days(page)
        check("remember: a forged remember is ignored when off", status == 200 and 6 < d < 8, f"status={status} days={d:.1f}")
    except Exception as e:  # noqa: BLE001 (playwright timeouts, assertion errors)
        check("remember: checks ran", False, str(e).splitlines()[0] if str(e) else type(e).__name__)
    finally:
        h.api(alice, "PUT", "/api/admin/settings", {"values": {"REMEMBER_ME_ENABLED": None, "REMEMBER_ME_DAYS": None}})
        if page is not None:
            try:
                page.context.close()
            except Exception:  # noqa: BLE001
                pass
