"""Credential rotation on a second device (final pre-release review, blocker 1).

Saving a line on one device rotates its browser-leg (pN-web) password on the server. Every OTHER open device must keep
working without a reload: its REGISTER refresh, its next call out (INVITE retried after a refresh) and calls in.

alice = the demo admin (1001), already signed in and idle. bob (1002) answers/places the calls on the other side.
"""

import time

from playwright.sync_api import expect

LEG = "window.dialdeck.legs.get(%d)"


def checks(browser, alice, bob, h) -> None:
    check = h.check
    _, profs = h.api(alice, "GET", "/api/profiles")
    pid = (profs or [{}])[0].get("id")
    if not pid:
        check("rotation: alice has a line", False, str(profs))
        return
    dev2 = h.new_page(browser)
    try:
        h.login(dev2, "admin", "admin-pass-1")
        check("rotation: second device is ready", h.wait_ready(dev2))

        def password(page) -> str:
            return page.evaluate(f"(({LEG % pid})?.creds?.password) || ''")

        def server_password(page) -> str:
            _, j = h.api(page, "GET", f"/api/profiles/{pid}/webrtc")
            return (j or {}).get("password", "")

        def save_on_alice() -> None:
            """The user saves the line on device 1 (UI): the server rotates the web credential."""
            alice.get_by_role("button", name="Accounts", exact=True).click()
            alice.get_by_role("button", name="Edit").click()
            alice.locator("form").get_by_role("button", name="Save").click()  # the dial-rules editor has its own Save
            time.sleep(2)
            alice.get_by_role("button", name="Phone", exact=True).click()

        # ---- 1. REGISTER refresh after a rotation: the device recovers by itself --------------------------------
        before = password(dev2)
        save_on_alice()
        fresh = server_password(alice)
        check("rotation: a save changed the server-side password", bool(fresh) and fresh != before)
        check("rotation: alice's own device already holds the new password", h.wait_until(lambda: password(alice) == fresh, 20) is True)
        check("rotation: the second device still holds the old password (precondition)", password(dev2) == before)
        # what SIP.js does by itself when its registration is due: send a REGISTER with the old credentials
        dev2.evaluate(f"window.dialdeck.register({LEG % pid})")
        ok = h.wait_until(lambda: password(dev2) == fresh, 25) is True
        check("rotation: REGISTER refused -> new password fetched and swapped in without a reload", ok, f"{before[:6]}.. -> {password(dev2)[:6]}..")
        reg_ok = h.wait_until(lambda: "p1-web" in h.ast("pjsip show contacts") and "Avail" in h.ast("pjsip show contacts"), 20)
        check("rotation: the second device is registered again", bool(reg_ok))
        # the unregister-listener path: a lost registration is retried by itself (no visibility change, no reload)
        dev2.evaluate(f"({LEG % pid}).registerer.unregister()")
        back = h.wait_until(
            lambda: dev2.evaluate("(window.dialdeck && document.body.innerText.includes('Ready'))") and "p1-web" in h.ast("pjsip show contacts"),
            25,
        )
        check("rotation: a lost registration is re-established on its own", bool(back))

        # ---- 2. a call placed from the stale device (INVITE challenged, credential refreshed, dialled again) -------
        save_on_alice()
        fresh2 = server_password(alice)
        stale = password(dev2)
        check("rotation: second save rotated again; device 2 is stale", fresh2 not in ("", stale))
        dev2.get_by_label("Number").fill("1002")
        dev2.get_by_role("button", name="Call", exact=True).click()
        try:
            expect(bob.get_by_role("dialog", name="Incoming call")).to_be_visible(timeout=45000)
            check("rotation: call from the stale device reaches bob (INVITE retried with the new password)", True)
            bob.get_by_role("button", name="Answer").click()
            expect(dev2.get_by_role("button", name="Hang up")).to_be_visible(timeout=15000)
            s = h.wait_media(dev2, 3)
            check("rotation: that call has audio", s.get("bytesReceived", 0) > 5000, f"recv={s.get('bytesReceived')}B")
            dev2.get_by_role("button", name="Hang up").click()
            expect(dev2.get_by_label("Number")).to_be_visible(timeout=15000)
        except AssertionError as e:
            check("rotation: call from the stale device", False, str(e).splitlines()[0])
            h.shot(dev2, "rotation-dev2")
            try:
                bob.get_by_role("button", name="Decline").click(timeout=2000)
            except Exception:  # noqa: BLE001
                pass
        check("rotation: the stale device now holds the current password", h.wait_until(lambda: password(dev2) == fresh2, 10) is True)

        # ---- 3. a call to the account rings the (formerly stale) second device ------------------------------------
        save_on_alice()
        expect(bob.get_by_label("Number")).to_be_visible(timeout=15000)
        bob.get_by_label("Number").fill("1001")
        bob.get_by_role("button", name="Call", exact=True).click()
        try:
            expect(dev2.get_by_role("dialog", name="Incoming call")).to_be_visible(timeout=30000)
            check("rotation: incoming call rings the second device after another rotation (no reload)", True)
            dev2.get_by_role("button", name="Answer").click()
            s = h.wait_media(dev2, 3)
            check("rotation: and it has audio", s.get("bytesReceived", 0) > 5000, f"recv={s.get('bytesReceived')}B")
            dev2.get_by_role("button", name="Hang up").click()
        except AssertionError as e:
            check("rotation: incoming call on the second device", False, str(e).splitlines()[0])
        try:
            expect(bob.get_by_label("Number")).to_be_visible(timeout=20000)
        except AssertionError:
            pass
    finally:
        dev2.context.close()
        alice.get_by_role("button", name="Phone", exact=True).click()
