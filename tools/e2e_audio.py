"""Audio UX checks for tools/e2e.py (batch D3: muted reminder, mic level meter, push-to-talk, analyser cleanup).

Needs alice (1001) and bob (1002) signed in and idle on the dialer. Chromium's fake mic emits a constant tone, which
counts as speech. Call it from e2e.py's main():

    import e2e_audio
    e2e_audio.checks(browser, alice, bob, sys.modules[__name__])
"""

import time

from playwright.sync_api import expect

SENDER_ENABLED = (
    "(() => { const pc = window.dialdeck.getPeerConnection();"
    " const s = pc && pc.getSenders().find(x => x.track && x.track.kind === 'audio');"
    " return s ? s.track.enabled : null; })()"
)


def checks(browser, alice, bob, mod) -> None:
    check = mod.check
    try:
        alice.get_by_label("Number").fill("1002")
        alice.get_by_role("button", name="Call", exact=True).click()
        expect(bob.get_by_role("dialog", name="Incoming call")).to_be_visible(timeout=15000)
        bob.get_by_role("button", name="Answer", exact=True).click()
        expect(alice.get_by_role("button", name="Hang up")).to_be_visible(timeout=15000)
        expect(alice.get_by_role("button", name="Mute", exact=True)).to_be_enabled(timeout=15000)

        # live meter while unmuted: the fake tone moves it
        meter = alice.get_by_label("Microphone level")
        expect(meter).to_be_visible(timeout=15000)
        time.sleep(1.5)
        lvl = int(meter.get_attribute("aria-valuenow") or "0")
        check("mic level meter shows activity while unmuted", lvl > 0, f"level={lvl}")
        check("analyser is live during the call", alice.evaluate("window.dialdeckAudio.liveAnalysers()") == 1)
        check("no muted reminder while unmuted", alice.get_by_label("Muted reminder", exact=True).count() == 0)

        # muted reminder
        alice.get_by_role("button", name="Mute", exact=True).click()
        reminder = alice.get_by_label("Muted reminder", exact=True)
        expect(reminder).to_be_visible(timeout=15000)
        check("muted reminder appears while muted and speaking", True)
        check("sender track disabled while muted", alice.evaluate(SENDER_ENABLED) is False)
        mod.shot(alice, "40-muted-reminder")

        # push-to-talk (focus must be outside inputs; click on the page body first)
        alice.evaluate("document.activeElement && document.activeElement.blur()")
        alice.keyboard.down("Space")
        time.sleep(0.4)
        on = alice.evaluate(SENDER_ENABLED)
        check("push-to-talk: Space enables the sender track", on is True, f"enabled={on}")
        check("push-to-talk: indicator visible", alice.get_by_label("Push to talk").count() == 1)
        alice.keyboard.up("Space")
        time.sleep(0.4)
        off = alice.evaluate(SENDER_ENABLED)
        check("push-to-talk: release re-mutes", off is False, f"enabled={off}")
        check("still shown as muted after push-to-talk", alice.get_by_role("button", name="Unmute").count() >= 1)

        # Unmute from the reminder
        if reminder.count() == 0:
            time.sleep(0.1)
        if alice.get_by_label("Muted reminder", exact=True).count():
            alice.get_by_label("Muted reminder", exact=True).get_by_label("Unmute", exact=True).click()
        else:
            alice.get_by_role("button", name="Unmute", exact=True).click()
        expect(alice.get_by_role("button", name="Mute", exact=True)).to_be_visible(timeout=15000)
        check("Unmute re-enables sending", alice.evaluate(SENDER_ENABLED) is True)

        # hang up: no analysers left
        alice.get_by_role("button", name="Hang up").click()
        expect(alice.get_by_label("Number")).to_be_visible(timeout=15000)
        time.sleep(1)
        n = alice.evaluate("window.dialdeckAudio.liveAnalysers()")
        check("no live audio analysers after hang-up", n == 0, f"live={n}")
        expect(bob.get_by_label("Number")).to_be_visible(timeout=15000)
    except AssertionError as e:
        check("audio UX (reminder / meter / push-to-talk)", False, " | ".join(str(e).splitlines()[:3]))
        mod.shot(alice, "40x-fail-alice")
        for p in (alice, bob):
            try:
                if p.get_by_role("button", name="Hang up").count():
                    p.get_by_role("button", name="Hang up").click()
            except Exception:  # noqa: BLE001
                pass
        time.sleep(2)


