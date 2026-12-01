"""End-to-end test against the demo stack (docker-compose.demo.yml).

Drives two real Chromium sessions (fake microphone, phone-sized viewport) through
DialDeck → Asterisk → demo PBX and checks that audio actually flows.

    docker compose -f docker-compose.demo.yml down -v && docker compose -f docker-compose.demo.yml up -d --build
    tools/e2e.sh            # runs this script in the Playwright container

Screenshots go to tools/out/.
"""

import os
import re
import subprocess
import sys
import time
from pathlib import Path

from playwright.sync_api import Browser, Page, expect, sync_playwright

from settings_nav import ACCOUNT, ADMIN, APPEARANCE, CALLS, CONTACTS, HELP, RINGING, open_settings  # noqa: F401

BASE = os.getenv("BASE_URL", "http://localhost:8080")
DD = os.getenv("DIALDECK_CONTAINER", "dialdeck-demo-dialdeck-1")
PBX = os.getenv("PBX_CONTAINER", "dialdeck-demo-pbx-1")
OUT = Path(__file__).parent / "out"
OUT.mkdir(exist_ok=True)
ADMIN_PW = "admin-pass-1"  # the demo admin's password after the first-run change (see login())
PHONE = {"width": 390, "height": 844}  # iPhone 14-ish
results: list[tuple[str, bool, str]] = []

# ---- sharding -------------------------------------------------------------------------------------------------------
# E2E_SHARD="i/n" runs only the sections assigned to shard i of n (1-based). The setup that creates alice and bob always
# runs. Without E2E_SHARD everything runs, in the original order. SHARDS_BALANCED is the shard count ASSIGN was balanced
# for (by the per-section "TIME" lines printed at the end of every run); with another count the assignment is folded
# modulo n. Sections not listed in ASSIGN (a new module) land on a stable-hash shard automatically.
SHARD = os.getenv("E2E_SHARD", "")
SHARD_I, SHARD_N = (int(x) for x in SHARD.split("/")) if SHARD else (1, 1)
SHARDS_BALANCED = 4
ASSIGN = {
    # shard 1 (~170 s): the long attended-transfer / merge module plus the fixtures modules
    "e2e_calls2": 1, "e2e_carddav": 1, "e2e_ldap": 1, "e2e_lines": 1, "e2e_devices": 1, "inline_screens": 1,
    # shard 2 (~170 s): video (CPU heavy: its own shard keeps the runner free for it) and network
    "e2e_video": 2, "e2e_lateoffer": 2, "e2e_network": 2, "e2e_ring": 2, "e2e_ux": 2, "e2e_search": 2, "e2e_audio": 2,
    # shard 3 (~160 s): call policy and PWA
    "e2e_pwa": 3, "e2e_rotation": 3, "e2e_screening": 3, "e2e_policy": 3, "e2e_dialing": 3, "e2e_incall": 3, "e2e_features": 2, "inline_call": 3, "e2e_contacts": 3, "e2e_contacts2": 3, "e2e_recents2": 3, "e2e_about": 3, "e2e_remember": 3, "e2e_motion": 3, "e2e_account": 1, "e2e_shares": 1, "e2e_admin2": 2, "e2e_modes": 2, "e2e_acctmenu": 4, "e2e_passkeys": 3,
    # shard 4 (~165 s): the rest; e2e_i18n is last because it switches bob's locale and back
    "e2e_calls": 4, "e2e_directory": 4, "inline_tail": 4, "e2e_logs": 4, "e2e_provision": 4,
    "e2e_dialer": 4, "e2e_incoming": 4, "e2e_alertinfo": 4, "e2e_intercom": 4, "e2e_i18n": 4, "e2e_keyboard": 4, "e2e_appearance": 4, "e2e_onboarding": 4, "e2e_diag2": 2,
}
timings: list[tuple[str, float]] = []
_cur: tuple[str, float] | None = None


ONLY = {x for x in os.getenv("E2E_ONLY", "").split(",") if x}  # e.g. E2E_ONLY=e2e_video: setup + these sections only


def mine(name: str) -> bool:
    """True when this section belongs to the current shard (always True without E2E_SHARD)."""
    if ONLY:
        return name in ONLY
    if SHARD_N == 1:
        return True
    if name in ASSIGN:
        return (ASSIGN[name] - 1) % SHARD_N + 1 == SHARD_I
    import zlib

    return zlib.crc32(name.encode()) % SHARD_N + 1 == SHARD_I


def begin(name: str | None) -> bool:
    """Close the timing of the previous section, then start `name`. Returns mine(name); use as `if begin("x"):`."""
    global _cur
    if _cur:
        timings.append((_cur[0], time.time() - _cur[1]))
        print(f"TIME  {_cur[0]}  {timings[-1][1]:.0f}s", flush=True)
        _cur = None
    if name is None or not mine(name):
        return False
    _cur = (name, time.time())
    return True


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'}  {name}  {detail}", flush=True)


def sh(container: str, cmd: str) -> str:
    return subprocess.run(["docker", "exec", container, "sh", "-c", cmd], capture_output=True, text=True).stdout


def ast(cmd: str) -> str:
    return sh(DD, f"ast -rx '{cmd}'")


def pbx(cmd: str) -> str:
    return sh(PBX, f"asterisk -rx '{cmd}'")


def shot(page: Page, name: str) -> None:
    page.screenshot(path=str(OUT / f"{name}.png"))


_page_no = 0


def new_page(browser: Browser, mobile: bool = True) -> Page:
    ctx = browser.new_context(
        viewport=PHONE if mobile else {"width": 1280, "height": 800},
        device_scale_factor=2 if mobile else 1,
        is_mobile=mobile,
        has_touch=mobile,
        permissions=["microphone"],
        color_scheme="dark",
    )
    page = ctx.new_page()
    global _page_no
    _page_no += 1
    log = open(OUT / f"console-{_page_no}.log", "w")
    page.on("pageerror", lambda e: print("  [page error]", e))
    page.on("console", lambda m: (log.write(f"{time.strftime('%H:%M:%S')} {m.type}: {m.text}\n"), log.flush()))
    return page


