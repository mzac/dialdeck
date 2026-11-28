"""Video-call checks for tools/e2e.py (batch A2). Needs alice (1001, admin, profile 1) and bob (1002, profile 2) signed in.

Call it from e2e.py's main(), after the alice -> bob audio call and before the multi-device section:

    import e2e_video
    e2e_video.video_checks(browser, alice, bob, sys.modules[__name__])

`h` is the e2e module itself (check, stats, ast, shot, wait_ready, OUT), passed in so results land in its list.
Chromium runs with --use-fake-device-for-media-stream, which gives a moving test pattern as the camera.
"""

import re
import time

from playwright.sync_api import expect


def _video(h, page) -> dict:
    return (h.stats(page) or {}).get("video") or {}


def _set_video(h, page, on: bool = True) -> bool:
    page.get_by_role("button", name="Accounts").click()
    page.get_by_role("button", name="Edit").click()
    box = page.get_by_label("Video calls")
    expect(box).to_be_visible(timeout=5000)
    expect(box).to_be_enabled(timeout=15000)  # settings loaded
    box.set_checked(on)
    # PUT settings re-renders pjsip and the form reloads; wait for the saved state instead of a fixed sleep.
    try:
        expect(box).to_be_checked(checked=on, timeout=20000)
        ok = True
    except AssertionError:
        ok = False
    time.sleep(2)  # let the browser re-read /webrtc before going back to the phone
    page.get_by_role("button", name="Phone", exact=True).click()
    # Re-registration after a pjsip reload can take a while on small CI runners.
    ready = h.wait_ready(page, 45)
    if not (ok and ready):
        page.screenshot(path=str(h.OUT / f"set-video-{'on' if on else 'off'}-failed.png"))
        print(f"  _set_video: saved={ok} wanted={on} ready={ready}")
    return ok and ready


def _channel_formats(h) -> str:
    chans = h.ast("core show channels concise")
    names = [l.split("!")[0] for l in chans.splitlines()]
    out = []
    for prefix in ("PJSIP/p1-web-", "PJSIP/p1-up-", "PJSIP/p2-web-", "PJSIP/p2-up-"):
        n = next((x for x in names if x.startswith(prefix)), "")
        if not n:
            continue
        t = h.ast(f"core show channel {n}")
        nf = (re.search(r"NativeFormats: \(?([^)\n]+)", t) or [None, "?"])[1].strip()
        vid = (re.search(r"(?m)^\s*(?:Video|VideoFormat)[^:\n]*:\s*(.+)$", t) or [None, ""])[1].strip()
        out.append(f"{prefix.split('/')[1].rstrip('-')}: native=[{nf}] video=[{vid}]")
    (h.OUT / "video-codecs.txt").write_text(h.ast("core show channels concise") + "\n" + "\n".join(out) + "\n")
    return "; ".join(out)


def _endpoints_allow_video(h, timeout: float = 20) -> str:
    """Wait until Asterisk has reloaded every web/upstream endpoint with a video codec allowed; returns what it saw."""
    eps = ("p1-web", "p1-up", "p2-web", "p2-up")
    seen = ""
    deadline = time.time() + timeout
    while time.time() < deadline:
        allows = {}
        for ep in eps:
            m = re.search(r"(?m)^\s*allow\s*:\s*(.+)$", h.ast(f"pjsip show endpoint {ep}"))
            allows[ep] = m[1].strip() if m else "?"
        seen = " ".join(f"{k}={v}" for k, v in allows.items())
        if all(re.search(r"vp8|h264", v) for v in allows.values()):
            return seen
        time.sleep(1)
    return "NOT READY: " + seen


def _frames_flowing(h, page, timeout: float = 15) -> dict:
    """Poll until inbound video frames are being decoded (slow CI runners need a few seconds)."""
    deadline = time.time() + timeout
    v = _video(h, page)
    while time.time() < deadline:
        v = _video(h, page)
        if v.get("framesDecoded", 0) > 10:
            break
        time.sleep(1)
    return v