BYTES_IN = (
    "(async () => { const pc = window.dialdeck.getPeerConnection(); const st = await pc.getStats();"
    " let n = 0; st.forEach(r => { if (r.type === 'inbound-rtp' && r.kind === 'audio') n = r.bytesReceived; }); return n; })()"
)


def checks_k2(browser, alice, bob, mod) -> None:
    """K2: Low bandwidth lands in the SDP we send; Call volume 200 % keeps audio flowing; the mic switch keeps processing.

    Needs alice signed in and idle on the dialer (call it from e2e.py's main() after `checks`).
    Prefs live in localStorage (`dialdeck.audio`), so alice reloads after seeding them.
    """
    check = mod.check
    try:
        alice.evaluate("localStorage.setItem('dialdeck.audio', JSON.stringify({lowBandwidth: true}))")
        alice.reload()
        expect(alice.get_by_label("Number")).to_be_visible(timeout=20000)
        alice.get_by_label("Number").fill("600")
        alice.get_by_role("button", name="Call", exact=True).click()
        expect(alice.get_by_role("button", name="Hang up")).to_be_visible(timeout=15000)
        expect(alice.get_by_role("button", name="Mute", exact=True)).to_be_enabled(timeout=15000)
        sdp = alice.evaluate("window.dialdeck.localSdp()")
        check("Low bandwidth: local SDP has useinbandfec=1", "useinbandfec=1" in sdp)
        check("Low bandwidth: local SDP has usedtx=1", "usedtx=1" in sdp)
        check("Low bandwidth: local SDP has maxaveragebitrate=16000", "maxaveragebitrate=16000" in sdp)

        # in-call Audio sheet: volume to 200 %, audio still flows through the graph
        alice.get_by_role("button", name="Audio", exact=True).click()
        dlg = alice.get_by_role("dialog", name="Audio devices")
        expect(dlg).to_be_visible(timeout=10000)
        vol = dlg.get_by_label("Call volume")
        # React's onChange for a range needs the native value setter plus an input event (fill may not fire it)
        vol.evaluate(
            "el => { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, '200');"
            " el.dispatchEvent(new Event('input', {bubbles: true})); }"
        )
        before = alice.evaluate(BYTES_IN)
        time.sleep(2)
        after = alice.evaluate(BYTES_IN)
        check("Call volume 200 %: bytesReceived keeps growing", after > before, f"{before} -> {after}")
        lvl = alice.evaluate("window.dialdeck.remoteAudioLevel()")
        check(
            "Call volume 200 %: the graph is running and its output carries audio",
            lvl["state"] == "running" and lvl["graphs"] == 1 and lvl["level"] > 0,
            str(lvl),
        )
        cap = alice.evaluate(
            "(() => { const s = window.dialdeck.getPeerConnection().getSenders().find(x => x.track && x.track.kind === 'audio');"
            " return s ? s.getParameters().encodings[0].maxBitrate : null; })()"
        )
        check("Low bandwidth: our audio sender is capped at 16 kbit/s", cap == 16000, f"maxBitrate={cap}")

        # processing survives a microphone switch: the new track keeps echo cancellation on
        mics = dlg.get_by_role("radiogroup", name="Microphone").get_by_role("radio")
        if mics.count() > 1:
            mics.nth(1).click()
            time.sleep(1)
        ec = alice.evaluate(
            "(() => { const pc = window.dialdeck.getPeerConnection();"
            " const s = pc.getSenders().find(x => x.track && x.track.kind === 'audio');"
            " return s ? s.track.getSettings().echoCancellation : null; })()"
        )
        check("echo cancellation still on after the mic choice", ec is not False, f"echoCancellation={ec}")
        dlg.get_by_role("button", name="Close").click()
        alice.get_by_role("button", name="Hang up").click()
        expect(alice.get_by_label("Number")).to_be_visible(timeout=15000)
    except AssertionError as e:
        check("audio K2 (Low bandwidth / volume)", False, " | ".join(str(e).splitlines()[:3]))
        mod.shot(alice, "41x-fail-alice")
    finally:
        alice.evaluate("localStorage.removeItem('dialdeck.audio')")
        alice.reload()