def login(page: Page, user: str, pw: str, new_pw: str | None = None, use_hint: bool = False) -> None:
    page.goto(BASE)
    if use_hint:
        # A generated first-run password shows a pointer to the container log; with ADMIN_PASSWORD set there is none.
        try:
            expect(page.get_by_text("First run", exact=False)).to_be_visible(timeout=3000)
        except AssertionError:
            pass
        shot(page, "01-login-first-run")
    page.get_by_label("Username").fill(user)
    page.get_by_label("Password").fill(pw)
    # Wait for the sign-in to finish: callers often call the API right away, and the login page's passkey autofill
    # (conditional WebAuthn) can delay the form submit, so returning straight after the click raced the cookie.
    try:
        with page.expect_response(lambda r: r.url.endswith("/api/auth/login") and r.request.method == "POST", timeout=15000):
            page.get_by_role("button", name="Sign in", exact=True).click()
        expect(page.get_by_label("Username")).to_be_hidden(timeout=15000)
    except Exception:  # noqa: BLE001  (a wrong password stays on the form: callers check what they expect)
        pass
    if not new_pw:
        return
    forced = page.get_by_text("Choose your own password")
    try:
        expect(forced).to_be_visible(timeout=8000)
    except AssertionError:
        forced = None
    if forced is not None:
        page.get_by_label("Current password").fill(pw)
        page.get_by_label("New password", exact=True).fill(new_pw)
        page.get_by_label("Confirm new password").fill(new_pw)
        page.get_by_role("button", name="Change password").click()
        return
    # No forced change (ADMIN_PASSWORD was set): change it anyway so later steps can sign in with new_pw.
    st = page.evaluate(
        """async ([cur, nw]) => (await fetch('api/auth/change-password', {method: 'POST',
             headers: {'Content-Type': 'application/json'},
             body: JSON.stringify({current_password: cur, new_password: nw})})).status""",
        [pw, new_pw],
    )
    if st not in (200, 204):
        raise AssertionError(f"change-password -> {st}")



def confirm_admin(page: Page, pw: str = "admin-pass-1") -> None:
    """The admin password prompt (components/Reauth.tsx) that guards user creation, role changes and invites."""
    dlg = page.get_by_role("dialog", name="Confirm with your password")
    expect(dlg).to_be_visible(timeout=15000)
    dlg.get_by_label("Your password").fill(pw)
    dlg.get_by_role("button", name="Confirm").click()
    expect(dlg).to_be_hidden(timeout=15000)


def wait_ready(page: Page, timeout: float = 30) -> bool:
    try:
        expect(page.get_by_text("Ready", exact=True)).to_be_visible(timeout=timeout * 1000)
        return True
    except AssertionError:
        return False


def stats(page: Page) -> dict:
    return page.evaluate("window.dialdeck.stats()") or {}


def wait_until(fn, timeout: float = 25, interval: float = 0.5):
    """Poll fn() until it returns something truthy or the deadline passes; returns the last value."""
    deadline = time.time() + timeout
    v = fn()
    while not v and time.time() < deadline:
        time.sleep(interval)
        v = fn()
    return v


def wait_media(page: Page, seconds: float = 4, minimum: int = 5000, timeout: float = 25, sent_min: int = 0) -> dict:
    """Stats once inbound audio has really started (>= minimum bytes), polling instead of sleeping a fixed time.
    `seconds` is kept for the callers' sake; a short settle is enough because we poll."""
    time.sleep(min(seconds, 1.0))
    ok = lambda s: s.get("bytesReceived", 0) > minimum and s.get("bytesSent", 0) > sent_min
    return wait_until(lambda: (lambda s: s if ok(s) else None)(stats(page)), timeout) or stats(page)


def grows(page: Page, secs: float = 3, timeout: float = 30, key: str = "bytesReceived", call_id: str | None = None, delta: int = 0) -> tuple[int, int]:
    """(before, after) of a stats counter: waits at least `secs`, then keeps sampling until it has grown or `timeout`.
    ICE/DTLS, re-INVITEs after a transfer/resume and the 2-vCPU CI runners are all slow, so never trust a fixed sleep."""
    arg = f'"{call_id}"' if call_id else ""
    get = lambda: (page.evaluate(f"window.dialdeck.stats({arg})") or {}).get(key, 0)
    a = get()
    time.sleep(secs)
    b = get()
    deadline = time.time() + max(0.0, timeout - secs)
    while b <= a + delta and time.time() < deadline:
        time.sleep(1)
        b = get()
    return a, b


def api(page: Page, method: str, path: str, body: dict | None = None):
    """Same-origin API call from the logged-in browser. Returns (status, json-or-None).
    Admin routes that mint or take over access (create user, role/password change, invites) want the admin's own
    password in the body: it is added here for the routes that read it (a non-admin caller just gets its 403/404)."""
    if isinstance(body, dict) and "admin_password" not in body and re.fullmatch(
        r"/api/users|/api/users/\d+|/api/provision/invite", path.split("?")[0]
    ) and method in ("POST", "PATCH"):
        body = {**body, "admin_password": ADMIN_PW}
    return page.evaluate(
        """async ([m, p, b]) => {
            const r = await fetch(p, {method: m, credentials: 'same-origin',
                headers: b ? {'Content-Type': 'application/json'} : undefined, body: b ? JSON.stringify(b) : undefined});
            let j = null; try { j = await r.json(); } catch (e) {}
            return [r.status, j];
        }""",
        [method, path, body],
    )


