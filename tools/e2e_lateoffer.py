"""Late-offer calls from the PBX (INVITE without SDP, answer in the ACK) and answering video calls safely.

A real PBX (Asterisk 16) sends calls to a registered line as a late offer: DialDeck's Asterisk puts its offer in the
200 OK and gets the answer in the ACK. tools/sip_lateoffer.py plays that PBX from inside the demo PBX container's
network namespace; bob (video on since e2e_video, or turned on here) answers in the browser.

Checks: audio-only answer, "Answer with video", "Answer with video" with an iPhone Safari user agent (answers without
the camera, then adds it with a re-INVITE), and a camera that fails on answer (falls back to audio, call stays up).
"""

import re
import subprocess
import time
from pathlib import Path

from playwright.sync_api import expect

IPHONE_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.5 "
    "Mobile/15E148 Safari/604.1"
)


def _line_uri(h) -> str:
    """bob's line as the PBX knows it (the contact DialDeck registered, with its line= parameter)."""
    out = h.pbx("pjsip show aor 1002")
    m = re.search(r"contact\s*:\s*(sip:p2-up@\S+)", out)
    return m[1] if m else ""


def _start_pbx_call(h, uri: str, video: str = "vp8", hold: float = 8) -> subprocess.Popen:
    # The script goes in on stdin: a bind mount would name a path on the Docker host, not in this runner container.
    proc = subprocess.Popen(
        ["docker", "run", "--rm", "-i", "--network", f"container:{h.PBX}", "dialdeck-e2e",
         "python", "-", uri, "--video", video, "--hold", str(hold)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )  # fmt: skip
    proc.stdin.write((Path(__file__).parent / "sip_lateoffer.py").read_text())
    proc.stdin.close()
    return proc


def _result(proc: subprocess.Popen, name: str, h) -> str:
    try:
        proc.wait(timeout=90)
    except subprocess.TimeoutExpired:
        proc.kill()
    out = proc.stdout.read()
    (h.OUT / f"lateoffer-{name}.txt").write_text(out)
    lines = [l for l in out.splitlines() if l.startswith("RESULT:")]
    if lines:
        return lines[-1][len("RESULT: "):]
    return "no result: " + (out.strip().splitlines() or ["no output"])[-1]


def _answer_and_watch(h, page, button: str, name: str, hold: float = 8) -> tuple[str, bool, dict]:
    uri = _line_uri(h)
    if not uri:
        return "bob's line not registered at the PBX", False, {}
    proc = _start_pbx_call(h, uri, hold=hold)
    try:
        expect(page.get_by_role("dialog", name="Incoming call")).to_be_visible(timeout=20000)
        page.get_by_role("button", name=button).click()
        expect(page.get_by_role("button", name="Hang up")).to_be_visible(timeout=10000)
        time.sleep(hold - 2)  # still up near the end of the PBX's hold time?
        up = page.get_by_role("button", name="Hang up").count() > 0
        v = (h.stats(page) or {}).get("video") or {}
    except AssertionError as e:
        up, v = False, {"error": str(e).splitlines()[0]}
    res = _result(proc, name, h)
    expect(page.get_by_label("Number")).to_be_visible(timeout=20000)
    return res, up, v


def checks(browser, alice, bob, h) -> None:
    check = h.check
    bob.get_by_role("button", name="Phone", exact=True).click()
    h.wait_ready(bob, 30)
    allow = h.ast("pjsip show endpoint p2-web")
    if "vp8" not in allow:
        print("  e2e_lateoffer: turning video on for bob")
        import e2e_video

        e2e_video._set_video(h, bob, True)

    res, up, _v = _answer_and_watch(h, bob, "Answer audio only", "audio")
    check("late offer: audio-only answer stays up (answer in the ACK)", res == "up" and up, f"pbx={res} ui_up={up}")

    res, up, v = _answer_and_watch(h, bob, "Answer with video", "video")
    check(
        "late offer: answer with video stays up and sends video",
        res == "up" and up and v.get("framesSent", 0) > 0,
        f"pbx={res} ui_up={up} framesSent={v.get('framesSent')}",
    )

    # iPhone Safari user agent (Chromium engine): "Answer with video" answers without the camera, then adds it.
    ctx = browser.new_context(viewport=h.PHONE, user_agent=IPHONE_UA, permissions=["microphone", "camera"], color_scheme="dark")
    ios = ctx.new_page()
    try:
        h.login(ios, "bob", "bob-temp-1")
        h.wait_ready(ios, 30)
        res, up, v = _answer_and_watch(h, ios, "Answer with video", "ios-video", hold=10)
        check(
            "late offer, iPhone UA: answer with video stays up, camera added after the answer",
            res == "up" and up and v.get("framesSent", 0) > 0,
            f"pbx={res} ui_up={up} framesSent={v.get('framesSent')}",
        )
    finally:
        ctx.close()
    h.wait_ready(bob, 30)

    # The camera fails when answering: the call is answered audio only and stays up, with a notice.
    bob.evaluate(
        """() => { const md = navigator.mediaDevices; window.__realGum = window.__realGum || md.getUserMedia.bind(md);
        md.getUserMedia = (c) => c && c.video ? Promise.reject(new DOMException('Could not start video source', 'NotReadableError'))
                                             : window.__realGum(c); }"""
    )
    try:
        res, up, v = _answer_and_watch(h, bob, "Answer with video", "camera-fails")
        check(
            "camera fails on answer: answered audio only, call stays up",
            res == "up" and up and v.get("framesSent", 0) == 0,
            f"pbx={res} ui_up={up} framesSent={v.get('framesSent')}",
        )
    finally:
        bob.evaluate("() => { if (window.__realGum) navigator.mediaDevices.getUserMedia = window.__realGum; }")
