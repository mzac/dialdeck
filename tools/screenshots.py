"""Regenerate the screenshots in README.md and docs/images from a throwaway demo stack.

PRIVACY: run this only against a fresh stack that holds nothing but made-up data (never your own DialDeck). It signs in as
admin / admin, creates the made-up users alice (Alice Martin, 1001), bob (Bob Chen, 1002) and carol, invented contacts,
favorites, speed dials, page and feature buttons, places real calls through the bundled demo PBX, then captures phone-sized
(390x844) pages in dark mode, the dial pad in light mode and one desktop-width page.

    docker compose -p dialdeck-shots -f docker-compose.demo.yml -f tools/docker-compose.e2e.yml up -d --build --wait
    docker build -q -t dialdeck-e2e -f tools/Dockerfile.e2e tools
    docker run --rm --network host --ipc=host -e BASE_URL=http://localhost:18080 \
        -v "$PWD/tools":/tools -v "$PWD/docs/images":/out -w /tools dialdeck-e2e python screenshots.py /out
    docker compose -p dialdeck-shots down -v

Arguments: the output directory (default docs/images). Environment: BASE_URL (default
http://localhost:8080), SCALE (device scale factor, default 2), ONLY=name,name (capture just those images).
Shrinking the PNGs (pngquant) is a separate step: see docs/testing.md.
"""

import math
import os
import re
import struct
import sys
import tempfile
import time
import wave
from pathlib import Path

from playwright.sync_api import Page, expect, sync_playwright

from settings_nav import APPEARANCE, HELP, RINGING, open_settings

BASE = os.getenv("BASE_URL", "http://localhost:8080").rstrip("/")
SCALE = float(os.getenv("SCALE", "2"))
ONLY = {x for x in os.getenv("ONLY", "").split(",") if x}
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "docs" / "images")
PHONE = {"width": 390, "height": 844}
NOTE = "Agreed to visit on Saturday. Bring the ladder."
ADMIN_PW = "admin-pass-1"  # the password admin picks at the forced first-run change


def want(name: str) -> bool:
    return not ONLY or name in ONLY


def new_page(browser, scheme="dark", mobile=True) -> Page:
    ctx = browser.new_context(
        viewport=PHONE if mobile else {"width": 1280, "height": 800},
        device_scale_factor=SCALE if mobile else 1,
        is_mobile=mobile,
        has_touch=mobile,
        permissions=["microphone"],
        color_scheme=scheme,
        locale="en-US",
    )
    page = ctx.new_page()
    page.set_default_timeout(20000)
    return page


def api(page: Page, method: str, path: str, body=None):
    return page.evaluate(
        """async ([m, p, b]) => {
            const r = await fetch(p, {method: m, credentials: 'same-origin',
                headers: b ? {'Content-Type': 'application/json'} : undefined, body: b ? JSON.stringify(b) : undefined});
            let j = null; try { j = await r.json(); } catch (e) {}
            return [r.status, j];
        }""",
        [method, path, body],
    )


def must(page: Page, method: str, path: str, body=None):
    st, j = api(page, method, path, body)
    assert st < 300, f"{method} {path} -> {st} {j}"
    return j


def login(page: Page, user: str, pw: str, new_pw: str | None = None) -> None:
    page.goto(BASE)
    page.get_by_label("Username").fill(user)
    page.get_by_label("Password").fill(pw)
    page.get_by_role("button", name="Sign in", exact=True).click()
    if new_pw:
        forced = page.get_by_text("Choose your own password")
        try:
            expect(forced).to_be_visible(timeout=4000)
            page.get_by_label("Current password").fill(pw)
            page.get_by_label("New password", exact=True).fill(new_pw)
            page.get_by_label("Confirm new password").fill(new_pw)
            page.get_by_role("button", name="Change password").click()
        except AssertionError:  # ADMIN_PASSWORD is set (demo stack): no forced change, so change it through the API
            must(page, "POST", "/api/auth/change-password", {"current_password": pw, "new_password": new_pw})


