"""Kiosk, guest and app lock (batch M3). Needs alice (1001, admin, with a line) and bob (1002) signed in and idle on the
dialer. NOT run by the author; the integrator wires it into e2e.py's main():

    import e2e_modes
    e2e_modes.checks(browser, alice, bob, sys.modules[__name__])

Part 1: the admin makes carol a kiosk. Her page shows "Kiosk home" with no tab bar, and a hand-made favorites POST
(page.request) gets 403. The admin sets her back to normal.
Part 2: bob turns the app lock on (PIN 2468), `window.appLock.lockNow()` shows the lock, a wrong PIN fails, 2468 unlocks.
While locked, alice calls bob and Answer works on the lock screen; hanging up ends it.
"""

import time

from playwright.sync_api import expect

from settings_nav import ACCOUNT, ADMIN, APPEARANCE, CALLS, CONTACTS, HELP, RINGING, open_settings  # noqa: F401


def _uid(alice, h, name: str):
    _, users = h.api(alice, "GET", "/api/users")
    return next((u["id"] for u in users or [] if u["username"] == name), None)


def _kiosk(browser, alice, h) -> None:
    check = h.check
    carol = None
    cid = None
    try:
        h.api(alice, "POST", "/api/users", {"username": "carol", "password": "carol-temp-1", "role": "user", "must_change_password": False})
        cid = _uid(alice, h, "carol")
        st, _ = h.api(alice, "PUT", f"/api/admin/users/{cid}/mode", {"mode": "kiosk"})
        check("modes: admin sets carol to kiosk", st == 200, f"status={st}")
        carol = h.new_page(browser)
        h.login(carol, "carol", "carol-temp-1")
        expect(carol.get_by_text("Kiosk home")).to_be_visible(timeout=15000)
        check("modes: kiosk home shows", True)
        tabs = carol.get_by_role("button", name="Settings", exact=True).count() + carol.get_by_role("button", name="Recents").count()
        check("modes: kiosk has no tab bar", tabs == 0, f"tab buttons={tabs}")
        # same-origin fetch from her page (so the CSRF check passes and a 403 can only come from the mode)
        st, _ = h.api(carol, "POST", "/api/favorites", {"name": "x", "number": "100"})
        check("modes: a kiosk's favorites POST is refused (403)", st == 403, f"status={st}")
        st, _ = h.api(carol, "POST", "/api/profiles", {"label": "x"})
        check("modes: a kiosk's profile POST is refused (403)", st == 403, f"status={st}")
        carol.reload()
        expect(carol.get_by_text("Kiosk home")).to_be_visible(timeout=15000)
        check("modes: kiosk survives a reload", True)
    except Exception as e:  # noqa: BLE001
        check("modes: kiosk", False, str(e).splitlines()[0] if str(e) else type(e).__name__)
    finally:
        try:
            if cid is not None:
                h.api(alice, "PUT", f"/api/admin/users/{cid}/mode", {"mode": "normal"})
            if carol:
                carol.context.close()
        except Exception:  # noqa: BLE001
            pass


def _applock(alice, bob, h) -> None:
    check = h.check
    try:
        open_settings(bob, APPEARANCE)
        pin_btn = bob.get_by_role("button", name="Set a PIN")
        pin_btn.scroll_into_view_if_needed()
        pin_btn.click()
        bob.get_by_label("New PIN").fill("2468")
        bob.get_by_label("Your account password").fill("bob-temp-1")
        bob.get_by_role("button", name="Save PIN").click()
        expect(bob.get_by_text("PIN saved.")).to_be_visible(timeout=10000)
        bob.get_by_label("Lock this device when idle").check()
        bob.get_by_role("button", name="Phone", exact=True).click()
        bob.evaluate("window.appLock.lockNow()")
        lock = bob.get_by_role("dialog", name="DialDeck is locked")
        expect(lock).to_be_visible(timeout=5000)
        check("applock: the lock screen shows", True)
        bob.get_by_label("PIN", exact=True).fill("1111")
        bob.get_by_role("button", name="Unlock").click()
        expect(bob.get_by_text("That did not match.")).to_be_visible(timeout=10000)
        check("applock: a wrong PIN fails", True)
        # an incoming call while locked can be answered from the lock screen (user decision 2026-11-28 item 5)
        alice.get_by_role("button", name="Phone", exact=True).first.click()
        alice.get_by_label("Number", exact=True).fill("1002")
        alice.get_by_role("button", name="Call", exact=True).click()
        answer = lock.get_by_role("button", name="Answer")
        expect(answer).to_be_visible(timeout=20000)
        answer.click()
        expect(lock.get_by_role("button", name="Hang up")).to_be_visible(timeout=15000)
        check("applock: Answer works while locked", True)
        lock.get_by_role("button", name="Hang up").click()
        time.sleep(1)
        bob.get_by_label("PIN", exact=True).fill("2468")
        bob.get_by_role("button", name="Unlock").click()
        expect(lock).to_have_count(0, timeout=10000)
        check("applock: the right PIN unlocks", True)
    except Exception as e:  # noqa: BLE001
        check("applock", False, str(e).splitlines()[0] if str(e) else type(e).__name__)
    finally:
        try:  # leave bob as found: lock off, PIN removed
            h.api(bob, "POST", "/api/me/applock/remove", {"admin_password": "bob-temp-1"})
            bob.evaluate("Object.keys(localStorage).filter(k => k.startsWith('dialdeck.applock.')).forEach(k => localStorage.removeItem(k))")
            bob.reload()
        except Exception:  # noqa: BLE001
            pass


def checks(browser, alice, bob, h) -> None:
    _kiosk(browser, alice, h)
    _applock(alice, bob, h)
