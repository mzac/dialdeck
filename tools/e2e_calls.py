"""Two-call checks for tools/e2e.py (batch B1: call waiting, Hold and answer, End and answer, Swap).

Needs alice (1001, admin) and bob (1002) signed in and idle on the dialer. It creates a third user, carol (1003).
Call it from e2e.py's main(), after e2e_video.video_checks() and before the multi-device section:

    import e2e_calls
    e2e_calls.checks(browser, alice, bob, sys.modules[__name__])

`mod` is the e2e module itself (check, stats, api, new_page, login, wait_ready, shot), so results land in its list.
"""

import time

from playwright.sync_api import expect


def _carol(browser, alice, mod):
    """Create carol (extension 1003) through the admin API and return her signed-in page."""
    st, _ = mod.api(alice, "POST", "/api/users", {"username": "carol", "password": "carol-temp-1", "role": "user", "must_change_password": False})
    carol = mod.new_page(browser)
    mod.login(carol, "carol", "carol-temp-1")
    expect(carol.get_by_role("button", name="Settings", exact=True)).to_be_visible(timeout=15000)
    st2, _ = mod.api(
        carol,
        "POST",
        "/api/profiles",
        {"label": "Work", "server_host": "pbx", "username": "1003", "password": "demo-1003", "display_name": "Carol"},
    )
    carol.reload()
    ok = mod.wait_ready(carol, 30)
    mod.check("carol (1003) set up as a third phone", st in (200, 201, 409) and st2 in (200, 201) and ok, f"user={st} profile={st2} ready={ok}")
    return carol if ok else None


def _dial(page, number: str):
    page.get_by_label("Number").fill(number)
    page.get_by_role("button", name="Call", exact=True).click()


def _alice_calls_bob(alice, bob):
    _dial(alice, "1002")
    expect(bob.get_by_role("dialog", name="Incoming call")).to_be_visible(timeout=15000)
    bob.get_by_role("button", name="Answer", exact=True).click()
    expect(bob.get_by_role("button", name="Hang up")).to_be_visible(timeout=10000)


def _grows(mod, page, secs: float = 3, call_id=None) -> tuple[int, int]:
    arg = f'"{call_id}"' if call_id else ""
    a = (page.evaluate(f"window.dialdeck.stats({arg})") or {}).get("bytesReceived", 0)
    time.sleep(secs)
    b = (page.evaluate(f"window.dialdeck.stats({arg})") or {}).get("bytesReceived", 0)
    return a, b


def _cleanup(*pages):
    for p in pages:
        for _ in range(2):
            try:
                if p.get_by_role("button", name="Hang up").count():
                    p.get_by_role("button", name="Hang up").click()
                    time.sleep(1)
            except Exception:
                pass