def ready(page: Page) -> None:
    expect(page.get_by_text("Ready", exact=True)).to_be_visible(timeout=60000)


def to_phone(page: Page) -> None:
    """The dial pad, scrolled to the top, first-run checklist hidden."""
    page.get_by_role("button", name="Phone", exact=True).click()
    expect(page.get_by_label("Number")).to_be_visible()
    hide = page.get_by_role("button", name="Hide checklist")
    if hide.count():
        hide.click()
    page.evaluate("document.querySelectorAll('*').forEach(e => { if (e.scrollTop) e.scrollTop = 0; }); window.scrollTo(0, 0)")


def shot(page: Page, name: str) -> None:
    if not want(name):
        return
    page.wait_for_timeout(600)  # let transitions finish
    page.screenshot(path=str(OUT / f"{name}.png"))
    print("shot", name, flush=True)


def fake_tone() -> str:
    path = os.path.join(tempfile.gettempdir(), "dialdeck-shots-tone.wav")
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(48000)
        w.writeframes(b"".join(struct.pack("<h", int(9000 * math.sin(2 * math.pi * 440 * i / 48000))) for i in range(48000)))
    return path


def hang_up(page: Page) -> None:
    page.get_by_role("button", name="Hang up").click()
    end = page.get_by_role("button", name="End call")
    if end.count():
        end.click()
    expect(page.get_by_label("Number")).to_be_visible()


def call(page: Page, number: str, secs: float) -> None:
    page.get_by_label("Number").fill(number)
    page.get_by_role("button", name="Call", exact=True).click()
    expect(page.get_by_role("button", name="Keypad")).to_be_enabled(timeout=20000)
    page.wait_for_timeout(secs * 1000)
    hang_up(page)


