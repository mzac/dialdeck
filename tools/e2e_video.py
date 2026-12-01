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
    page.get_by_role("button", name="Accounts", exact=True).click()
    page.get_by_role("button", name="Edit").click()
    box = page.get_by_label("Video calls")
    expect(box).to_be_visible(timeout=15000)
    expect(box).to_be_enabled(timeout=15000)  # settings loaded
    box.set_checked(on)
    # PUT settings re-renders pjsip and the form reloads; wait for the saved state instead of a fixed sleep.
    try:
        expect(box).to_be_checked(checked=on, timeout=20000)
        ok = True
    except AssertionError:
        ok = False
    time.sleep(2)  # let the browser re-read /webrtc before going back to the phone
    # The form re-renders after the save and can swallow the click: click again until the dialer is really showing
    # (exact: the Accounts editor also has "Voicemail number" and friends, which a plain "Number" label matches).
    for _ in range(3):
        page.get_by_role("button", name="Phone", exact=True).click()
        try:
            expect(page.get_by_label("Number", exact=True)).to_be_visible(timeout=5000)
            break
        except AssertionError:
            pass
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


def _diag(h, label: str, *pages) -> None:
    """Keyframe / loss counters for a stalled stream: tells a lost PLI/FIR (a real passthrough problem) from a slow runner."""
    for i, p in enumerate(pages):
        v = _video(h, p)
        print(f"  video diag [{label} #{i}]: " + " ".join(f"{k}={v.get(k)}" for k in (
            "framesDecoded", "keyFrames", "bytesReceived", "packetsLost", "pliSent", "firSent", "framesSent", "keyFramesEncoded", "pliReceived", "firReceived")))


def _grew(h, page, key: str, base: int, delta: int = 0, timeout: float = 25) -> int:
    """Poll a video stats counter until it exceeds base + delta; returns the last value."""
    v = h.wait_until(lambda: (lambda x: x if x > base + delta else 0)(_video(h, page).get(key, 0)), timeout, 1)
    return v or _video(h, page).get(key, 0)


def _frames_flowing(h, page, timeout: float = 40, peers=None) -> dict:
    """Poll until inbound video frames are being decoded (slow CI runners need a few seconds)."""
    deadline = time.time() + timeout
    v = _video(h, page)
    while time.time() < deadline:
        v = _video(h, page)
        if v.get("framesDecoded", 0) > 40:
            return v
        time.sleep(1)
    _diag(h, "frames did not start", page, *[p for p in (peers or []) if p is not page])  # lost keyframe or starved runner?
    print("  DialDeck Asterisk channelstats:\n" + h.ast("pjsip show channelstats"))
    print("  PBX channelstats:\n" + h.pbx("pjsip show channelstats"))
    return v


# Receiver-side stall: an RTCRtpScriptTransform on bob's video receiver drops every frame for `ms`, so his decoder loses
# its reference frames and asks for a keyframe (RTCP PLI). Asterisk relays that as an RTCP FIR through the PBX to alice,
# whose encoder answers with a keyframe. The worker is served from a fake same-origin URL (the CSP allows 'self' only).
STALL_WORKER = """self.onrtctransform = (e) => {
  const t = e.transformer, until = Date.now() + t.options.ms;
  t.readable.pipeThrough(new TransformStream({ transform(f, c) { if (Date.now() >= until) c.enqueue(f); } })).pipeTo(t.writable);
};"""
STALL = """(ms) => {
  const pc = window.dialdeck.getPeerConnection();
  const rx = pc && pc.getReceivers().find((r) => r.track && r.track.kind === 'video');
  if (!rx || typeof RTCRtpScriptTransform === 'undefined') return false;
  rx.transform = new RTCRtpScriptTransform(new Worker('/__e2e/stall-worker.js'), {ms});
  return true;
}"""


def _stall_recovers(h, sender, receiver) -> None:
    receiver.route("**/__e2e/stall-worker.js", lambda r: r.fulfill(status=200, content_type="text/javascript", body=STALL_WORKER))
    before_s, before_r = _video(h, sender), _video(h, receiver)
    if not receiver.evaluate(STALL, 3000):
        h.check("video stall: keyframe request recovers the picture (SKIP: no RTCRtpScriptTransform)", True)
        return
    time.sleep(3.5)  # frames dropped on purpose; the decoder is now waiting for a keyframe
    stalled = _video(h, receiver).get("framesDecoded", 0)
    after = _grew(h, receiver, "framesDecoded", stalled, 20, 20)
    s2, r2 = _video(h, sender), _video(h, receiver)
    requests = lambda v: v.get("pliReceived", 0) + v.get("firReceived", 0)
    ok = after - stalled > 20 and requests(s2) > requests(before_s) and r2.get("keyFrames", 0) > before_r.get("keyFrames", 0)
    if not ok:
        _diag(h, "stall did not recover", sender, receiver)
    h.check(
        "video stall: receiver's keyframe request reaches the sender through Asterisk + PBX, picture recovers",
        ok,
        f"frames {stalled}->{after}, sender got PLI/FIR {requests(before_s)}->{requests(s2)}, "
        f"receiver keyframes {before_r.get('keyFrames')}->{r2.get('keyFrames')}",
    )


