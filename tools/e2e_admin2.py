"""M2: admin announcements, account templates and the live board. Needs alice (admin, 1001 line) and bob signed in and
idle on the dialer, and the Demo PBX with extension 1003 / demo-1003.

Integrator: call from e2e.py's main() after the other call checks:

    import e2e_admin2
    e2e_admin2.checks(browser, alice, bob, sys.modules[__name__])

 - the admin posts an announcement; bob sees the banner as text (a <b> in it is not rendered) and can dismiss it
 - the admin makes the template "Demo PBX"; carol adds an account from it with 1003 / demo-1003 and it registers
 - the admin board shows carol "On a call" during a call to 600, and nothing about numbers
 - carol hides her activity: the board stops showing on-call
"""

import time

from playwright.sync_api import expect


def _board_row(alice, h, name: str):
    _, b = h.api(alice, "GET", "/api/admin/board")
    return next((u for u in (b or {}).get("users", []) if u["username"] == name), None)


def checks(browser, alice, bob, h) -> None:
    check = h.check
    # ---- announcement -----------------------------------------------------------------------------------------
    try:
        st, _ = h.api(alice, "POST", "/api/admin/announcements", {"text": "<b>Maintenance</b> at 22:00", "level": "info"})
        check("admin2: admin posts an announcement", st == 201, f"status={st}")
        bob.reload()
        banner = bob.get_by_role("status").filter(has_text="at 22:00")
        expect(banner.first).to_be_visible(timeout=15000)
        check("admin2: bob sees the banner as plain text", "<b>" in banner.first.inner_text() and banner.first.locator("b").count() == 0)
        banner.first.get_by_role("button", name="Dismiss announcement").click()
        bob.reload()
        time.sleep(1)
        check("admin2: a dismissed banner stays dismissed", bob.get_by_text("at 22:00").count() == 0)
        _, rows = h.api(alice, "GET", "/api/admin/announcements")
        for a in rows or []:
            h.api(alice, "DELETE", f"/api/admin/announcements/{a['id']}")
    except Exception as e:  # noqa: BLE001
        check("admin2: announcement banner", False, str(e).splitlines()[0] if str(e) else type(e).__name__)

    # ---- template + board ---------------------------------------------------------------------------------------
    carol = None
    carol_pid = None
    try:
        h.api(alice, "POST", "/api/users", {"username": "carol", "password": "carol-temp-1", "role": "user", "must_change_password": False})
        st, tpl = h.api(alice, "POST", "/api/admin/templates", {"name": "Demo PBX", "server_host": "pbx", "transport": "udp"})
        check("admin2: admin creates the template Demo PBX", st in (201, 409), f"status={st}")
        _, tpls = h.api(alice, "GET", "/api/admin/templates")
        tid = next(t["id"] for t in tpls if t["name"] == "Demo PBX")
        bad, _ = h.api(alice, "POST", "/api/admin/templates", {"name": "Bad", "server_host": "127.0.0.1"})
        check("admin2: a loopback server is refused (400)", bad == 400, f"status={bad}")
        carol = h.new_page(browser)
        h.login(carol, "carol", "carol-temp-1")
        st, p = h.api(carol, "POST", f"/api/profiles/from-template/{tid}", {"label": "Demo", "username": "1003", "password": "demo-1003"})
        carol_pid = (p or {}).get("id")
        check("admin2: carol adds an account from the template", st == 201, f"status={st}")
        carol.reload()
        check("admin2: the template account registers", h.wait_ready(carol, 40))
        carol.get_by_label("Number").fill("600")
        carol.get_by_role("button", name="Call", exact=True).click()
        expect(carol.get_by_role("button", name="Hang up")).to_be_visible(timeout=15000)
        ok = False
        for _ in range(20):
            row = _board_row(alice, h, "carol")
            if row and row["on_call"]:
                ok = True
                break
            time.sleep(1)
        check("admin2: the board shows carol on a call", ok)
        raw = str(_board_row(alice, h, "carol"))
        check("admin2: the board has no number", "600" not in raw and "1003" not in raw, raw)
        h.api(carol, "PUT", "/api/me/privacy", {"hide_activity": True})
        row = _board_row(alice, h, "carol")
        check("admin2: hiding activity hides on-call", row is not None and row["on_call"] is None, str(row))
        h.api(carol, "PUT", "/api/me/privacy", {"hide_activity": False})
        carol.get_by_role("button", name="Hang up").click()
        st, _ = h.api(alice, "GET", f"/api/admin/users/{row['id']}/history-meta")
        check("admin2: history metadata is 404 without opt-in", st == 404, f"status={st}")
    except Exception as e:  # noqa: BLE001
        check("admin2: template and board", False, str(e).splitlines()[0] if str(e) else type(e).__name__)
    finally:
        try:
            _, tpls = h.api(alice, "GET", "/api/admin/templates")
            for t in tpls or []:
                h.api(alice, "DELETE", f"/api/admin/templates/{t['id']}")
        except Exception:  # noqa: BLE001
            pass
        if carol is not None:
            if carol_pid:
                h.api(carol, "DELETE", f"/api/profiles/{carol_pid}")  # no extra 1003 registration for later modules
            carol.close()
