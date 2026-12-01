"""Call-screening checks for tools/e2e.py (batch C3). Needs alice (1001) and bob (1002) signed in and idle on Phone.

    import e2e_screening
    e2e_screening.checks(browser, alice, bob, sys.modules[__name__])

Screening is enforced in bob's own pN-in dialplan context, so his browser never rings and no push is sent.
"""

import re
import time

from playwright.sync_api import expect

ALL_DAY = {"days": [0, 1, 2, 3, 4, 5, 6], "start": "00:00", "end": "23:59"}


def _alice_calls_bob(alice):
    alice.get_by_role("button", name="Phone", exact=True).click()
    alice.get_by_label("Number").fill("1002")
    alice.get_by_role("button", name="Call", exact=True).click()


def _ringing(bob, secs: float) -> bool:
    try:
        expect(bob.get_by_role("dialog", name="Incoming call")).to_be_visible(timeout=secs * 1000)
        return True
    except AssertionError:
        return False


def _ends_by_itself(alice, secs: float) -> bool:
    try:
        expect(alice.get_by_role("button", name="Hang up")).not_to_be_visible(timeout=secs * 1000)
        return True
    except AssertionError:
        return False


def _hang_up(alice):
    try:
        alice.get_by_role("button", name="Hang up").click(timeout=2000)
    except Exception:  # noqa: BLE001
        pass
    try:  # a call that failed (blocked, busy) leaves a "Call ended" screen until it is closed
        alice.get_by_role("button", name="Close", exact=True).click(timeout=1500)
    except Exception:  # noqa: BLE001
        pass
    time.sleep(1)


def _applied(h, bob, needle: str, present: bool = True, timeout: float = 20) -> None:
    """Wait until Asterisk has loaded bob's screening change (debounced re-render + reload; slower in the full run)."""
    _, profs = h.api(bob, "GET", "/api/profiles")
    pid = next((p["id"] for p in profs or [] if not p.get("shared")), None)
    deadline = time.time() + timeout
    while pid and time.time() < deadline:
        if (needle in h.ast(f"dialplan show p{pid}-in")) == present:
            return
        time.sleep(0.5)
    time.sleep(3)  # fall back to the old fixed wait


def checks(browser, alice, bob, h) -> None:
    check, api = h.check, h.api
    h.wait_ready(alice, 20)
    h.wait_ready(bob, 20)
    try:
        # ---- block list ----
        st, _ = api(bob, "POST", "/api/screening/blocked", {"number": "1001", "label": "Alice"})
        check("screening: bob blocks 1001", st == 201, str(st))
        _applied(h, bob, "scblk")
        _alice_calls_bob(alice)
        check("screening: blocked call never rings bob", not _ringing(bob, 4))
        check("screening: blocked caller's call ends within 5 s", _ends_by_itself(alice, 5))
        _hang_up(alice)
        time.sleep(1)
        bob.get_by_role("button", name=re.compile("Recents")).click()  # the nav label carries a missed-call badge
        time.sleep(1)
        check("screening: bob's Recents shows a Blocked row", bob.get_by_text("Blocked", exact=True).first.is_visible())
        st, rows = api(bob, "GET", "/api/history?limit=5")
        check("screening: blocked row is not counted as missed", st == 200 and any(r["disposition"] == "blocked" for r in rows))
        bob.get_by_role("button", name="Phone", exact=True).click()

        # ---- unblock restores ----
        st, scr = api(bob, "GET", "/api/screening")
        bid = scr["blocked"][0]["id"]
        st, _ = api(bob, "DELETE", f"/api/screening/blocked/{bid}")
        _applied(h, bob, "scblk", present=False)
        _alice_calls_bob(alice)
        check("screening: after unblock bob rings", _ringing(bob, 15))
        _hang_up(alice)
        time.sleep(1)

        # ---- quiet hours (all day, UTC) ----
        prefs = {"quiet_enabled": True, "timezone": "UTC", "quiet": [ALL_DAY], "bypass_favorites": False}
        st, _ = api(bob, "PUT", "/api/screening/prefs", prefs)
        check("screening: quiet hours saved", st == 200, str(st))
        _applied(h, bob, "scquiet")
        _alice_calls_bob(alice)
        check("screening: quiet hours: bob doesn't ring", not _ringing(bob, 4))
        check("screening: quiet hours: caller gets busy and the call ends", _ends_by_itself(alice, 5))
        _hang_up(alice)

        # ---- bypass contact rings through ----
        st, c = api(bob, "POST", "/api/contacts", {"name": "Alice Bypass", "numbers": [{"label": "work", "number": "1001"}]})
        st2, _ = api(bob, "PUT", "/api/screening/prefs", {**prefs, "bypass_contacts": [c["id"]]})
        check("screening: bypass contact saved", st == 201 and st2 == 200, f"{st} {st2}")
        _applied(h, bob, "1001")
        _alice_calls_bob(alice)
        check("screening: bypass contact rings through quiet hours", _ringing(bob, 15))
        _hang_up(alice)
        api(bob, "DELETE", f"/api/contacts/{c['id']}")
    except AssertionError as e:
        check("screening", False, str(e).splitlines()[0])
    finally:
        api(bob, "PUT", "/api/screening/prefs", {"quiet_enabled": False})
        st, scr = api(bob, "GET", "/api/screening")
        for b in (scr or {}).get("blocked", []):
            api(bob, "DELETE", f"/api/screening/blocked/{b['id']}")
        time.sleep(3)
        bob.get_by_role("button", name="Phone", exact=True).click()