def call_and_check_echo(page: Page, number: str, name: str) -> None:
    page.get_by_label("Number").fill(number)
    page.get_by_role("button", name="Call", exact=True).click()
    try:
        # I1: "+1600" (a short NANP number that dial rules turn into 600) gets the sanity sheet first.
        page.wait_for_timeout(600)
        if page.get_by_role("button", name="Call anyway").count():
            page.get_by_role("button", name="Call anyway").click()
        expect(page.get_by_role("button", name="Hang up")).to_be_visible(timeout=15000)
        s = wait_media(page, 3)
        check(name, s.get("bytesReceived", 0) > 0, f"recv={s.get('bytesReceived')}B")
        page.get_by_role("button", name="Hang up").click()
        expect(page.get_by_label("Number")).to_be_visible(timeout=15000)
    except AssertionError as e:
        check(name, False, str(e).splitlines()[0])


def main() -> int:
    globals()["_cur"] = ("core", time.time())  # setup that every shard runs: first run, alice, bob, settings, ringtones
    with sync_playwright() as p:
        # A continuous tone as the fake microphone (Chromium's default is a short beep once a second, too sparse for the
        # D3 level-meter / muted-reminder checks, which need ~1.5 s of sustained "speech").
        import math
        import struct
        import tempfile
        import wave

        tone = os.path.join(tempfile.gettempdir(), "dialdeck-e2e-tone.wav")
        with wave.open(tone, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(48000)
            w.writeframes(b"".join(struct.pack("<h", int(9000 * math.sin(2 * math.pi * 440 * i / 48000))) for i in range(48000)))
        browser = p.chromium.launch(
            args=[
                "--use-fake-ui-for-media-stream",
                f"--use-fake-device-for-media-stream=fps={os.getenv('E2E_CAMERA_FPS', '30')}",
                f"--use-file-for-fake-audio-capture={tone}",
                "--autoplay-policy=no-user-gesture-required",
            ]
        )

        # ---- 1. admin first run on a phone ---------------------------------------------------
        alice = new_page(browser)
        login(alice, "admin", "admin", new_pw="admin-pass-1", use_hint=True)
        expect(alice.get_by_text("Add your SIP account")).to_be_visible()
        check("first-run login + forced password change", True)
        shot(alice, "02-empty-phone")
        alice.get_by_role("button", name="Accounts", exact=True).click()
        shot(alice, "03-accounts-empty")
        alice.get_by_role("button", name="Add", exact=True).click()
        alice.get_by_placeholder("Office").fill("Demo PBX")
        alice.get_by_placeholder("pbx.example.com").fill("pbx")
        alice.get_by_placeholder("1001").fill("1001")
        alice.locator("input[type=password]").fill("demo-1001")
        alice.get_by_placeholder("Alice Smith").fill("Alice")
        shot(alice, "04-add-account")
        alice.get_by_role("button", name="Save").click()

        check("browser leg + PBX leg registered (alice/1001)", wait_ready(alice))
        time.sleep(1)
        shot(alice, "05-accounts")
        regs = ast("pjsip show registrations")
        check("Asterisk registered upstream to PBX", "Registered" in regs, regs.strip().splitlines()[-3].strip())

        # ---- 2. echo test: outbound call with two-way audio ----------------------------------------
        alice.get_by_role("button", name="Phone", exact=True).click()
        try:
            expect(alice.get_by_label("Getting started")).to_be_visible(timeout=15000)
            check("first-run checklist visible on the phone page", True)
            alice.get_by_role("button", name="Hide checklist").click()
            expect(alice.get_by_label("Getting started")).not_to_be_visible(timeout=15000)
        except AssertionError as e:
            check("first-run checklist visible on the phone page", False, str(e).splitlines()[0])
        try:
            alice.get_by_role("button", name="Audio devices", exact=True).click()
            sheet = alice.get_by_role("dialog", name="Audio devices")
            expect(sheet.get_by_role("radiogroup", name="Microphone")).to_be_visible(timeout=10000)
            check("Phone screen: Audio devices sheet opens before dialling", True)
            alice.keyboard.press("Escape")
            expect(sheet).not_to_be_visible(timeout=10000)
        except AssertionError as e:
            check("Phone screen: Audio devices sheet opens before dialling", False, str(e).splitlines()[0])
        alice.get_by_label("Number").fill("600")
        shot(alice, "06-dialer")
        alice.get_by_role("button", name="Call", exact=True).click()
        expect(alice.get_by_role("button", name="Hang up")).to_be_visible()
        s = wait_media(alice, sent_min=5000)
        shot(alice, "07-in-call")
        check(
            "echo call: audio sent and echoed back",
            s.get("bytesSent", 0) > 5000 and s.get("bytesReceived", 0) > 5000,
            f"sent={s.get('bytesSent')}B recv={s.get('bytesReceived')}B browser codec={s.get('codec')}",
        )
        chans = ast("core show channels concise")
        names = [l.split("!")[0] for l in chans.splitlines()]
        web = next((n for n in names if n.startswith("PJSIP/p1-web-")), "")
        up = next((n for n in names if n.startswith("PJSIP/p1-up-")), "")
        wf = ast(f"core show channel {web}")
        uf = ast(f"core show channel {up}")
        native = lambda t: (re.search(r"NativeFormats: \(?([^)\n]+)", t) or [None, "?"])[1].strip()
        check(
            "codecs: browser leg Opus, PBX leg G.711 (Asterisk transcodes)",
            "opus" in native(wf) and "ulaw" in native(uf),
            f"browser leg={native(wf)}  PBX leg={native(uf)}",
        )
        (OUT / "codecs.txt").write_text(f"{chans}\n--- browser leg\n{wf}\n--- PBX leg\n{uf}\n")

        # #75: switch the microphone mid-call from the in-call Audio sheet; the call keeps sending (replaceTrack, no re-INVITE)
        try:
            alice.get_by_role("button", name="Audio", exact=True).click()
            sheet = alice.get_by_role("dialog", name="Audio devices")
            expect(sheet).to_be_visible(timeout=10000)
            mics = sheet.get_by_role("radiogroup", name="Microphone").get_by_role("radio")
            n = wait_until(lambda: (lambda c: c if c >= 2 else None)(mics.count()), 10) or mics.count()  # devices load async
            mics.nth(n - 1).click()
            expect(mics.nth(n - 1)).to_have_attribute("aria-checked", "true")
            chosen = alice.evaluate("localStorage.getItem('dialdeck.dev.mic') || ''")
            live = lambda: alice.evaluate(
                "window.dialdeck.getPeerConnection()?.getSenders().find(s => s.track?.kind === 'audio')?.track?.getSettings().deviceId || ''"
            )
            used = wait_until(lambda: (lambda d: d if d == chosen else None)(live()), 15) or live()
            a, b = grows(alice, key="bytesSent", delta=2000)
            check(
                "in-call Audio sheet: switch microphone mid-call, audio keeps flowing",
                n >= 2 and bool(chosen) and used == chosen and b > a + 2000,
                f"{n} choices, chosen={chosen[:8]} live={used[:8]} sent {a}->{b}",
            )
            mics.first.click()  # back to the system default for the rest of the run
            expect(mics.first).to_have_attribute("aria-checked", "true")
            sheet.get_by_role("button", name="Close").click()
            expect(sheet).not_to_be_visible(timeout=10000)
        except AssertionError as e:
            check("in-call Audio sheet: switch microphone mid-call, audio keeps flowing", False, " | ".join(l.strip() for l in str(e).splitlines() if l.strip())[:600])

        # mute + hold on the live call
        alice.get_by_role("button", name="Mute").click()
        expect(alice.get_by_role("button", name="Unmute")).to_be_visible()
        alice.get_by_role("button", name="Unmute").click()
        alice.get_by_role("button", name="Hold").click()
        try:
            expect(alice.get_by_text("On hold")).to_be_visible(timeout=15000)
            shot(alice, "08-on-hold")
            alice.get_by_role("button", name="Resume").click()
            expect(alice.get_by_text("On hold")).not_to_be_visible(timeout=15000)
            check("hold / resume (re-INVITE)", True)
        except AssertionError as e:
            check("hold / resume (re-INVITE)", False, str(e).splitlines()[0])

        # navigate away and back mid-call: call must survive
        alice.get_by_role("button", name=re.compile(r"(^|\s)Recents$")).click()
        expect(alice.get_by_text("Call in progress")).to_be_visible()
        before, after = grows(alice, 2)
        check("call survives page navigation", after > before, f"{before}→{after}B")
        alice.get_by_text("Call in progress").click()
        alice.get_by_role("button", name="Hang up").click()
        expect(alice.get_by_label("Number")).to_be_visible(timeout=15000)

        # redial: call button on an empty number brings back the last one (like iPhone)
        alice.get_by_label("Number").fill("")
        alice.get_by_role("button", name="Call", exact=True).click()
        check("call button on empty number recalls last number", alice.get_by_label("Number").input_value() == "600")

        # favorites: star a typed number, then call it from the strip on the phone screen
        alice.get_by_label("Number").fill("600")
        alice.get_by_role("button", name="Add to favorites").click()
        alice.get_by_role("dialog", name="Add to favorites").get_by_label("Name").fill("Echo test")
        alice.get_by_role("button", name="Save", exact=True).click()
        expect(alice.get_by_role("button", name="Call Echo test")).to_be_visible(timeout=15000)
        alice.get_by_label("Number").fill("")
        shot(alice, "06b-favorites-strip")
        alice.get_by_role("button", name="Call Echo test").click()
        try:
            expect(alice.get_by_role("button", name="Hang up")).to_be_visible(timeout=15000)
            check("favorite shown on phone screen and calls on tap", wait_media(alice, 2).get("bytesReceived", 0) > 0)
            alice.get_by_role("button", name="Hang up").click()
            expect(alice.get_by_label("Number")).to_be_visible(timeout=15000)
        except AssertionError as e:
            check("favorite shown on phone screen and calls on tap", False, str(e).splitlines()[0])

        # DialDeck's own echo test (*7979) is answered by its Asterisk, not the PBX
        call_and_check_echo(alice, "*7979", "echo test code *7979 echoes audio (local Asterisk)")

        # dial rules: drop country code "1", so +1600 reaches the PBX as 600 (echo test)
        st, _j = api(alice, "PUT", "/api/profiles/1/settings", {"voicemail_number": "", "dial_rules": {"plus_replacement": "", "strip_country_code": "1", "outside_line_prefix": "", "min_length_for_prefix": 7}})
        time.sleep(3)
        if st == 200:
            call_and_check_echo(alice, "+1600", "dial rules: +1600 is dialed as 600 and echoes")
        else:
            check("dial rules: +1600 is dialed as 600 and echoes", False, f"PUT settings → {st}")
        st, _j = api(alice, "PUT", "/api/profiles/1/settings", {"voicemail_number": "", "dial_rules": {"plus_replacement": "", "strip_country_code": "", "outside_line_prefix": "", "min_length_for_prefix": 7}})
        check("dial rules cleared", st == 200, f"→ {st}")
        time.sleep(2)

        # favorites order via API
        st, fav2 = api(alice, "POST", "/api/favorites", {"name": "Second", "number": "601"})
        _s, favs = api(alice, "GET", "/api/favorites")
        ids = [x["id"] for x in favs]
        st2, _j = api(alice, "PUT", "/api/favorites/order", {"ids": list(reversed(ids))})
        _s, after = api(alice, "GET", "/api/favorites")
        check("favorites reorder persists", st in (200, 201) and len(ids) >= 2 and [x["id"] for x in after] == list(reversed(ids)), f"{ids} → {[x['id'] for x in after]}")
        api(alice, "DELETE", f"/api/favorites/{fav2['id']}") if st in (200, 201) and fav2 else None

        # setup checks (admin only): EXTERNAL_IP is empty in the e2e stack
        st, chk = api(alice, "GET", "/api/system/checks")
        ext = next((c for c in chk if "external_ip" in c.get("id", "").lower()), None) if isinstance(chk, list) else None
        check("system checks report EXTERNAL_IP", st == 200 and ext is not None and ext["level"] == "warn", f"{ext['level'] if ext else chk}")

        # field-test style diagnostics code
        alice.get_by_label("Number").fill("*3001#12345#*")
        alice.get_by_role("button", name="Call", exact=True).click()
        try:
            expect(alice.get_by_role("heading", name="Diagnostics")).to_be_visible(timeout=15000)
            time.sleep(1.5)
            shot(alice, "08b-diagnostics")
            check("*3001#12345#* opens diagnostics", "registered" in alice.inner_text("body"))
        except AssertionError as e:
            check("*3001#12345#* opens diagnostics", False, str(e).splitlines()[0])
        alice.get_by_role("button", name="Back").click()
        alice.get_by_role("button", name="Connection status and diagnostics").click()
        try:
            expect(alice.get_by_role("heading", name="Diagnostics")).to_be_visible(timeout=15000)
            check("status badge opens diagnostics", True)
        except AssertionError as e:
            check("status badge opens diagnostics", False, str(e).splitlines()[0])
        alice.get_by_role("button", name="Back").click()
        alice.get_by_label("Number").fill("")

        # ---- 3. DTMF to the PBX's IVR ----------------------------------------------------------
        alice.get_by_label("Number").fill("602")
        alice.get_by_role("button", name="Call", exact=True).click()
        expect(alice.get_by_role("button", name="Keypad")).to_be_enabled(timeout=15000)
        time.sleep(1)
        alice.get_by_role("button", name="Keypad").click()
        for d in "4242#":
            # accessible names are "4 GHI", "2 ABC", "pound"
            key = alice.get_by_role("button", name="pound" if d == "#" else re.compile(rf"^{d}( |$)"))
            key.dispatch_event("pointerdown")
            key.dispatch_event("pointerup")
            time.sleep(0.4)
        shot(alice, "09-dtmf")
        def heard() -> list[str]:
            logs = subprocess.run(["docker", "logs", "--since", "60s", PBX], capture_output=True, text=True)
            return re.findall(r"DTMF received: (\S*)", logs.stdout + logs.stderr)

        got = wait_until(lambda: "4242" in heard() and heard(), 20, 1) or heard()
        check("DTMF reaches the PBX (RFC 4733)", "4242" in got, f"PBX heard: {got[-1] if got else 'nothing'}")
        try:  # 602 hangs up by itself once it has read the digits, so the button may already be disabled (call ending)
            alice.get_by_role("button", name="Hang up").click(timeout=3000)
        except Exception:  # noqa: BLE001
            pass
        expect(alice.get_by_label("Number")).to_be_visible(timeout=30000)

        # ---- 4. admin adds a second user ----------------------------------------------------------
        open_settings(alice, ADMIN)
        alice.get_by_role("button", name="Users").click()
        alice.get_by_role("button", name="Add", exact=True).click()
        alice.get_by_placeholder("Username", exact=True).fill("bob")
        alice.get_by_placeholder("Password").fill("bob-temp-1")
        alice.get_by_role("button", name="Create user").click()
        confirm_admin(alice)
        expect(alice.get_by_role("list").get_by_text("bob", exact=True)).to_be_visible()
        shot(alice, "10-users")
        check("admin creates user", True)

        # admin sets up bob's SIP account for him
        alice.locator("li", has_text="bob").get_by_role("button", name="SIP accounts").click()
        alice.get_by_role("button", name="Add", exact=True).click()
        alice.get_by_placeholder("Office").fill("Work")
        alice.get_by_placeholder("pbx.example.com").fill("pbx")
        alice.get_by_placeholder("1001").fill("1002")
        alice.locator("input[type=password]").fill("demo-1002")
        alice.get_by_placeholder("Alice Smith").fill("Bob")
        alice.get_by_role("button", name="Save").click()
        expect(alice.get_by_text("1002@pbx")).to_be_visible()
        shot(alice, "10b-user-sip-accounts")
        check("admin adds a SIP account for another user", True)
        alice.get_by_role("button", name="Back").click()

        # ---- 4b. admin settings (A1) ---------------------------------------------------------------
        try:
            open_settings(alice, ADMIN)
            alice.get_by_role("button", name="Server settings").click()
            sess = alice.get_by_label("Session length (hours)", exact=True)
            expect(sess).to_be_visible(timeout=15000)
            # exact: the field's "Help: …" tip button shares its text
            check("settings: Public / LAN IP for media is editable (not env-locked)", alice.get_by_label("Public / LAN IP for media", exact=True).is_enabled())
            sess.fill("24")
            alice.get_by_role("button", name="Save settings").click()
            expect(alice.get_by_text("Saved 1 change")).to_be_visible(timeout=15000)
            alice.reload()
            wait_ready(alice)
            check("settings: Session length persisted after reload", alice.get_by_label("Session length (hours)", exact=True).input_value() == "24")
            alice.get_by_label("Session length (hours)", exact=True).fill("168")
            alice.get_by_role("button", name="Save settings").click()
            expect(alice.get_by_text("Saved 1 change")).to_be_visible(timeout=15000)
            alice.get_by_role("button", name="Phone", exact=True).click()
        except AssertionError as e:
            check("admin server settings", False, str(e).splitlines()[0])

        # ---- 5. bob, in a separate browser, at the same time -----------------------------------------
        bob = new_page(browser)
        login(bob, "bob", "bob-temp-1")  # no forced password change by default
        check("bob signs in without forced change; phone ready with admin-made account", wait_ready(bob))

        # bob can't see alice's account
        r = bob.evaluate("fetch('/api/profiles/1').then(r => r.status)")
        check("bob cannot read alice's account (API)", r == 404, f"GET /api/profiles/1 → {r}")

        # ---- 5b. ringtones (A3): bob picks Marimba, uploads and deletes a custom one ----------------
        try:
            open_settings(bob, RINGING)
            group = bob.get_by_role("radiogroup", name="Ringtone")
            group.get_by_role("radio", name="Marimba").check()
            bob.reload()
            wait_ready(bob)
            open_settings(bob, RINGING)
            check("ringtone: Marimba choice survives reload", bob.get_by_role("radiogroup", name="Ringtone").get_by_role("radio", name="Marimba").is_checked())
            bob.get_by_label("Upload ringtone").set_input_files(files=[{"name": "tiny.mp3", "mimeType": "audio/mpeg", "buffer": b"ID3\x03\x00\x00\x00\x00\x00\x00" + b"\x00" * 512}])
            dele = bob.get_by_role("button", name=re.compile("Delete ringtone"))
            expect(dele).to_have_count(1, timeout=15000)
            check("ringtone: custom upload listed", True)
            dele.click()
            expect(bob.get_by_role("button", name=re.compile("Delete ringtone"))).to_have_count(0, timeout=15000)
            check("ringtone: custom ringtone deleted", True)
            bob.get_by_role("radiogroup", name="Ringtone").get_by_role("radio", name="Marimba").check()  # uploading selected the custom one; deleting reset it
            bob.get_by_role("button", name="Phone", exact=True).click()
        except AssertionError as e:
            check("ringtones", False, str(e).splitlines()[0])

        if begin("e2e_contacts"):
            import e2e_contacts

            e2e_contacts.checks(browser, alice, bob, sys.modules[__name__])

        if begin("e2e_contacts2"):
            import e2e_contacts2

            e2e_contacts2.checks(browser, alice, bob, sys.modules[__name__])

        if begin("e2e_screening"):
            import e2e_screening

            e2e_screening.checks(browser, alice, bob, sys.modules[__name__])

        if begin("inline_call"):
            # ---- 6. alice calls bob: browser → DialDeck → PBX → DialDeck → browser ---------------------------
            alice.get_by_role("button", name="Phone", exact=True).click()
            alice.get_by_label("Number").fill("1002")
            alice.get_by_role("button", name="Call", exact=True).click()
            try:
                expect(bob.get_by_role("dialog", name="Incoming call")).to_be_visible(timeout=15000)
                time.sleep(0.5)
                shot(bob, "11-incoming")
                shot(alice, "12-ringing")
                caller = bob.get_by_role("dialog").inner_text()
                check("bob sees incoming call with caller ID", "Alice" in caller, caller.replace("\n", " | "))
                rt = bob.evaluate("window.dialdeck.ringtone()")
                check("ring uses bob's chosen ringtone", rt == "builtin:marimba", str(rt))
                bob.get_by_role("button", name="Answer").click()
                sa, sb = wait_media(alice), stats(bob)
                shot(bob, "13-bob-in-call")
                check(
                    "alice ↔ bob two-way audio",
                    sa.get("bytesReceived", 0) > 5000 and sb.get("bytesReceived", 0) > 5000,
                    f"alice recv={sa.get('bytesReceived')}B bob recv={sb.get('bytesReceived')}B",
                )
                # blind transfer: bob sends alice to the echo test; alice's audio keeps flowing, bob is free
                bob.get_by_role("button", name="Transfer").click()
                bob.get_by_placeholder("Number or extension").fill("600")
                bob.get_by_role("button", name="Transfer now", exact=True).click()
                try:
                    expect(bob.get_by_label("Number")).to_be_visible(timeout=15000)
                    before, after = grows(alice, 3)
                    chans = ast("core show channels concise")
                    check("blind transfer: transferee reconnected, transferor freed", after > before and "p1-" in chans, f"alice recv {before}→{after}B")
                except AssertionError as e:
                    check("blind transfer", False, str(e).splitlines()[0])
                alice.get_by_role("button", name="Hang up").click()
                expect(alice.get_by_label("Number")).to_be_visible(timeout=15000)
                check("hang-up ends the call", True)
            except AssertionError as e:
                check("alice → bob call", False, str(e).splitlines()[0])
                print(ast("pjsip show contacts"))
                print("bob reg:", bob.evaluate("window.dialdeck && JSON.stringify(Object.fromEntries(Object.entries({reg: document.querySelector('header')?.innerText})))"))

        if begin("e2e_video"):
            import e2e_video

            e2e_video.video_checks(browser, alice, bob, sys.modules[__name__])

        if begin("e2e_lateoffer"):
            import e2e_lateoffer

            e2e_lateoffer.checks(browser, alice, bob, sys.modules[__name__])

        if begin("e2e_directory"):
            import e2e_directory

            e2e_directory.checks(browser, alice, bob, sys.modules[__name__])

        if not os.getenv("FIXTURES_CONTAINER"):  # the compose `fixtures` profile (CardDAV + LDAP) is up
            print("SKIP e2e_carddav / e2e_ldap: set FIXTURES_CONTAINER (see tools/docker-compose.fixtures.yml)")
        else:
            if begin("e2e_carddav"):
                import e2e_carddav

                e2e_carddav.checks(browser, alice, bob, sys.modules[__name__])
            if begin("e2e_ldap"):
                import e2e_ldap

                e2e_ldap.checks(browser, alice, bob, sys.modules[__name__])

        if begin("e2e_calls"):
            import e2e_calls

            e2e_calls.checks(browser, alice, bob, sys.modules[__name__])

        if begin("e2e_calls2"):
            import e2e_calls2

            e2e_calls2.checks(browser, alice, bob, sys.modules[__name__])

        if begin("e2e_lines"):
            import e2e_lines

            e2e_lines.checks(browser, alice, bob, sys.modules[__name__])

        if begin("e2e_logs"):
            import e2e_logs

            e2e_logs.checks(browser, alice, bob, sys.modules[__name__])

        if begin("e2e_ux"):
            import e2e_ux

            e2e_ux.checks(browser, alice, bob, sys.modules[__name__])

        if begin("e2e_search"):
            import e2e_search

            e2e_search.checks(browser, alice, bob, sys.modules[__name__])

        if begin("e2e_audio"):
            import e2e_audio

            e2e_audio.checks(browser, alice, bob, sys.modules[__name__])
            e2e_audio.checks_k2(browser, alice, bob, sys.modules[__name__])

        if begin("e2e_network"):
            import e2e_network

            e2e_network.checks(browser, alice, bob, sys.modules[__name__])

        if begin("e2e_pwa"):
            import e2e_pwa

            e2e_pwa.checks(browser, alice, bob, sys.modules[__name__])

        if begin("inline_tail"):
            # ---- 6b. same account on a second device: both ring, either can answer --------------------
            alice2 = new_page(browser)
            login(alice2, "admin", "admin-pass-1")
            check("same account signed in on a second device", wait_ready(alice2))
            # renaming the account on device 1 must not knock device 2 offline
            alice.get_by_role("button", name="Accounts", exact=True).click()
            alice.get_by_role("button", name="Edit").click()
            alice.locator("form input").first.fill("Demo PBX (renamed)")
            alice.locator("form").get_by_role("button", name="Save").click()  # the dial-rules editor has its own Save
            time.sleep(2)
            bob.get_by_label("Number").fill("1001")
            bob.get_by_role("button", name="Call", exact=True).click()
            try:
                expect(alice.get_by_role("dialog", name="Incoming call")).to_be_visible(timeout=15000)
                expect(alice2.get_by_role("dialog", name="Incoming call")).to_be_visible(timeout=15000)
                check("incoming call rings both devices on the account", True)
                alice2.get_by_role("button", name="Answer").click()
                expect(alice.get_by_role("dialog", name="Incoming call")).not_to_be_visible(timeout=15000)
                s2 = wait_media(alice2, 3)
                check("answer on device 2 stops ringing on device 1 + audio", s2.get("bytesReceived", 0) > 5000, f"recv={s2.get('bytesReceived')}B")
                alice2.get_by_role("button", name="Hang up").click()
                expect(bob.get_by_label("Number")).to_be_visible(timeout=15000)
            except AssertionError as e:
                check("multi-device ringing", False, str(e).splitlines()[0])
            alice2.context.close()
            alice.get_by_role("button", name="Phone", exact=True).click()

            # ---- 6c. callee offline: the call keeps ringing until their phone comes online --------
            bob.context.close()
            # wait until Asterisk has dropped bob's browser contact: a call placed while it lingers is dialled into a
            # dead socket and fails at once instead of waiting for a push
            wait_until(lambda: "p2-web/" not in subprocess.run(["docker", "exec", DD, "ast", "-rx", "pjsip show contacts"], capture_output=True, text=True).stdout, timeout=20, interval=0.5)
            alice.get_by_label("Number").fill("1002")
            alice.get_by_role("button", name="Call", exact=True).click()
            time.sleep(4)  # bob is "asleep"; Asterisk holds the call and announces it (push)
            bob = new_page(browser)
            login(bob, "bob", "bob-temp-1")
            try:
                expect(bob.get_by_role("dialog", name="Incoming call")).to_be_visible(timeout=40000)
                check("call to an offline user rings once their device comes online", True)
                bob.get_by_role("button", name="Answer").click()
                time.sleep(2)
                bob.get_by_role("button", name="Hang up").click()
            except AssertionError as e:
                check("call to an offline user rings once their device comes online", False, str(e).splitlines()[0])
            logs = subprocess.run(["docker", "logs", "--since", "180s", DD], capture_output=True, text=True)
            check("app notified of the offline call (push hook)", "while offline: pushed to" in logs.stdout + logs.stderr)
            expect(alice.get_by_label("Number")).to_be_visible(timeout=15000)

            # ---- 7. inbound call from the PBX side (e.g. someone calling the extension) ---------------------
            pbx("channel originate PJSIP/1001 application Milliwatt")
            try:
                expect(alice.get_by_role("dialog", name="Incoming call")).to_be_visible(timeout=15000)
                alice.get_by_role("button", name="Answer").click()
                s = wait_media(alice, 3)
                check("inbound call from PBX rings browser + audio", s.get("bytesReceived", 0) > 5000, f"recv={s.get('bytesReceived')}B")
                alice.get_by_role("button", name="Hang up").click()
            except AssertionError as e:
                check("inbound call from PBX", False, str(e).splitlines()[0])

            # ---- 7b. server-side call history ----------------------------------------------------------
            hist = alice.evaluate("fetch('/api/history').then(r => r.json())")
            dirs = {(h.get("direction"), h.get("disposition")) for h in hist} if isinstance(hist, list) else set()
            check("server-side call history recorded", ("out", "answered") in dirs and any(d[0] == "in" for d in dirs), f"{len(hist) if isinstance(hist, list) else hist} rows: {sorted(dirs, key=str)}")
            bob_hist = bob.evaluate("fetch('/api/history').then(r => r.json())")
            check("history is per user", isinstance(bob_hist, list) and all(h.get("id") not in {x.get("id") for x in hist} for h in bob_hist))

            # ---- 7c. tabs are in the URL: reload keeps the page, back button goes back ----------------
            alice.get_by_role("button", name="Phone", exact=True).click()
            # Wait for each page: a click during the 0.16 s view transition of the previous one lands on the
            # transition overlay and is lost (the reload would then stay on #phone).
            expect(alice.get_by_label("Number", exact=True)).to_be_visible(timeout=15000)
            alice.get_by_role("button", name=re.compile(r"(^|\s)Recents$")).click()
            expect(alice.get_by_role("tab", name="Favorites", exact=True)).to_be_visible(timeout=15000)
            alice.reload()
            try:
                # Exact: a plain "Favorites" also matches every row's "Add to favorites" star once history loads.
                expect(alice.get_by_role("tab", name="Favorites", exact=True)).to_be_visible(timeout=60000)  # full reload: slow on CI
                ok_reload = alice.url.endswith("#recents")
                alice.go_back()
                expect(alice.get_by_label("Number")).to_be_visible(timeout=30000)
                check("tab in URL: reload stays, back returns", ok_reload, alice.url)
            except AssertionError as e:
                check("tab in URL: reload stays, back returns", False, " | ".join(l.strip() for l in str(e).splitlines() if l.strip())[:600])

        if begin("e2e_devices"):
            import e2e_devices

            e2e_devices.checks(browser, alice, bob, sys.modules[__name__])

        if begin("e2e_rotation"):
            import e2e_rotation

            e2e_rotation.checks(browser, alice, bob, sys.modules[__name__])

        if begin("e2e_provision"):
            import e2e_provision

            e2e_provision.checks(browser, alice, bob, sys.modules[__name__])

        if begin("e2e_policy"):
            import e2e_policy

            e2e_policy.checks(browser, alice, bob, sys.modules[__name__])

        if begin("e2e_ring"):
            import e2e_ring

            e2e_ring.checks(browser, alice, bob, sys.modules[__name__])

        if begin("e2e_dialing"):
            import e2e_dialing

            e2e_dialing.checks(browser, alice, bob, sys.modules[__name__])

        if begin("e2e_incall"):
            import e2e_incall

            e2e_incall.checks(browser, alice, bob, sys.modules[__name__])

        if begin("e2e_features"):
            import e2e_features

            e2e_features.checks(browser, alice, bob, sys.modules[__name__])

        if begin("e2e_dialer"):
            import e2e_dialer

            e2e_dialer.checks(browser, alice, bob, sys.modules[__name__])

        if begin("e2e_incoming"):
            import e2e_incoming

            e2e_incoming.checks(browser, alice, bob, sys.modules[__name__])

        if begin("e2e_alertinfo"):
            import e2e_alertinfo

            e2e_alertinfo.checks(browser, alice, bob, sys.modules[__name__])

        if begin("e2e_intercom"):
            import e2e_intercom

            e2e_intercom.checks(browser, alice, bob, sys.modules[__name__])

        if begin("e2e_keyboard"):
            import e2e_keyboard  # #183: the whole call lifecycle with the keyboard only (a fresh admin session)

            e2e_keyboard.checks(browser, alice, bob, sys.modules[__name__])

        if begin("e2e_i18n"):
            import e2e_i18n  # last: it switches bob to en-XA and back (restored in its own finally)

            e2e_i18n.checks(browser, alice, bob, sys.modules[__name__])

        if begin("inline_screens"):
            # ---- 8. remaining screens -------------------------------------------------------------------
            time.sleep(2)
            if not alice.get_by_role("button", name=re.compile(r"(^|\s)Recents$")).count():
                print("DEBUG alice page:", alice.url, alice.inner_text("body")[:400].replace("\n", " | "))
                shot(alice, "99-alice-stuck")
            alice.get_by_role("button", name=re.compile(r"(^|\s)Recents$")).click()
            shot(alice, "14-recents")
            alice.get_by_role("button", name="Settings", exact=True).click()
            shot(alice, "15-more")
            open_settings(alice, HELP)
            alice.get_by_role("button", name="Connection status", exact=True).click()
            time.sleep(1)
            shot(alice, "16-status")
            bob.get_by_role("button", name="Phone", exact=True).click()
            bob.evaluate("document.documentElement.classList.remove('dark')")
            time.sleep(0.5)  # let the colour transition finish
            shot(bob, "17-dialer-light")

            desk = new_page(browser, mobile=False)
            login(desk, "admin", "admin-pass-1")
            wait_ready(desk)
            shot(desk, "18-desktop")

        if begin("e2e_diag2"):
            import e2e_diag2

            e2e_diag2.checks(browser, alice, bob, sys.modules[__name__])

        if begin("e2e_appearance"):
            import e2e_appearance

            e2e_appearance.checks(browser, alice, bob, sys.modules[__name__])

        if begin("e2e_motion"):
            import e2e_motion

            e2e_motion.checks(browser, alice, bob, sys.modules[__name__])

        if begin("e2e_onboarding"):
            import e2e_onboarding  # creates and deletes its own user

            e2e_onboarding.checks(browser, alice, sys.modules[__name__])

        if begin("e2e_account"):
            import e2e_account

            e2e_account.checks(browser, alice, bob, sys.modules[__name__])

        if begin("e2e_shares"):
            import e2e_shares  # needs carol (created if absent); removes its share at the end

            e2e_shares.checks(browser, alice, bob, sys.modules[__name__])

        if begin("e2e_acctmenu"):
            import e2e_acctmenu

            e2e_acctmenu.checks(browser, alice, bob, sys.modules[__name__])

        if begin("e2e_admin2"):
            import e2e_admin2

            e2e_admin2.checks(browser, alice, bob, sys.modules[__name__])

        if begin("e2e_passkeys"):
            import e2e_passkeys  # Chromium virtual authenticator; signs bob out and back in

            e2e_passkeys.checks(browser, alice, bob, sys.modules[__name__])

        if begin("e2e_modes"):
            import e2e_modes  # kiosk / guest limits and the app lock

            e2e_modes.checks(browser, alice, bob, sys.modules[__name__])

        if begin("e2e_recents2"):
            import e2e_recents2

            e2e_recents2.checks(browser, alice, bob, sys.modules[__name__])

        if begin("e2e_remember"):
            import e2e_remember  # "Keep me signed in": checkbox, cookie lifetime, admin switch

            e2e_remember.checks(browser, alice, bob, sys.modules[__name__])

        if begin("e2e_about"):
            import e2e_about  # last: it signs bob out

            e2e_about.checks(browser, alice, bob, sys.modules[__name__])
        begin(None)
        browser.close()

    failed = [r for r in results if not r[1]]
    print("\nTimings (rebalance ASSIGN with these):")
    for name, secs in sorted(timings, key=lambda t: -t[1]):
        print(f"  {secs:6.0f}s  {name}")
    print(f"  {sum(t for _, t in timings):6.0f}s  total of the sections above")
    for name, ok, detail in failed:
        print(f"FAILED  {name}  {detail}")
    shard = f"shard {SHARD_I}/{SHARD_N}: " if SHARD else ""
    print(f"\n{shard}{len(results) - len(failed)}/{len(results)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
