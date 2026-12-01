"""Shared lines (batch P2). Needs alice (1001, admin, with a line) and bob (1002) signed in and idle on the dialer.

Integrator: call from e2e.py's main() after the other call checks:

    import e2e_shares
    e2e_shares.checks(browser, alice, bob, sys.modules[__name__])

The admin (alice) shares her own line with carol. Bob calls 1001: both alice's and carol's phones ring, carol answers and
alice's ringing stops. Then the admin unshares: carol's copy of the line disappears and the line's registrations from
her device drop. Carol is created here if e2e_calls has not already (she may already have a line of her own: only the
"Shared with you" entry is looked at).
"""

import time

from playwright.sync_api import expect


def _line_id(alice, h):
    _, rows = h.api(alice, "GET", "/api/profiles")
    mine = [r for r in rows or [] if not r.get("shared")]
    return mine[0]["id"] if mine else None


def _browsers(alice, h, pid) -> int:
    _, st = h.api(alice, "GET", "/api/status")
    return next((p["browsers"] for p in (st or {}).get("profiles", []) if p["id"] == pid), -1)


def _shared_entries(page):
    page.get_by_role("button", name="Accounts", exact=True).click()
    time.sleep(1)
    return page.get_by_text("Shared with you", exact=True)


def checks(browser, alice, bob, h) -> None:
    check = h.check
    carol = None
    pid = uid = None
    try:
        st, _ = h.api(alice, "POST", "/api/users", {"username": "carol", "password": "carol-temp-1", "role": "user", "must_change_password": False})
        _, users = h.api(alice, "GET", "/api/users")
        uid = next(u["id"] for u in users if u["username"] == "carol")
        pid = _line_id(alice, h)
        carol = h.new_page(browser)
        h.login(carol, "carol", "carol-temp-1")
        expect(carol.get_by_role("button", name="Settings", exact=True)).to_be_visible(timeout=15000)
        check("shares: carol and alice's line found", st in (200, 201, 409) and pid is not None, f"user={st} line={pid}")
    except Exception as e:  # noqa: BLE001
        check("shares: carol and alice's line found", False, str(e).splitlines()[0] if str(e) else type(e).__name__)
        return
    try:
        # sharing needs the admin's own password
        st_bare, _ = h.api(alice, "POST", "/api/shares", {"profile_id": pid, "user_id": uid})
        check("shares: sharing without re-authentication is refused", st_bare == 401, f"status={st_bare}")
        st_ok, _ = h.api(alice, "POST", "/api/shares", {"profile_id": pid, "user_id": uid, "admin_password": h.ADMIN_PW})
        check("shares: admin shares alice's line with carol", st_ok in (201, 409), f"status={st_ok}")
        carol.reload()
        expect(_shared_entries(carol).first).to_be_visible(timeout=15000)
        carol.get_by_role("button", name="Phone", exact=True).click()
        h.wait_ready(carol, 30)
    except Exception as e:  # noqa: BLE001
        check("shares: admin shares alice's line with carol", False, str(e).splitlines()[0] if str(e) else type(e).__name__)
        return
    try:
        # bob calls alice's number: both phones ring
        bob.get_by_role("button", name="Phone", exact=True).click()
        number = bob.get_by_label("Number", exact=True)  # exact: a Settings switch also has "Number" in its label
        expect(number).to_be_visible(timeout=15000)
        number.fill("1001")
        bob.get_by_role("button", name="Call", exact=True).click()
        expect(alice.get_by_role("dialog", name="Incoming call")).to_be_visible(timeout=15000)
        expect(carol.get_by_role("dialog", name="Incoming call")).to_be_visible(timeout=15000)
        check("shares: bob calls 1001, alice and carol both ring", True)
        carol.get_by_role("button", name="Answer", exact=True).click()
        expect(carol.get_by_role("button", name="Hang up")).to_be_visible(timeout=15000)
        expect(alice.get_by_role("dialog", name="Incoming call")).to_have_count(0, timeout=10000)
        check("shares: carol answers and alice stops ringing", True)
    except Exception as e:  # noqa: BLE001
        check("shares: both ring, carol answers, alice stops", False, str(e).splitlines()[0] if str(e) else type(e).__name__)
    for p in (carol, bob, alice):
        try:
            if p.get_by_role("button", name="Hang up").count():
                p.get_by_role("button", name="Hang up").first.click()
                time.sleep(1)
        except Exception:  # noqa: BLE001
            pass
    try:
        before = _browsers(alice, h, pid)
        st_bare, _ = h.api(alice, "POST", f"/api/shares/{pid}/{uid}/revoke", {})
        check("shares: unsharing without re-authentication is refused", st_bare == 401, f"status={st_bare}")
        st_un, _ = h.api(alice, "POST", f"/api/shares/{pid}/{uid}/revoke", {"admin_password": h.ADMIN_PW})
        check("shares: admin unshares", st_un == 204, f"status={st_un}")
        carol.reload()
        expect(_shared_entries(carol)).to_have_count(0, timeout=15000)
        check("shares: carol's copy of the line disappears", True)
        # The password rotation drops every registration on the line; alice's own browsers (and any other device of hers
        # still open from earlier sections) register again with the new one, carol's cannot. So the count settles at
        # exactly one less than before.
        left = before
        for _ in range(40):
            left = _browsers(alice, h, pid)
            if left == before - 1:
                break
            time.sleep(1)
        check("shares: carol's registration on the line drops", left == before - 1, f"browsers {before} -> {left}")
    except Exception as e:  # noqa: BLE001
        check("shares: unshare", False, str(e).splitlines()[0] if str(e) else type(e).__name__)
    finally:
        try:
            h.api(alice, "POST", f"/api/shares/{pid}/{uid}/revoke", {"admin_password": h.ADMIN_PW})  # no-op when already gone
            if carol is not None:
                carol.context.close()
        except Exception:  # noqa: BLE001 (cleanup is best effort)
            pass
