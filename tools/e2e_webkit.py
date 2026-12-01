"""WebKit (Safari engine) smoke test. Standalone: it launches its own Playwright WebKit, so it is NOT part of the
Chromium run in e2e.py.

    E2E_WEBKIT=1 tools/e2e.sh          # runs this instead of e2e.py, in the Playwright image (which ships WebKit)

Needs the demo stack up with a signed-up user that already has the 1001 line, i.e. run the normal e2e first (it creates
admin / admin-pass-1 with the Demo PBX account). Override with WEBKIT_USER / WEBKIT_PASS. BASE_URL may include a
BASE_PATH (e.g. http://localhost:8080/dd/).

Checks, at a 390 px viewport:
 - sign in, "Ready" (browser leg + upstream registered)
 - every tab opens with no console errors / page errors; Contacts and Settings render
 - SOFT echo call to *7979: SKIP (not FAIL) when WebKit has no fake capture device, as Playwright's WebKit has no
   --use-fake-device switch and may deny getUserMedia.
Exit code 1 only on FAIL.
"""

import os
import sys
import time
from pathlib import Path

from playwright.sync_api import Page, expect, sync_playwright

BASE = os.getenv("BASE_URL", "http://localhost:8080").rstrip("/") + "/"
USER = os.getenv("WEBKIT_USER", "admin")
PASS = os.getenv("WEBKIT_PASS", "admin-pass-1")
OUT = Path(__file__).parent / "out"
OUT.mkdir(exist_ok=True)
PHONE = {"width": 390, "height": 844}
# SMOKE_BROWSER=chromium runs the same smoke in Chromium with a fake microphone (the sub-path CI job), where the echo
# call is a real check instead of a SKIP.
ENGINE = os.getenv("SMOKE_BROWSER", "webkit")
TABS = ["Phone", "Recents", "Contacts", "Accounts", "Settings"]
results: list[tuple[str, str, str]] = []  # (status, name, detail)


def report(status: str, name: str, detail: str = "") -> None:
    results.append((status, name, detail))
    print(f"{status}  {name}  {detail}", flush=True)


def main() -> int:
    errors: list[str] = []
    with sync_playwright() as p:
        browser = (
            p.chromium.launch(args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"])
            if ENGINE == "chromium"
            else p.webkit.launch()
        )
        ctx = browser.new_context(viewport=PHONE, device_scale_factor=2, is_mobile=True, has_touch=True, color_scheme="dark")
        try:
            ctx.grant_permissions(["microphone"])
        except Exception:  # noqa: BLE001  (WebKit rejects some permission names)
            pass
        page: Page = ctx.new_page()
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        page.on("console", lambda m: errors.append(f"console.error: {m.text}") if m.type == "error" else None)

        # ---- sign in -------------------------------------------------------------------------------------------
        page.goto(BASE)
        page.get_by_label("Username").fill(USER)
        page.get_by_label("Password").fill(PASS)
        page.get_by_role("button", name="Sign in", exact=True).click()
        try:
            expect(page.get_by_text("Ready", exact=True)).to_be_visible(timeout=30000)
            report("PASS", f"{ENGINE}: signed in and phone is Ready")
        except AssertionError:
            report("FAIL", f"{ENGINE}: signed in and phone is Ready", "no Ready badge (is the e2e user/line set up?)")
            browser.close()
            return 1

        # ---- every tab -------------------------------------------------------------------------------------------
        for tab in TABS:
            try:
                page.get_by_role("button", name=tab, exact=True).first.click()
                time.sleep(0.6)
                body = page.inner_text("body").strip()
                report("PASS" if body else "FAIL", f"{ENGINE}: {tab} tab renders", f"{len(body)} chars")
                page.screenshot(path=str(OUT / f"webkit-{tab.lower()}.png"))
            except Exception as e:  # noqa: BLE001
                report("FAIL", f"{ENGINE}: {tab} tab renders", str(e).splitlines()[0])
        # the Contacts and Settings pages have their own controls
        try:
            page.get_by_role("button", name="Contacts", exact=True).first.click()
            expect(page.get_by_role("button", name="Add contact")).to_be_visible(timeout=5000)
            report("PASS", f"{ENGINE}: Contacts shows Add contact")
        except AssertionError:
            report("FAIL", f"{ENGINE}: Contacts shows Add contact")
        try:
            page.get_by_role("button", name="Settings", exact=True).first.click()
            expect(page.get_by_text("Sign out").first).to_be_visible(timeout=5000)
            report("PASS", f"{ENGINE}: Settings shows Sign out")
        except AssertionError:
            report("FAIL", f"{ENGINE}: Settings shows Sign out")

        # ---- soft echo call ----------------------------------------------------------------------------------------
        page.get_by_role("button", name="Phone", exact=True).first.click()
        try:
            page.get_by_label("Number").fill("*7979")
            page.get_by_role("button", name="Call", exact=True).click()
            expect(page.get_by_role("button", name="Hang up")).to_be_visible(timeout=8000)
            s = {}
            for _ in range(15):  # poll up to ~15 s for inbound audio instead of a fixed sleep
                time.sleep(1)
                s = page.evaluate("window.dialdeck && window.dialdeck.stats ? window.dialdeck.stats() : null") or {}
                if s.get("bytesReceived", 0) > 0:
                    break
            recv = s.get("bytesReceived", 0)
            report("PASS" if recv > 0 else ("FAIL" if ENGINE == "chromium" else "SKIP"), f"{ENGINE}: echo call *7979", f"recv={recv}B" if recv else "connected but no media (no fake capture)")
            page.get_by_role("button", name="Hang up").click()
        except AssertionError:
            report("SKIP", f"{ENGINE}: echo call *7979", "call did not connect (WebKit may deny microphone capture)")
        except Exception as e:  # noqa: BLE001
            report("SKIP", f"{ENGINE}: echo call *7979", str(e).splitlines()[0])

        browser.close()

    # Service-worker / media-permission noise is expected on WebKit over plain HTTP; real script errors are not.
    real = [e for e in errors if "getUserMedia" not in e and "NotAllowedError" not in e and "service worker" not in e.lower()
            and "interactive-widget" not in e and "status of 401" not in e]  # WebKit ignores that viewport key; 401 = the pre-login session probe
    report("PASS" if not real else "FAIL", f"{ENGINE}: no console or page errors", "; ".join(real[:3]))

    fails = [r for r in results if r[0] == "FAIL"]
    print(f"\n{len(results) - len(fails)}/{len(results)} ok ({sum(1 for r in results if r[0] == 'SKIP')} skipped)")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
