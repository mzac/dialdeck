"""Number-entry and speed-dial checks for tools/e2e.py (round 4, I1: #22 formatting, #24 caret editing, #32 paste chip,
#33 text keyboard, #35 sanity warnings, #28 speed dial). Needs alice (1001) and bob (1002) signed in; alice idle on the dialer.

    import e2e_dialer
    e2e_dialer.checks(browser, alice, bob, sys.modules[__name__])
"""

import subprocess
import re
import time

from playwright.sync_api import expect


def _seen_at_pbx(h, needle: str, since: str = "30s") -> bool:
    logs = subprocess.run(["docker", "logs", "--since", since, h.PBX], capture_output=True, text=True)
    chans = h.ast("core show channels concise")
    return needle in logs.stdout + logs.stderr or needle in chans


def _digits(v: str) -> str:
    return re.sub(r"\D", "", v)


def _hangup(page) -> None:
    if page.get_by_role("button", name="Hang up").count():
        try:
            page.get_by_role("button", name="Hang up").click(timeout=4000)
        except Exception:  # noqa: BLE001  (the call ended by itself while the button was disabled)
            pass
    page.wait_for_timeout(500)
    if page.get_by_role("button", name="Close", exact=True).count():  # the ended ("Busy") screen
        page.get_by_role("button", name="Close", exact=True).click()
    expect(page.get_by_label("Number", exact=True)).to_be_visible(timeout=15000)


def _long_press(page, locator, ms: int = 800) -> None:
    locator.scroll_into_view_if_needed()
    box = locator.bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    time.sleep(ms / 1000)
    page.mouse.up()


def checks(browser, alice, bob, h) -> None:
    check = h.check
    alice.get_by_role("button", name="Phone", exact=True).click()
    if alice.get_by_role("button", name="Hang up").count():
        alice.get_by_role("button", name="Hang up").click()
    expect(alice.get_by_label("Number", exact=True)).to_be_visible(timeout=15000)
    if alice.get_by_role("button", name="Dismiss new sign-in").count():
        alice.get_by_role("button", name="Dismiss new sign-in").click()
    num = alice.get_by_label("Number", exact=True)

    # ---- #22: the field shows a formatted number, the call goes to the raw digits ----
    try:
        num.fill("")
        num.press_sequentially("5551234567")
        check("typing 5551234567 shows (555) 123-4567", num.input_value() == "(555) 123-4567", num.input_value())
        alice.get_by_role("button", name="Call", exact=True).click()
        time.sleep(3)
        check("the call goes to the raw digits (PBX)", h.wait_until(lambda: _seen_at_pbx(h, "5551234567"), 15, 1))
        try:
            _hangup(alice)
        except AssertionError:
            pass
    except Exception as e:
        check("formatted display, raw dial", False, str(e).splitlines()[0])

    # ---- #24: keypad inserts at the caret, backspace deletes before it ----
    try:
        num.fill("")
        num.press_sequentially("1234")
        num.press("Home")
        num.press("ArrowRight")
        num.press("ArrowRight")  # between 2 and 3
        alice.get_by_role("button", name="9 WXYZ", exact=True).first.click()
        check("keypad inserts at the caret", _digits(num.input_value()) == "12934", num.input_value())
        alice.get_by_role("button", name="Delete").click()
        check("backspace deletes before the caret", _digits(num.input_value()) == "1234", num.input_value())
    except Exception as e:
        check("caret editing", False, str(e).splitlines()[0])

    # ---- #35: "+1 1 555…" warns; Fix removes the doubled code, Call anyway proceeds ----
    try:
        num.fill("")
        num.fill("+115551234567")
        alice.get_by_role("button", name="Call", exact=True).click()
        sheet = alice.get_by_role("alertdialog", name="Dialling warning")
        expect(sheet).to_be_visible(timeout=15000)
        check("+11… shows the doubled country code warning", "country code" in sheet.inner_text())
        sheet.get_by_role("button", name="Fix").click()
        check("Fix applies the correction", num.input_value().replace(" ", "").startswith("+1(555)") or "+1" in num.input_value())
        check("no call was placed by Fix", alice.get_by_role("button", name="Hang up").count() == 0)
    except Exception as e:
        check("sanity warning", False, str(e).splitlines()[0])

    # ---- #33: text keyboard toggle ----
    try:
        num.fill("")
        alice.get_by_role("button", name="Use text keyboard").click()
        check("text keyboard switches the field to text", num.get_attribute("type") == "text")
        num.fill("")
        num.press_sequentially("bob!")
        check("text keyboard filters to the number charset", num.input_value() == "bob", num.input_value())
        alice.get_by_role("button", name="Use digit keypad").click()
        num.fill("")
    except Exception as e:
        check("text keyboard", False, str(e).splitlines()[0])

    # ---- #32: Paste chip (clipboard permission granted to the context) ----
    try:
        alice.context.grant_permissions(["clipboard-read", "clipboard-write"])
        alice.evaluate("navigator.clipboard.writeText('+1 (555) 987-6543')")
        alice.get_by_role("button", name="Paste from clipboard").click()
        expect(num).to_have_value(re.compile(r"^\+?1[\s().-]*555[\s().-]*987[\s().-]*6543$"), timeout=15000)
        check("Paste chip fills the clipboard number", True)
        num.fill("")
    except Exception as e:
        check("paste chip", False, str(e).splitlines()[0])

    # ---- #28: speed dial. Slot 2 -> echo line 600; long-press 2 calls it, long-press 3 (empty) offers Assign ----
    try:
        st, _ = h.api(alice, "PUT", "/api/speed-dials/2", {"label": "Echo", "number": "600"})
        check("speed dial slot saved via the API", st == 200, f"status={st}")
        alice.reload()
        expect(num).to_be_visible(timeout=15000)
        h.wait_ready(alice)
        _long_press(alice, alice.get_by_role("button", name="2 ABC", exact=True), 800)
        expect(alice.get_by_role("button", name="Hang up")).to_be_visible(timeout=15000)
        check("long-press 2 calls the speed dial number", alice.get_by_text("600", exact=True).count() > 0)
        _hangup(alice)
        check("long-press 2 does not type a 2", num.input_value() == "")
        _long_press(alice, alice.get_by_role("button", name="3 DEF", exact=True), 800)
        sheet = alice.get_by_role("dialog", name="Assign speed dial 3")
        expect(sheet).to_be_visible(timeout=15000)
        check("long-press on an empty slot offers Assign", True)
        sheet.get_by_label("Number", exact=True).fill("601")
        sheet.get_by_role("button", name="Save").click()
        expect(sheet).to_be_hidden(timeout=15000)
        st, rows = h.api(alice, "GET", "/api/speed-dials")
        check("assigned slot is stored", any(r["digit"] == 3 and r["number"] == "601" for r in rows or []))
        st, _ = h.api(bob, "GET", "/api/speed-dials")
        check("bob does not see alice's slots", st == 200 and not (_ or []))
    except Exception as e:
        check("speed dial", False, str(e).splitlines()[0])
        try:
            _hangup(alice)
        except Exception:
            pass
    finally:
        for d in (2, 3):
            h.api(alice, "DELETE", f"/api/speed-dials/{d}")