def video_checks(browser, alice, bob, h) -> None:
    check = h.check
    check("video calls enabled on both accounts (Video calls toggle)", _set_video(h, alice) and _set_video(h, bob))
    allow = _endpoints_allow_video(h)
    check("Asterisk endpoints allow video after the toggle", not allow.startswith("NOT READY"), allow)
    for p in (alice, bob):
        h.wait_ready(p, 30)
    expect(alice.get_by_label("Number")).to_be_visible(timeout=5000)

    # ---- alice video-calls bob through the PBX; bob answers with video -------------------------------
    alice.get_by_label("Number").fill("1002")
    try:
        alice.get_by_role("button", name="Video call").click()
        expect(bob.get_by_role("dialog", name="Incoming call")).to_be_visible(timeout=15000)
        check("incoming call is marked as a video call", "Video call" in bob.get_by_role("dialog").inner_text())
        h.shot(bob, "19a-incoming-video")
        bob.get_by_role("button", name="Answer with video").click()
        _frames_flowing(h, alice)
        _frames_flowing(h, bob)
        va, vb = _video(h, alice), _video(h, bob)
        if not (va.get("framesDecoded") and vb.get("framesDecoded")):
            print("  video diagnostics:", _channel_formats(h))
        time.sleep(2)
        va2, vb2 = _video(h, alice), _video(h, bob)
        for who, v, v2 in (("alice", va, va2), ("bob", vb, vb2)):
            check(
                f"video: {who} decodes inbound frames",
                v.get("framesDecoded", 0) > 30 and v2.get("bytesReceived", 0) > v.get("bytesReceived", 0),
                f"frames={v2.get('framesDecoded')} bytes {v.get('bytesReceived')}->{v2.get('bytesReceived')} {v2.get('frameWidth')}px codec={v2.get('codec')}",
            )
        widths = [
            (lambda el: el.evaluate("v => v.videoWidth") if el.count() else 0)(p.locator('video[aria-label="Remote video"]'))
            for p in (alice, bob)
        ]  # no element (audio-only) → 0, instead of a 30 s locator timeout that aborts the whole suite
        check("video: Remote video element shows pictures on both sides", all(w > 0 for w in widths), f"videoWidth={widths}")
        check("video: self view present", alice.locator('video[aria-label="Self view"]').count() == 1)
        formats = _channel_formats(h)
        check("video codec negotiated on both Asterisk legs (recorded)", "vp8" in formats.lower() or "h264" in formats.lower(), formats)
        h.shot(alice, "19-video-call")
        h.shot(bob, "19b-video-call-bob")

        # camera off on alice: bob's decoded frames stop growing
        alice.get_by_role("button", name="Camera off").click()
        time.sleep(3)
        f1 = _video(h, bob).get("framesDecoded", 0)
        time.sleep(2)
        f2 = _video(h, bob).get("framesDecoded", 0)
        check("camera off: bob's decoded frames stop growing", f2 - f1 <= 2, f"{f1}->{f2}")
        expect(alice.get_by_role("button", name="Camera on")).to_be_visible(timeout=3000)
        alice.get_by_role("button", name="Camera on").click()
        time.sleep(4)
        g1 = _video(h, bob).get("framesDecoded", 0)
        time.sleep(2)
        g2 = _video(h, bob).get("framesDecoded", 0)
        check("camera on again: frames resume without renegotiation", g2 - g1 > 10, f"{g1}->{g2}")
        alice.get_by_role("button", name="Hang up").click()
        expect(alice.get_by_label("Number")).to_be_visible(timeout=5000)
        expect(bob.get_by_label("Number")).to_be_visible(timeout=5000)
    except AssertionError as e:
        check("video call alice -> bob", False, " | ".join(str(e).splitlines()[:4]))
        h.shot(alice, "19x-fail-alice")
        h.shot(bob, "19x-fail-bob")
        for p in (alice, bob):
            if p.get_by_role("button", name="Hang up").count():
                p.get_by_role("button", name="Hang up").click()
        time.sleep(2)

    # ---- bob answers audio only: he still receives alice's video, alice gets no picture ---------------
    alice.get_by_label("Number").fill("1002")
    try:
        alice.get_by_role("button", name="Video call").click()
        expect(bob.get_by_role("dialog", name="Incoming call")).to_be_visible(timeout=15000)
        bob.get_by_role("button", name="Answer audio only").click()
        time.sleep(11)  # past the 6 s grace in which the picture is still expected
        h.shot(bob, "19c-bob-audio-only")
        sb, sa = h.stats(bob), h.stats(alice)
        check("answer audio only: call is up and audio flows both ways", sb.get("bytesReceived", 0) > 5000 and sa.get("bytesReceived", 0) > 5000)
        check(
            "answer audio only: bob receives video but sends none, alice has no remote picture",
            sb["video"]["framesDecoded"] > 10 and sb["video"]["framesSent"] == 0 and alice.locator('video[aria-label="Remote video"]').count() == 0,
            f"bob decoded={sb['video']['framesDecoded']} sent={sb['video']['framesSent']}",
        )
        # mid-call upgrade: bob adds video with a re-INVITE
        bob.get_by_role("button", name="Start video").click()
        time.sleep(6)
        va = _video(h, alice)
        check("mid-call upgrade (Start video): alice now decodes bob's video", va.get("framesDecoded", 0) > 10, f"frames={va.get('framesDecoded')}")
        alice.get_by_role("button", name="Hang up").click()
        expect(alice.get_by_label("Number")).to_be_visible(timeout=5000)
        expect(bob.get_by_label("Number")).to_be_visible(timeout=5000)
    except AssertionError as e:
        check("audio-only answer + mid-call upgrade", False, " | ".join(str(e).splitlines()[:3]))
        h.shot(bob, "19x-fail2-bob")
        for p in (alice, bob):
            if p.get_by_role("button", name="Hang up").count():
                p.get_by_role("button", name="Hang up").click()
        time.sleep(2)

    # ---- audio fallback: video call to the PBX echo test ------------------------------------------------
    alice.get_by_label("Number").fill("600")
    try:
        alice.get_by_role("button", name="Video call").click()
        expect(alice.get_by_role("button", name="Hang up")).to_be_visible(timeout=10000)
        time.sleep(10)  # video gets a grace period before the screen gives up on it
        s = h.stats(alice)
        remote = alice.locator('video[aria-label="Remote video"]')
        ok_pic = remote.count() == 0 or remote.evaluate("v => v.videoWidth") > 0  # never a black box
        check("video call to an audio-only target stays an audio call (no blank box)", s.get("bytesReceived", 0) > 5000 and ok_pic, f"audio recv={s.get('bytesReceived')}B video={s.get('video')} remote_el={remote.count()}")
        alice.get_by_role("button", name="Hang up").click()
        expect(alice.get_by_label("Number")).to_be_visible(timeout=5000)
        live = alice.evaluate("window.dialdeck.liveVideoTracks()")
        check("no live camera tracks after the audio fallback call ends", live == 0, f"live={live}")
    except AssertionError as e:
        check("video call to echo test falls back to audio", False, str(e).splitlines()[0])
        if alice.get_by_role("button", name="Hang up").count():
            alice.get_by_role("button", name="Hang up").click()

    # ---- audio fallback for real: the callee's account has video off, so the PBX leg ends up audio-only ----------
    try:
        check("video turned off on bob's account", _set_video(h, bob, False))
        alice.get_by_label("Number").fill("1002")
        alice.get_by_role("button", name="Video call").click()
        expect(bob.get_by_role("dialog", name="Incoming call")).to_be_visible(timeout=15000)
        check("callee without video sees a plain incoming call", "Video call" not in bob.get_by_role("dialog").inner_text())
        bob.get_by_role("button", name="Answer", exact=True).click()
        expect(alice.get_by_role("button", name="Hang up")).to_be_visible(timeout=10000)
        time.sleep(9)  # past the grace period in which a picture is still expected
        s = h.stats(alice)
        no_pic = alice.locator('video[aria-label="Remote video"]').count() == 0
        notice = alice.get_by_text("No video from the other side").count() + alice.get_by_text("doesn't support video").count()
        check(
            "video call to a callee without video falls back to audio (no blank box, notice shown)",
            s.get("bytesReceived", 0) > 5000 and s["video"]["framesDecoded"] == 0 and no_pic and notice > 0,
            f"audio recv={s.get('bytesReceived')}B remote_video_el={not no_pic} notice={notice}",
        )
        h.shot(alice, "19d-audio-fallback")
        alice.get_by_role("button", name="Hang up").click()
        expect(alice.get_by_label("Number")).to_be_visible(timeout=5000)
        expect(bob.get_by_label("Number")).to_be_visible(timeout=5000)
        live = alice.evaluate("window.dialdeck.liveVideoTracks()")
        check("no live camera tracks after a rejected video offer", live == 0, f"live={live}")
    except AssertionError as e:
        check("audio fallback when the callee has no video", False, " | ".join(str(e).splitlines()[:3]))
        for p in (alice, bob):
            if p.get_by_role("button", name="Hang up").count():
                p.get_by_role("button", name="Hang up").click()
    _set_video(h, bob, True)
    expect(bob.get_by_label("Number")).to_be_visible(timeout=5000)
