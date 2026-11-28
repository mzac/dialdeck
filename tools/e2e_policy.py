"""Outbound policy checks for tools/e2e.py (batch F2).

alice (admin) sets bob's policy to allow-list [1001]; bob calling 600 is refused with a "Not allowed" message, bob
calling 1001 (alice) rings her; the policy is reset at the end. Call from e2e.py's main() with bob idle on the dialer:

    import e2e_policy
    e2e_policy.checks(browser, alice, bob, sys.modules[__name__])
"""

import time

from playwright.sync_api import expect


def _dial(page, number: str):
    page.get_by_label("Number").fill(number)
    page.get_by_role("button", name="Call", exact=True).click()


def _hang_up(*pages):
    for p in pages:
        try:
            if p.get_by_role("button", name="Hang up").count():
                p.get_by_role("button", name="Hang up").click()
                time.sleep(1)
            elif p.get_by_role("button", name="Close", exact=True).count():  # a refused call leaves the failed-call screen
                p.get_by_role("button", name="Close", exact=True).click()
                time.sleep(0.5)
        except Exception:  # noqa: BLE001
            pass


def checks(browser, alice, bob, mod) -> None:
    check = mod.check
    st, users = mod.api(alice, "GET", "/api/users")
    bid = next((u["id"] for u in (users or []) if u["username"] == "bob"), None)
    if bid is None:
        check("policy: found bob", False, f"GET /api/users -> {st}")
        return
    path = f"/api/users/{bid}/policy"
    try:
        st, _ = mod.api(alice, "PUT", path, {"mode": "allowlist", "allow_numbers": ["1001"]})
        check("policy: admin sets bob to allow-list [1001]", st == 200, f"PUT -> {st}")
        st_bob, _ = mod.api(bob, "PUT", path, {"mode": "open"})
        check("policy: bob cannot change his own policy", st_bob == 403, f"PUT as bob -> {st_bob}")
        time.sleep(2)  # Asterisk reloads the dialplan

        _dial(bob, "600")
        refused = False
        try:
            expect(bob.get_by_text("Not allowed", exact=False).first).to_be_visible(timeout=10000)
            refused = True
        except Exception:  # noqa: BLE001
            pass
        check('policy: bob calling 600 is refused ("Not allowed")', refused and bob.get_by_role("button", name="Hang up").count() == 0)
        mod.shot(bob, "30-policy-blocked")
        _hang_up(bob)

        _dial(bob, "1001")
        rang = False
        try:
            expect(alice.get_by_role("dialog", name="Incoming call")).to_be_visible(timeout=15000)
            rang = True
        except Exception:  # noqa: BLE001
            pass
        check("policy: bob calling 1001 (allowed) rings alice", rang)
        _hang_up(bob, alice)
    except Exception as e:  # noqa: BLE001
        check("policy checks ran", False, str(e).splitlines()[0])
    finally:
        st, _ = mod.api(alice, "PUT", path, {"mode": "open"})
        check("policy: reset to open", st == 200, f"PUT -> {st}")
        _hang_up(bob, alice)