def video_checks(browser, alice, bob, h) -> None:
    check = h.check
    check("video calls enabled on both accounts (Video calls toggle)", _set_video(h, alice) and _set_video(h, bob))
    allow = _endpoints_allow_video(h)
    check("Asterisk endpoints allow video after the toggle", not allow.startswith("NOT READY"), allow)
    for p in (alice, bob):
        h.wait_ready(p, 30)
    expect(alice.get_by_label("Number")).to_be_visible(timeout=15000)

    # ---- alice video-calls bob through the PBX; bob answers with video -------------------------------
    alice.get_by_label("Number").fill("1002")
    try:
        alice.get_by_role("button", name="Video call").click()
        expect(bob.get_by_role("dialog", name="Incoming call")).to_be_visible(timeout=15000)
        check("incoming call is marked as a video call", "Video call" in bob.get_by_role("dialog").inner_text())
        h.shot(bob, "19a-incoming-video")
        bob.get_by_role("button", name="Answer with video").click()
        _frames_flowing(h, alice, peers=[bob])
        _frames_flowing(h, bob, peers=[alice])
        va, vb = _video(h, alice), _video(h, bob)
        if not (va.get("framesDecoded") and vb.get("framesDecoded")):
            print("  video diagnostics:", _channel_formats(h))
        _grew(h, alice, "bytesReceived", va.get("bytesReceived", 0))
        _grew(h, bob, "bytesReceived", vb.get("bytesReceived", 0))
        va2, vb2 = _video(h, alice), _video(h, bob)
        if va2.get("bytesReceived", 0) <= va.get("bytesReceived", 0) or vb2.get("bytesReceived", 0) <= vb.get("bytesReceived", 0):
            _diag(h, "inbound video stalled", alice, bob)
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
        _stall_recovers(h, alice, bob)
        # #83 self-recovery hook. The forced stall above drops frames in a transform while bytes keep flowing, so the
        # engine's byte watcher is NOT exercised by it: here we only check the hook exists, and that a healthy call
        # (bytes flowing) needed no ICE restart.
        rec = {n: p.evaluate("typeof window.dialdeck.videoRecoveries === 'function' ? window.dialdeck.videoRecoveries() : null") for n, p in (("alice", alice), ("bob", bob))}
        check("video: window.dialdeck.videoRecoveries() exists on both sides", all(isinstance(v, dict) for v in rec.values()), str(rec))
        check("video: no recovery ICE restart on a healthy call", all(r.get("restarts", 0) == 0 for v in rec.values() if isinstance(v, dict) for r in v.values()), str(rec))
        print(f"  video recoveries: {rec}")
        ep = h.ast("pjsip show endpoint p1-web")
        rt = (re.search(r"(?m)^\s*rtp_timeout\s*:\s*(\d+)", ep) or [None, "?"])[1]
        check("video profile: no Asterisk rtp_timeout on the browser leg (it hung up video calls after 60 s)", rt == "0", f"rtp_timeout={rt}")
        formats = _channel_formats(h)
        check("video codec negotiated on both Asterisk legs (recorded)", "vp8" in formats.lower() or "h264" in formats.lower(), formats)
        h.shot(alice, "19-video-call")
        h.shot(bob, "19b-video-call-bob")

        # camera off on alice: bob's decoded frames stop growing
        alice.get_by_role("button", name="Camera off").click()
        # Negative check: needs a fixed window, but a tolerant one. Frames already in flight may still drain, so look at
        # successive 2.5 s windows until one is quiet (<= 2 frames), for up to 20 s.
        f1 = f2 = _video(h, bob).get("framesDecoded", 0)
        stopped = False
        deadline = time.time() + 20
        while time.time() < deadline and not stopped:
            time.sleep(2.5)
            f1, f2 = f2, _video(h, bob).get("framesDecoded", 0)
            stopped = f2 - f1 <= 2
        check("camera off: bob's decoded frames stop growing", stopped, f"{f1}->{f2}")
        expect(alice.get_by_role("button", name="Camera on")).to_be_visible(timeout=15000)
        alice.get_by_role("button", name="Camera on").click()
        g1 = _video(h, bob).get("framesDecoded", 0)
        g2 = _grew(h, bob, "framesDecoded", g1, 10, 30)
        if g2 - g1 <= 10:
            _diag(h, "frames did not resume", alice, bob)
        check("camera on again: frames resume without renegotiation", g2 - g1 > 10, f"{g1}->{g2}")
        alice.get_by_role("button", name="Hang up").click()
        expect(alice.get_by_label("Number")).to_be_visible(timeout=15000)
        expect(bob.get_by_label("Number")).to_be_visible(timeout=15000)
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
        sb, sa = h.wait_media(bob, 0), h.wait_media(alice, 0)
        _grew(h, bob, "framesDecoded", 10, 0, 30)  # bob's inbound video starts late on a slow runner
        sb = h.stats(bob)
        check("answer audio only: call is up and audio flows both ways", sb.get("bytesReceived", 0) > 5000 and sa.get("bytesReceived", 0) > 5000)
        check(
            "answer audio only: bob receives video but sends none, alice has no remote picture",
            sb["video"]["framesDecoded"] > 10 and sb["video"]["framesSent"] == 0 and alice.locator('video[aria-label="Remote video"]').count() == 0,
            f"bob decoded={sb['video']['framesDecoded']} sent={sb['video']['framesSent']}",
        )
        # mid-call upgrade: bob adds video with a re-INVITE
        bob.get_by_role("button", name="Start video").click()
        _grew(h, alice, "framesDecoded", 10, 0, 40)
        va = _video(h, alice)
        if va.get("framesDecoded", 0) <= 10:
            _diag(h, "upgrade video stalled", alice, bob)
        check("mid-call upgrade (Start video): alice now decodes bob's video", va.get("framesDecoded", 0) > 10, f"frames={va.get('framesDecoded')}")
        alice.get_by_role("button", name="Hang up").click()
        expect(alice.get_by_label("Number")).to_be_visible(timeout=15000)
        expect(bob.get_by_label("Number")).to_be_visible(timeout=15000)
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
        expect(alice.get_by_role("button", name="Hang up")).to_be_visible(timeout=15000)
        time.sleep(10)  # video gets a grace period before the screen gives up on it
        s = h.wait_media(alice, 0)
        remote = alice.locator('video[aria-label="Remote video"]')
        ok_pic = remote.count() == 0 or remote.evaluate("v => v.videoWidth") > 0  # never a black box
        check("video call to an audio-only target stays an audio call (no blank box)", s.get("bytesReceived", 0) > 5000 and ok_pic, f"audio recv={s.get('bytesReceived')}B video={s.get('video')} remote_el={remote.count()}")
        alice.get_by_role("button", name="Hang up").click()
        expect(alice.get_by_label("Number")).to_be_visible(timeout=15000)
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
        expect(alice.get_by_role("button", name="Hang up")).to_be_visible(timeout=15000)
        time.sleep(9)  # past the grace period in which a picture is still expected
        s = h.wait_media(alice, 0)
        no_pic = alice.locator('video[aria-label="Remote video"]').count() == 0
        notice = alice.get_by_text("No video from the other side").count() + alice.get_by_text("doesn't support video").count()
        check(
            "video call to a callee without video falls back to audio (no blank box, notice shown)",
            s.get("bytesReceived", 0) > 5000 and s["video"]["framesDecoded"] == 0 and no_pic and notice > 0,
            f"audio recv={s.get('bytesReceived')}B remote_video_el={not no_pic} notice={notice}",
        )
        h.shot(alice, "19d-audio-fallback")
        alice.get_by_role("button", name="Hang up").click()
        expect(alice.get_by_label("Number")).to_be_visible(timeout=15000)
        expect(bob.get_by_label("Number")).to_be_visible(timeout=15000)
        live = alice.evaluate("window.dialdeck.liveVideoTracks()")
        check("no live camera tracks after a rejected video offer", live == 0, f"live={live}")
    except AssertionError as e:
        check("audio fallback when the callee has no video", False, " | ".join(str(e).splitlines()[:3]))
        for p in (alice, bob):
            if p.get_by_role("button", name="Hang up").count():
                p.get_by_role("button", name="Hang up").click()
    _set_video(h, bob, True)
    expect(bob.get_by_label("Number")).to_be_visible(timeout=15000)
