"""In-call tool checks for tools/e2e.py (round 4, J1: #66 call notes, #72 post-call sheet, #73 hang-up guard, #120 quality
capture). Needs alice (1001, profile id 1) signed in and idle on the dialer, with PostCallSheet mounted by the app.

    import e2e_incall
    e2e_incall.checks(browser, alice, bob, sys.modules[__name__])

The in-call settings are per device (localStorage key `dialdeck.incall`), so the test sets them directly and reloads.
"""

import json
import re
import time

from playwright.sync_api import expect

PREFS_KEY = "dialdeck.incall"


def _set_prefs(page, h, prefs: dict | None) -> None:
    page.evaluate(
        """([k, v]) => { if (v === null) localStorage.removeItem(k); else localStorage.setItem(k, v); }""",
        [PREFS_KEY, json.dumps(prefs) if prefs is not None else None],
    )
    page.reload()
    expect(page.get_by_label("Number")).to_be_visible(timeout=30000)
    h.wait_ready(page)


def _idle(page) -> None:
    page.get_by_role("button", name="Phone", exact=True).click()
    if page.get_by_role("button", name="Hang up").count():
        page.get_by_role("button", name="Hang up").click()
        confirm = page.get_by_role("button", name="End call")
        if confirm.count():
            confirm.click()
    expect(page.get_by_label("Number")).to_be_visible(timeout=15000)
    if page.get_by_role("button", name="Dismiss new sign-in").count():
        page.get_by_role("button", name="Dismiss new sign-in").click()


def _call_echo(page) -> None:
    page.get_by_label("Number").fill("600")
    page.get_by_role("button", name="Call", exact=True).click()
    expect(page.get_by_role("button", name="Keypad")).to_be_enabled(timeout=15000)


def _newest(page, h):
    hist = page.evaluate("fetch('/api/history').then(r => r.json())")
    rows = hist if isinstance(hist, list) else (hist or {}).get("items", [])
    return rows[0] if rows else {}


def checks(browser, alice, bob, h) -> None:
    check = h.check
    try:
        _idle(alice)
    except AssertionError:
        pass

    # ---- #66 + #72 + #120: note during the call, sheet after it, rating saved with the MOS ----
    try:
        _set_prefs(alice, h, {"postCall": "long", "guard": False})
        _call_echo(alice)
        t0 = time.time()
        alice.get_by_role("button", name=re.compile(r"^Notes$")).click()
        note = alice.get_by_label("Call notes")
        note.fill("e2e call note")
        check("call notes field accepts text", note.input_value() == "e2e call note")
        # the sheet only appears for calls over 10 s, and the quality score needs media packets
        deadline = time.time() + 40
        packets = 0
        while time.time() < deadline and (time.time() - t0 < 12 or packets == 0):
            try:
                packets = h.stats(alice).get("packetsReceived", 0)
            except Exception:
                packets = 0
            time.sleep(1)
        alice.get_by_role("button", name="Hang up").click()
        sheet = alice.get_by_role("dialog", name=re.compile(r"^Call with"))
        expect(sheet).to_be_visible(timeout=10000)
        check("post-call sheet shows after a call over 10 s", True)
        check(
            "post-call sheet carries the note typed during the call",
            sheet.get_by_label("Note").input_value() == "e2e call note",
        )
        check("post-call sheet shows a quality badge", sheet.get_by_text(re.compile(r"^MOS ")).count() > 0)
        sheet.get_by_role("button", name="4 stars").click()
        sheet.get_by_role("button", name="Save", exact=True).click()
        expect(sheet).to_be_hidden(timeout=5000)
        # the call row closes a moment after hang-up: poll instead of sleeping
        row: dict = {}
        deadline = time.time() + 30
        while time.time() < deadline:
            row = _newest(alice, h)
            if row.get("rating") == 4 and row.get("note") and row.get("mos"):
                break
            time.sleep(1)
        check("history row has the note", row.get("note") == "e2e call note", str(row)[:300])
        check("history row has the rating", row.get("rating") == 4, str(row.get("rating")))
        check("history row has a MOS", bool(row.get("mos")) and 1 <= float(row["mos"]) <= 4.5, str(row.get("mos")))
    except Exception as e:  # Playwright timeouts are not AssertionErrors
        check("post-call sheet flow", False, str(e).splitlines()[0])
        try:
            _idle(alice)
        except Exception:
            pass

    # ---- #73: hang-up guard at 0 minutes asks every time ----
    try:
        _set_prefs(alice, h, {"postCall": "off", "guard": True, "guardMin": 0})
        _call_echo(alice)
        alice.get_by_role("button", name="Hang up").click()
        ask = alice.get_by_role("alertdialog", name="End this call?")
        expect(ask).to_be_visible(timeout=5000)
        check("hang-up guard asks for confirmation", True)
        ask.get_by_role("button", name="Keep talking").click()
        expect(ask).to_be_hidden(timeout=3000)
        check("'Keep talking' keeps the call up", alice.get_by_role("button", name="Hang up").is_visible())
        alice.get_by_role("button", name="Hang up").click()
        alice.get_by_role("alertdialog", name="End this call?").get_by_role("button", name="End call").click()
        expect(alice.get_by_label("Number")).to_be_visible(timeout=10000)
        check("'End call' hangs up", True)
    except Exception as e:
        check("hang-up guard", False, str(e).splitlines()[0])
        try:
            _idle(alice)
        except Exception:
            pass
    finally:
        _set_prefs(alice, h, None)
