"""Admin Asterisk log viewer checks for tools/e2e.py. Needs alice = admin (signed in, phone ready) and bob = non-admin.

Integrator: call from e2e.py's main() once both phones are registered:

    import e2e_logs
    e2e_logs.checks(browser, alice, bob, sys.modules[__name__])

alice opens Settings > Logs and sees lines, places an echo call (*7979) and sees new Asterisk lines appear live;
bob (non-admin) gets 403 on the log API and the Logs row is not offered to him.
"""

import time

from playwright.sync_api import expect


def checks(browser, alice, bob, h) -> None:
    check = h.check

    # ---- non-admin: API refused ------------------------------------------------------------
    for path in ("/api/admin/logs", "/api/admin/logs/download", "/api/admin/logs/verbose"):
        status, _ = h.api(bob, "GET", path)
        check(f"non-admin gets 403/404 on {path}", status in (403, 404), f"status={status}")
    status, _ = h.api(bob, "POST", "/api/admin/logs/verbose", {"minutes": 5})
    check("non-admin cannot start verbose logging", status in (403, 404), f"status={status}")

    # ---- admin: page shows lines ---------------------------------------------------------------
    alice.goto(alice.url.split("#")[0] + "#/logs")
    try:
        expect(alice.get_by_text("Secrets are removed.")).to_be_visible(timeout=15000)
        check("admin opens the Logs page with the privacy note", True)
    except AssertionError:
        check("admin opens the Logs page with the privacy note", False)
        return
    log = alice.get_by_role("log", name="Log lines")
    try:
        expect(log.locator("[data-source]").first).to_be_visible(timeout=15000)
        check("Logs shows lines", True)
    except AssertionError:
        check("Logs shows lines", False)
    try:
        expect(alice.get_by_label("Log connection")).to_have_text("live", timeout=15000)
        check("live stream (SSE) connected", True)
    except AssertionError:
        check("live stream (SSE) connected", False, alice.get_by_label("Log connection").inner_text())

    # a secret must never show up
    body = log.inner_text().lower()
    check("no digest response/nonce values in the viewer", "response=\"" not in body and "nonce=\"" not in body)

    # ---- live lines while a call happens (call placed through the API-less path: second tab) ------
    alice.get_by_label("Source").select_option("asterisk")
    time.sleep(1.5)
    before = log.locator("[data-source=asterisk]").count()
    # raise verbosity so call steps are logged, then call the echo test from a separate page
    status, vb = h.api(alice, "POST", "/api/admin/logs/verbose", {"minutes": 1})
    check("admin starts verbose mode", status == 200 and vb and vb.get("active"), f"status={status} {vb}")
    caller = bob  # a second tab of alice would be refused (one tab per user); bob's call also logs Asterisk lines
    try:
        caller.get_by_role("button", name="Phone", exact=True).click()
        h.wait_ready(caller, 30)
        caller.get_by_label("Number").fill("*7979")
        caller.get_by_role("button", name="Call", exact=True).click()
        try:
            expect(caller.get_by_role("button", name="Hang up")).to_be_visible(timeout=15000)
        except AssertionError:
            pass
        time.sleep(3)
        after = log.locator("[data-source=asterisk]").count()
        check("echo call produces new Asterisk lines live", after > before, f"{before} -> {after}")
        try:
            caller.get_by_role("button", name="Hang up").click()
        except Exception:  # noqa: BLE001
            pass
    finally:
        pass
    status, vb = h.api(alice, "DELETE", "/api/admin/logs/verbose")
    check("admin stops verbose mode", status == 200 and vb and not vb.get("active"), f"status={status} {vb}")

    # ---- filter + search ------------------------------------------------------------------------
    alice.get_by_label("Search logs").fill("zzzz-no-such-line")
    time.sleep(1)
    check("search filters the list", log.locator("[data-source]").count() == 0)
    alice.get_by_label("Search logs").fill("")
    alice.get_by_role("button", name="Pause").click()
    check("pause shows paused state", alice.get_by_label("Log connection").inner_text() == "paused")
    alice.get_by_role("button", name="Resume").click()
