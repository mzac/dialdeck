"""Feature-code button checks for tools/e2e.py (round 4, J2: #26 saved DTMF, #57 park, #59 feature buttons).
Needs alice (1001) signed in with a registered line and bob (1002) up. Requires the integrator's mounting of
FeatureStrip on the phone screen and in the call screen.

    import e2e_features
    e2e_features.checks(browser, alice, bob, sys.modules[__name__])
"""

import datetime
import re
import subprocess

from playwright.sync_api import expect


_h = None  # the e2e module, set by checks(): wait_until lives there


def _heard(h, since: str = "40s") -> list[str]:
    logs = subprocess.run(["docker", "logs", "--since", since, h.PBX], capture_output=True, text=True)
    return re.findall(r"DTMF received: (\S*)", logs.stdout + logs.stderr)


def _wait(cond, timeout: float = 20.0, step: float = 0.5) -> bool:
    return bool(_h.wait_until(cond, timeout=timeout, interval=step))


def _hangup(page) -> None:
    try:  # the PBX side may already have ended the call (602 hangs up after reading digits)
        page.get_by_role("button", name="Hang up").click(timeout=3000)
    except Exception:
        pass
    expect(page.get_by_label("Number")).to_be_visible(timeout=15000)


def _clear(h, page) -> None:
    for b in h.api(page, "GET", "/api/features")[1] or []:
        h.api(page, "DELETE", f"/api/features/{b['id']}")


def checks(browser, alice, bob, h) -> None:
    global _h
    _h = h
    check = h.check
    alice.get_by_role("button", name="Phone", exact=True).click()
    if alice.get_by_role("button", name="Hang up").count():
        alice.get_by_role("button", name="Hang up").click()
    expect(alice.get_by_label("Number")).to_be_visible(timeout=15000)
    if alice.get_by_role("button", name="Dismiss new sign-in").count():
        alice.get_by_role("button", name="Dismiss new sign-in").click()

    try:
        _clear(h, alice)
        h.api(alice, "POST", "/api/features", {"label": "Echo", "kind": "dial", "template": "600", "where": "phone"})
        h.api(alice, "POST", "/api/features", {"label": "Send PIN", "kind": "dtmf", "template": "4242", "where": "incall"})
        alice.reload()
        expect(alice.get_by_label("Number")).to_be_visible(timeout=20000)
        h.wait_ready(alice)

        # ---- #59: a dial button on the phone screen places the call ----
        echo = alice.get_by_role("group", name="Feature codes").get_by_role("button", name="Echo", exact=True)
        expect(echo).to_be_visible(timeout=20000)
        echo.click()
        try:
            expect(alice.get_by_role("button", name="Hang up")).to_be_visible(timeout=15000)
            check("feature button 'Echo' dials 600", alice.get_by_text("600", exact=True).count() > 0)
        except AssertionError as e:
            check("feature button 'Echo' dials 600", False, str(e).splitlines()[0])
        _hangup(alice)

        # ---- #26/#59: a dtmf button sends its tones inside a call (602 reads digits and logs them) ----
        alice.get_by_label("Number").fill("602")
        alice.get_by_role("button", name="Call", exact=True).click()
        pin = alice.get_by_role("group", name="Feature codes").get_by_role("button", name="Send PIN", exact=True)
        expect(pin).to_be_visible(timeout=20000)
        expect(pin).to_be_enabled(timeout=20000)  # enabled once the call is answered
        since = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")  # only tones sent after the click
        pin.click()
        ok = _wait(lambda: "4242" in _heard(h, since), timeout=30)
        check("dtmf feature button sends 4242 to the PBX", ok, "no new 4242 in the PBX log")
        try:
            _hangup(alice)
        except AssertionError:
            pass
    except Exception as e:  # Playwright timeouts are not AssertionErrors
        check("feature buttons", False, str(e).splitlines()[0])
        try:
            _hangup(alice)
        except AssertionError:
            pass
    finally:
        try:
            _clear(h, alice)
        except Exception:
            pass