def answer(page: Page) -> None:
    dlg = page.get_by_role("dialog", name="Incoming call")
    expect(dlg).to_be_visible(timeout=20000)
    slider = page.get_by_role("slider", name="Slide to answer")
    if slider.count():
        slider.focus()
        page.keyboard.press("Enter")
    else:
        page.get_by_role("button", name="Answer").click()
    expect(page.get_by_role("button", name="Hang up")).to_be_visible(timeout=20000)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(
            args=[
                "--use-fake-ui-for-media-stream",
                "--use-fake-device-for-media-stream",
                f"--use-file-for-fake-audio-capture={fake_tone()}",
                "--autoplay-policy=no-user-gesture-required",
            ]
        )

        # ---- first run: the login screen, then admin creates the made-up users ------------------------------
        page = new_page(browser)
        page.goto(BASE)
        expect(page.get_by_role("button", name="Sign in", exact=True)).to_be_visible()
        shot(page, "01-login-first-run")
        login(page, "admin", "admin", new_pw=ADMIN_PW)
        expect(page.get_by_text("Add your SIP account")).to_be_visible()
        for name, role in (("alice", "admin"), ("bob", "user"), ("carol", "user")):
            must(page, "POST", "/api/users", {"username": name, "password": f"{name}-demo-1", "role": role, "admin_password": ADMIN_PW})
        page.context.close()

        # ---- alice and bob sign in on two phones and add their made-up accounts --------------------------------
        alice, bob = new_page(browser), new_page(browser)
        login(alice, "alice", "alice-demo-1")
        login(bob, "bob", "bob-demo-1")
        expect(alice.get_by_text("Add your SIP account")).to_be_visible()
        for pg, label, ext, who in ((alice, "Home office", "1001", "Alice Martin"), (bob, "Work", "1002", "Bob Chen")):
            must(pg, "POST", "/api/profiles", {"label": label, "is_default": True, "server_host": "pbx", "username": ext,
                                                "display_name": who, "password": f"demo-{ext}"})
            pg.reload()
            ready(pg)
        pid = must(alice, "GET", "/api/profiles")[0]["id"]

        # ---- alice's address book, favorites, speed dials, page and feature buttons --------------------------------
        contacts = [
            ("Bob Chen", "", [("mobile", "1002")]),
            ("Carol Diaz", "", [("work", "1003")]),
            ("Dora Lee", "Lee & Sons Bakery", [("mobile", "555-0101"), ("home", "555-0102")]),
            ("Echo test", "", [("work", "600")]),
            ("Pizza Place", "", [("work", "555-0188")]),
            ("Plumber", "Pipe Dreams Ltd", [("mobile", "555-0142")]),
            ("Tom Baker", "", [("mobile", "555-0123")]),
        ]
        for name, company, nums in contacts:
            must(alice, "POST", "/api/contacts", {"name": name, "company": company, "numbers": [{"label": l, "number": n} for l, n in nums]})
        for name, number in (("Bob Chen", "1002"), ("Echo test", "600"), ("Dora Lee", "555-0101"), ("Pizza Place", "555-0188")):
            must(alice, "POST", "/api/favorites", {"name": name, "number": number})
        st, _ = api(alice, "PUT", "/api/speed-dials/2", {"label": "Bob Chen", "number": "1002"})
        api(alice, "PUT", "/api/speed-dials/3", {"label": "Echo test", "number": "600"})
        api(alice, "PUT", "/api/speed-dials/4", {"label": "Pizza Place", "number": "555-0188"})
        for label, kind, tpl, where in (
            ("Park", "dtmf", "#72", "incall"),
            ("Call back", "dtmf", "*69", "incall"),
            ("To Bob", "transfer", "1002", "incall"),
        ):
            must(alice, "POST", "/api/features", {"label": label, "kind": kind, "template": tpl, "where": where})
        alice.reload()
        ready(alice)

        # ---- real calls so Recents, history and stats look lived in ------------------------------------------------
        call(alice, "600", 4)
        call(alice, "601", 3)
        # bob calls alice: capture the full-screen incoming call, then answer it
        to_phone(bob)
        bob.get_by_label("Number").fill("1001")
        bob.get_by_role("button", name="Call", exact=True).click()
        expect(alice.get_by_role("dialog", name="Incoming call")).to_be_visible(timeout=20000)
        alice.wait_for_timeout(1500)
        shot(alice, "11-incoming")
        answer(alice)
        alice.wait_for_timeout(3000)
        hang_up(alice)
        to_phone(bob) if bob.get_by_label("Number").count() == 0 else None
        # a missed call: bob rings, alice does not answer
        bob.get_by_label("Number").fill("1001")
        bob.get_by_role("button", name="Call", exact=True).click()
        expect(alice.get_by_role("dialog", name="Incoming call")).to_be_visible(timeout=20000)
        bob.wait_for_timeout(3000)
        hang_up(bob)
        # the call to keep: alice calls bob, bob answers; the in-call screen with notes and the feature strip
        alice.get_by_label("Number").fill("1002")
        alice.get_by_role("button", name="Call", exact=True).click()
        answer(bob)
        expect(alice.get_by_role("button", name="Keypad")).to_be_enabled(timeout=20000)
        alice.get_by_role("button", name=re.compile(r"^Notes$")).click()
        alice.get_by_label("Call notes").fill(NOTE)
        alice.wait_for_timeout(2500)
        shot(alice, "07-in-call")
        hang_up(alice)
        bob.wait_for_timeout(1500)  # the far end hangs up too; bob may be left on an ended-call screen
        close = bob.get_by_role("button", name="Close", exact=True)
        if close.count():
            close.click()
        alice.wait_for_timeout(1000)
        # the post-call sheet (calls over 10 s only) is not expected here, but dismiss anything left over
        for name in ("Close", "Done", "Skip", "Dismiss"):
            b = alice.get_by_role("button", name=name, exact=True)
            if b.count():
                b.first.click()
        # annotate the call to bob for the detail screen
        hist = must(alice, "GET", "/api/history")
        rows = hist if isinstance(hist, list) else hist.get("items", [])
        bobcall = next(r for r in rows if r.get("remote_number", "").endswith("1002") and r.get("direction") == "out")
        must(alice, "PATCH", f"/api/history/{bobcall['id']}", {"note": NOTE, "tags": ["house", "work"], "rating": 5, "follow_up": True})

        # ---- the screens, dark ---------------------------------------------------------------------------------
        alice.reload()
        ready(alice)
        to_phone(alice)
        shot(alice, "06-dialer")
        alice_screens(alice)

        # ---- the dial pad in light mode, and one desktop-width page ----------------------------------------------------
        light = new_page(browser, scheme="light")
        login(light, "alice", "alice-demo-1")
        ready(light)
        to_phone(light)
        shot(light, "06-dialer-light")
        light.context.close()

        desk = new_page(browser, mobile=False)
        login(desk, "alice", "alice-demo-1")
        ready(desk)
        to_phone(desk)
        desk.get_by_label("Number").fill("1002")
        shot(desk, "18-desktop")

    return 0


