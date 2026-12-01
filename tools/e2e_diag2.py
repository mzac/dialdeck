"""Diagnostics: full network test and the test recording (batch K3). Needs alice signed in and registered.

Integrator: call from e2e.py's main() once alice is registered:

    import e2e_diag2
    e2e_diag2.checks(browser, alice, bob, sys.modules[__name__])

Covers: the Network test runs (10 s echo call to *7979) and shows the "Direct UDP" row green; the test recording
produces a playable blob longer than 4 s. The page uses a fake microphone (the e2e browser launches with one).
WebHID is Chromium-only and needs real hardware, so it is covered by the Vitest fixtures, not here.
"""

import re

from playwright.sync_api import expect

from settings_nav import ACCOUNT, ADMIN, APPEARANCE, CALLS, CONTACTS, HELP, RINGING, open_settings  # noqa: F401


def _open_diag(page):
    open_settings(page, HELP)
    page.get_by_role("button", name="Diagnostics", exact=True).click()
    expect(page.get_by_role("heading", name="Diagnostics")).to_be_visible(timeout=10000)


def _network(alice, h) -> None:
    _open_diag(alice)
    alice.get_by_role("button", name="Test network").click()
    expect(alice.get_by_role("status", name="Network test result")).to_be_visible(timeout=40000)
    row = alice.get_by_role("listitem", name="Direct UDP")
    expect(row).to_be_visible(timeout=5000)
    label = row.get_attribute("aria-label") or ""
    h.check("network test: Direct UDP row is green", label.endswith(": OK"), label)
    h.check("network test: shows round trip", alice.get_by_role("listitem", name="Round trip").count() > 0)


def _recording(alice, h) -> None:
    _open_diag(alice)
    alice.get_by_role("button", name="Record 5 seconds").click()
    done = alice.get_by_text("Recorded ")
    expect(done).to_be_visible(timeout=15000)
    m = re.search(r"Recorded ([\d.]+) s", done.inner_text())
    secs = float(m.group(1)) if m else 0.0
    h.check("test recording lasts more than 4 s", secs > 4, f"seconds={secs}")
    # No fetch(blob:): the page CSP's connect-src 'self' forbids it (media-src allows blob:, which is what playback needs).
    ok = alice.evaluate(
        """async () => {
            const a = document.querySelector('audio[aria-label="Recording playback"]');
            if (!a || !a.src.startsWith('blob:')) return false;
            for (let i = 0; i < 50 && a.readyState < 1 && !a.error; i++) await new Promise((r) => setTimeout(r, 100));
            return !a.error && a.readyState >= 1;
        }"""
    )
    h.check("test recording is a playable blob", bool(ok))


def checks(browser, alice, bob, h) -> None:
    """Each part is wrapped, so one timeout fails its own check and the run goes on."""
    for name, part in (("network test", _network), ("test recording", _recording)):
        try:
            part(alice, h)
        except Exception as e:  # noqa: BLE001 (playwright timeouts, assertion errors)
            h.check(f"diag2: {name}", False, str(e).splitlines()[0] if str(e) else type(e).__name__)
