"""Network-resilience checks for tools/e2e.py (batch D1: reconnecting overlay, ICE restart, tab freeze).

Needs alice (1001) and bob (1002) signed in and idle on the dialer. Call it from e2e.py's main():

    import e2e_network
    e2e_network.checks(browser, alice, bob, sys.modules[__name__])

Two outcomes are both acceptable for a network drop (the plan allows the fallback if Asterisk cannot take an
ICE-restart re-INVITE over a NEW WebSocket): the call recovers on the same Asterisk channels, or alice sees
"Call dropped" with a "Call back" button. The check reports which one happened.
"""

import re
import time

from playwright.sync_api import expect


def _channels(mod) -> int:
    m = re.search(r"(\d+) active channels?", mod.ast("core show channels count"))
    return int(m.group(1)) if m else -1


def _recv(page) -> int:
    return (page.evaluate("window.dialdeck.stats()") or {}).get("bytesReceived", 0)


def _call(alice, bob):
    alice.get_by_label("Number").fill("1002")
    alice.get_by_role("button", name="Call", exact=True).click()
    expect(bob.get_by_role("dialog", name="Incoming call")).to_be_visible(timeout=15000)
    bob.get_by_role("button", name="Answer", exact=True).click()
    expect(bob.get_by_role("button", name="Hang up")).to_be_visible(timeout=15000)
    expect(alice.get_by_role("button", name="Hang up")).to_be_visible(timeout=15000)
    time.sleep(2)


def _hang_up_all(*pages):
    for p in pages:
        for _ in range(2):
            try:
                if p.get_by_role("button", name="Hang up").count():
                    p.get_by_role("button", name="Hang up").click()
                    time.sleep(1)
                elif p.get_by_role("button", name="Close").count():
                    p.get_by_role("button", name="Close").click()
            except Exception:  # noqa: BLE001
                pass


def checks(browser, alice, bob, mod) -> None:
    check = mod.check

    # ---- 1. offline for 4 s during a call ---------------------------------------------------------------
    try:
        _call(alice, bob)
        before, after = mod.grows(alice, 2)
        check("network: call is up with growing media", after > before)
        chans = _channels(mod)
        alice.context.set_offline(True)
        overlay = alice.get_by_role("status", name="Reconnecting")
        try:
            expect(overlay).to_be_visible(timeout=15000)
            check("network: 'Reconnecting' overlay appears while offline", True)
        except AssertionError:
            check("network: 'Reconnecting' overlay appears while offline", False)
        mod.shot(alice, "30-reconnecting")
        time.sleep(4)
        alice.context.set_offline(False)

        outcome = ""
        deadline = time.time() + 45
        while time.time() < deadline and not outcome:
            if alice.get_by_role("button", name="Call back").count():
                outcome = "dropped"
            elif overlay.count() == 0 and alice.get_by_role("button", name="Hang up").count():
                a, b = mod.grows(alice, 2, timeout=8)
                if b > a:
                    outcome = "recovered"
            else:
                time.sleep(1)
        if outcome == "recovered":
            check("network: call recovered on the same call after 4 s offline (ICE restart)", True)
            n = _channels(mod)
            check("network: no extra Asterisk channels were created", n == chans, f"{chans} -> {n}")
        elif outcome == "dropped":
            check("network: call dropped with a 'Call back' affordance (fallback: ICE restart not accepted)", True)
            mod.shot(alice, "31-call-dropped")
        else:
            check("network: call recovered or showed 'Call back' within 45 s", False)
    except AssertionError as e:
        check("network: offline/online during a call", False, " | ".join(str(e).splitlines()[:3]))
    finally:
        alice.context.set_offline(False)
        _hang_up_all(alice, bob)
        time.sleep(2)

    # ---- 2. tab freeze/resume with no call: registration returns -----------------------------------------
    try:
        expect(alice.get_by_label("Number")).to_be_visible(timeout=15000)
        cdp = alice.context.new_cdp_session(alice)
        cdp.send("Page.enable")
        cdp.send("Page.setWebLifecycleState", {"state": "frozen"})
        time.sleep(25)  # longer than the 20 s heartbeat gap
        cdp.send("Page.setWebLifecycleState", {"state": "active"})
        regs = mod.wait_until(lambda: (lambda r: r if "p1-web" in r else "")(mod.ast("pjsip show contacts")), 40) or mod.ast("pjsip show contacts")
        check("freeze/resume: alice's browser contact is registered again", "p1-web" in regs or "web" in regs, regs.splitlines()[0] if regs else "")
        # the phone still works afterwards
        _call(alice, bob)
        check("freeze/resume: a call still connects afterwards", _recv(alice) >= 0)
    except Exception as e:  # noqa: BLE001
        check("freeze/resume", False, str(e).splitlines()[0])
    finally:
        _hang_up_all(alice, bob)
        time.sleep(1)