def nav(page: Page, name: str, exact: bool = False) -> None:
    page.get_by_role("button", name=name if exact else re.compile(rf"(^|\s){name}$")).first.click()
    page.wait_for_timeout(500)


def recents(page: Page) -> None:
    nav(page, "Recents")


def details(page: Page) -> None:
    """The call detail page of the newest call with Bob Chen (note, tags, rating)."""
    recents(page)
    page.get_by_role("button", name=re.compile("^More actions for Bob Chen")).first.click()
    page.get_by_role("button", name="Details").first.click()
    expect(page.get_by_role("heading", name="Bob Chen")).to_be_visible()
    page.wait_for_timeout(500)


def section(page: Page, name: str) -> None:
    reg = page.locator("section", has=page.get_by_role("heading", name=name, exact=True)).last
    reg.evaluate("e => e.scrollIntoView({block: 'start'})")
    page.evaluate("window.scrollBy(0, -70)")  # keep the heading clear of the sticky header


def alice_screens(page: Page) -> None:
    recents(page)
    shot(page, "12-recents")
    details(page)
    shot(page, "13-call-detail")
    nav(page, "Contacts")
    shot(page, "14-contacts")
    nav(page, "Accounts")
    shot(page, "05-accounts")
    nav(page, "Settings", exact=True)
    shot(page, "17-settings")  # the grouped Settings menu
    open_settings(page, APPEARANCE)
    page.wait_for_timeout(500)
    shot(page, "24-settings-group")  # one group page (accent colours, density, language ...)
    open_settings(page, HELP)
    page.get_by_role("button", name="Connection status", exact=True).click()
    expect(page.get_by_role("heading", name="Connection status")).to_be_visible()
    page.wait_for_timeout(1500)
    page.get_by_text(re.compile("^All accounts")).evaluate("e => e.scrollIntoView({block: 'start'})")
    page.evaluate("window.scrollBy(0, -90)")
    shot(page, "16-status")
    page.get_by_role("button", name=re.compile(r"^Back")).first.click()
    open_settings(page, RINGING)
    page.locator("#ic-who").select_option("listed")
    page.get_by_label("Numbers (one per line)").fill("1002")
    section(page, "Intercom and auto-answer")
    shot(page, "20-intercom-settings")
    # a page button (hold to talk) shows on the dial pad and is set up in Settings
    pid = must(page, "GET", "/api/profiles")[0]["id"]
    btn = must(page, "POST", "/api/paging", {"profile_id": pid, "label": "Kitchen", "target": "1002"})
    nav(page, "Phone", exact=True)  # leave and re-enter Settings so it loads the new button
    open_settings(page, RINGING)
    page.wait_for_timeout(1000)
    section(page, "Intercom / Page buttons")
    shot(page, "23-page-buttons")
    must(page, "DELETE", f"/api/paging/{btn['id']}")




if __name__ == "__main__":
    sys.exit(main())
