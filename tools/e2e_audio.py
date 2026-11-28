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