def checks(browser, alice, bob, mod) -> None:
    check = mod.check
    try:
        carol = _carol(browser, alice, mod)
    except Exception as e:  # noqa: BLE001
        check("carol (1003) set up as a third phone", False, str(e).splitlines()[0])
        return
    if carol is None:
        return

    # ---- Hold and answer + Swap -----------------------------------------------------------------------------
    try:
        _alice_calls_bob(alice, bob)
        a, b = _grows(mod, bob, 2)
        check("call waiting: alice <-> bob call is up", b > a, f"{a}->{b}")

        _dial(carol, "1002")
        banner = bob.get_by_label("Call waiting")
        expect(banner).to_be_visible(timeout=5000)
        txt = banner.inner_text()
        check("call waiting: bob gets a banner (not a full-screen takeover)", "Carol" in txt or "1003" in txt, txt.replace("\n", " | "))
        check("call waiting: no full-screen incoming dialog", bob.get_by_role("dialog", name="Incoming call").count() == 0)
        mod.shot(bob, "20-call-waiting")

        bob.get_by_role("button", name="Hold and answer").click()
        # The demo PBX/Asterisk plays MOH instead of re-INVITEing alice with sendonly, so alice's UI cannot show "On hold"
        # (it would, via Call.remoteHeld, if the PBX signalled it). What we can check: her call stays up.
        time.sleep(1.5)
        check("Hold and answer: alice's call stays up while on hold", alice.get_by_role("button", name="Hang up").count() == 1)
        expect(bob.get_by_role("button", name="Swap calls")).to_be_enabled(timeout=8000)
        a, b = _grows(mod, bob, 3)
        check("Hold and answer: carol's call is live with growing media", b > a + 500, f"{a}->{b}")
        check("Hold and answer: the banner is gone", bob.get_by_label("Call waiting").count() == 0)
        mod.shot(bob, "21-two-calls")

        bob.get_by_role("button", name="Swap calls").click()
        time.sleep(1.5)
        focused = bob.locator('[aria-label="Calls"] li[aria-current="true"]').inner_text()
        a, b = _grows(mod, bob, 3)
        check("Swap calls: alice's call is focused with growing media", ("Alice" in focused or "1001" in focused) and b > a + 500, f"{focused!r} {a}->{b}")

        bob.get_by_role("button", name="Hang up").click()  # alice's call
        expect(bob.get_by_role("button", name="Resume")).to_be_visible(timeout=8000)
        check("ending the live call leaves the other held, with Resume", True)
        bob.get_by_role("button", name="Hang up").click()
        expect(bob.get_by_label("Number")).to_be_visible(timeout=8000)
        expect(alice.get_by_label("Number")).to_be_visible(timeout=8000)
        expect(carol.get_by_label("Number")).to_be_visible(timeout=8000)
        check("bob hangs up both calls; all three phones are idle", True)
        n = bob.evaluate("window.dialdeck.liveVideoTracks()")
        check("no live camera tracks after two calls", n == 0, f"live={n}")
    except AssertionError as e:
        check("call waiting / Hold and answer / Swap", False, " | ".join(str(e).splitlines()[:3]))
        mod.shot(bob, "20x-fail-bob")
        _cleanup(alice, bob, carol)
        time.sleep(2)

    # ---- End and answer ---------------------------------------------------------------------------------------
    try:
        _alice_calls_bob(alice, bob)
        time.sleep(1.5)
        _dial(carol, "1002")
        expect(bob.get_by_label("Call waiting")).to_be_visible(timeout=5000)
        bob.get_by_role("button", name="End and answer").click()
        expect(alice.get_by_label("Number")).to_be_visible(timeout=8000)
        check("End and answer: alice's call ended", True)
        expect(bob.get_by_role("button", name="Hang up")).to_be_visible(timeout=8000)
        a, b = _grows(mod, bob, 3)
        check("End and answer: carol's call is live with growing media", b > a + 500, f"{a}->{b}")
        bob.get_by_role("button", name="Hang up").click()
        expect(bob.get_by_label("Number")).to_be_visible(timeout=8000)
        expect(carol.get_by_label("Number")).to_be_visible(timeout=8000)
    except AssertionError as e:
        check("End and answer", False, " | ".join(str(e).splitlines()[:3]))
        mod.shot(bob, "20x-fail2-bob")
        _cleanup(alice, bob, carol)
        time.sleep(2)

    # ---- Decline + a third call, Add call ---------------------------------------------------------------------
    try:
        _alice_calls_bob(alice, bob)
        _dial(carol, "1002")
        expect(bob.get_by_label("Call waiting")).to_be_visible(timeout=5000)
        bob.get_by_role("button", name="Decline").click()
        expect(carol.get_by_text("Busy").first).to_be_visible(timeout=8000)
        check("Decline: carol hears busy, bob stays on the first call", bob.get_by_role("button", name="Hang up").count() == 1)
        carol.get_by_role("button", name="Close").click()

        # Add call: bob holds alice and dials carol (1003) himself
        bob.get_by_role("button", name="Add call").click()
        expect(bob.get_by_role("dialog", name="Add call")).to_be_visible(timeout=5000)
        check("Add call: overlay shows who is on hold", "On hold" in bob.get_by_role("dialog", name="Add call").inner_text())
        bob.get_by_label("Add call number").fill("1003")
        bob.get_by_role("button", name="Place second call").click()
        expect(carol.get_by_role("dialog", name="Incoming call")).to_be_visible(timeout=15000)
        carol.get_by_role("button", name="Answer", exact=True).click()
        expect(bob.get_by_role("button", name="Swap calls")).to_be_enabled(timeout=10000)
        a, b = _grows(mod, bob, 3)
        check("Add call: second call connects, first stays on hold", b > a + 500 and bob.get_by_text("On hold").count() >= 1, f"{a}->{b}")
        _cleanup(bob)
        expect(bob.get_by_label("Number")).to_be_visible(timeout=8000)
        _cleanup(alice, carol)
        expect(alice.get_by_label("Number")).to_be_visible(timeout=8000)
    except AssertionError as e:
        check("Decline / Add call", False, " | ".join(str(e).splitlines()[:3]))
        mod.shot(bob, "20x-fail3-bob")
        _cleanup(alice, bob, carol)
        time.sleep(2)
    carol.context.close()
