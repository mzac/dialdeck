"""Attended transfer, local 3-way merge and the /ws-sip Replaces guard (batch C1).

Needs alice (1001, admin) and bob (1002) signed in and idle on the dialer. carol (1003) is created by e2e_calls
(or here when that did not run). Call it from e2e.py's main(), right after e2e_calls.checks():

    import e2e_calls2
    e2e_calls2.checks(browser, alice, bob, sys.modules[__name__])
"""

import time

from playwright.sync_api import expect


def _carol(browser, alice, mod):
    mod.api(alice, "POST", "/api/users", {"username": "carol", "password": "carol-temp-1", "role": "user", "must_change_password": False})
    carol = mod.new_page(browser)
    mod.login(carol, "carol", "carol-temp-1")
    expect(carol.get_by_role("button", name="Settings", exact=True)).to_be_visible(timeout=15000)
    _, profiles = mod.api(carol, "GET", "/api/profiles")
    if not profiles:
        mod.api(
            carol,
            "POST",
            "/api/profiles",
            {"label": "Work", "server_host": "pbx", "username": "1003", "password": "demo-1003", "display_name": "Carol"},
        )
        carol.reload()
    return carol if mod.wait_ready(carol, 30) else None


def _dial(page, number: str):
    page.get_by_label("Number").fill(number)
    page.get_by_role("button", name="Call", exact=True).click()


def _recv(page) -> int:
    return (page.evaluate("window.dialdeck.stats()") or {}).get("bytesReceived", 0)


def _grows(page, secs: float = 3, timeout: float = 30) -> tuple[int, int]:
    """Bytes received before/after. Waits at least `secs`, then keeps sampling up to `timeout` until they grow:
    ICE/DTLS setup and re-INVITEs after a transfer or resume are slow on small CI runners."""
    a = _recv(page)
    time.sleep(secs)
    b = _recv(page)
    deadline = time.time() + max(0.0, timeout - secs)
    while b <= a and time.time() < deadline:
        time.sleep(1)
        b = _recv(page)
    return a, b


_grows_within = _grows


def _answer(page):
    expect(page.get_by_role("dialog", name="Incoming call")).to_be_visible(timeout=15000)
    page.get_by_role("button", name="Answer", exact=True).click()
    expect(page.get_by_role("button", name="Hang up").first).to_be_visible(timeout=15000)


def _cleanup(*pages):
    for p in pages:
        for _ in range(3):
            try:
                if p.get_by_role("button", name="Hang up").count():
                    p.get_by_role("button", name="Hang up").first.click()
                    time.sleep(1)
            except Exception:
                pass


# Sent over a second, authenticated websocket opened from bob's page: a REFER whose Refer-To carries a Replaces for a
# Call-ID that was never seen on that socket (as if it belonged to another user). The proxy must answer 403 itself.
_FORGE = """async ([callId, withReplaces]) => {
  const proto = location.protocol === 'https:' ? 'wss' : 'ws';
  const ws = new WebSocket(`${proto}://${location.host}/ws-sip`, 'sip');
  const got = [];
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = () => rej('ws error'); setTimeout(() => rej('timeout'), 5000); });
  ws.onmessage = (m) => got.push(String(m.data));
  const rt = withReplaces
    ? `<sip:1003@pbx?Replaces=${encodeURIComponent(callId)}%3Bto-tag%3Dabc%3Bfrom-tag%3Ddef>`
    : '<sip:1003@pbx>';
  ws.send(['REFER sip:1001@pbx SIP/2.0', 'Via: SIP/2.0/WSS forged.invalid;branch=z9hG4bKforged' + Math.random().toString(36).slice(2),
    'From: <sip:1002@pbx>;tag=forge1', 'To: <sip:1001@pbx>', 'Call-ID: forged-' + Math.random().toString(36).slice(2) + '@x',
    'CSeq: 1 REFER', 'Max-Forwards: 70', 'Refer-To: ' + rt, 'Content-Length: 0', '', ''].join('\\r\\n'));
  await new Promise((r) => setTimeout(r, 2500));
  ws.close();
  return got;
}"""


def checks(browser, alice, bob, mod) -> None:
    check = mod.check
    try:
        carol = _carol(browser, alice, mod)
    except Exception as e:  # noqa: BLE001
        check("attended transfer: carol (1003) available", False, str(e).splitlines()[0])
        return
    if carol is None:
        check("attended transfer: carol (1003) available", False, "carol not registered")
        return

    # ---- Attended transfer: alice calls bob, bob consults carol, completes -----------------------------------
    try:
        _dial(alice, "1002")
        _answer(bob)
        a, b = _grows(bob, 2)
        check("attended transfer: alice <-> bob call is up", b > a, f"{a}->{b}")
        bob.get_by_role("button", name="Transfer", exact=True).click()
        bob.get_by_placeholder("Number or extension").fill("1003")
        bob.get_by_role("button", name="Consult first").click()
        _answer(carol)
        expect(bob.get_by_role("button", name="Complete transfer")).to_be_enabled(timeout=15000)
        check("attended transfer: consult call connects, Complete transfer + Cancel offered", bob.get_by_role("button", name="Cancel", exact=True).count() == 1)
        mod.shot(bob, "22-consult")
        bob.get_by_role("button", name="Complete transfer").click()
        expect(bob.get_by_label("Number")).to_be_visible(timeout=15000)
        check("attended transfer: bob is freed", True)
        time.sleep(2)
        ha = alice.get_by_role("button", name="Hang up").count() == 1
        hc = carol.get_by_role("button", name="Hang up").count() == 1
        a1, a2 = _grows(alice, 3)
        c1, c2 = _grows(carol, 3)
        check("attended transfer: alice and carol are connected with audio flowing", ha and hc and a2 > a1 and c2 > c1, f"alice {a1}->{a2} carol {c1}->{c2}")
        mod.shot(alice, "23-after-transfer")
        _cleanup(alice, carol)
        expect(alice.get_by_label("Number")).to_be_visible(timeout=15000)
        expect(carol.get_by_label("Number")).to_be_visible(timeout=15000)
    except AssertionError as e:
        check("attended transfer", False, " | ".join(str(e).splitlines()[:3]))
        mod.shot(bob, "22x-fail-bob")
        _cleanup(alice, bob, carol)
        time.sleep(2)

    # ---- Consult, then Cancel: back to the first call ---------------------------------------------------------
    try:
        _dial(alice, "1002")
        _answer(bob)
        bob.get_by_role("button", name="Transfer", exact=True).click()
        bob.get_by_placeholder("Number or extension").fill("1003")
        bob.get_by_role("button", name="Consult first").click()
        _answer(carol)
        bob.get_by_role("button", name="Cancel", exact=True).click()
        expect(carol.get_by_label("Number")).to_be_visible(timeout=15000)
        a, b = _grows_within(bob)
        check("consult Cancel: consult call hung up, bob back on alice's call", b > a and bob.get_by_role("button", name="Hang up").count() == 1, f"{a}->{b}")
        _cleanup(bob, alice)
        expect(alice.get_by_label("Number")).to_be_visible(timeout=15000)
    except AssertionError as e:
        check("consult Cancel", False, " | ".join(str(e).splitlines()[:3]))
        _cleanup(alice, bob, carol)
        time.sleep(2)

    # ---- Local 3-way merge --------------------------------------------------------------------------------------
    try:
        _dial(alice, "1002")
        _answer(bob)
        bob.get_by_role("button", name="Add call").click()
        bob.get_by_label("Add call number").fill("1003")
        bob.get_by_role("button", name="Place second call").click()
        _answer(carol)
        expect(bob.get_by_role("button", name="Merge calls")).to_be_enabled(timeout=15000)
        bob.get_by_role("button", name="Merge calls").click()
        expect(bob.get_by_text("Conference").first).to_be_visible(timeout=15000)
        time.sleep(2)
        pages = (("alice", alice), ("bob", bob), ("carol", carol))
        got = {who: _recv(page) for who, page in pages}
        time.sleep(3)
        grew = {who: _recv(page) - got[who] for who, page in pages}
        deadline = time.time() + 25  # a conference mix needs a moment on a slow runner: poll until all three grew
        while not all(v > 500 for v in grew.values()) and time.time() < deadline:
            time.sleep(1.5)
            grew = {who: _recv(page) - got[who] for who, page in pages}
        check("merge: all three keep receiving audio", all(v > 500 for v in grew.values()), str(grew))
        # bob's engine reports two live, un-held calls
        held = bob.get_by_text("On hold").count()
        check("merge: both calls live (nothing on hold)", held == 0, f"held rows={held}")
        mod.shot(bob, "24-conference")
        bob.get_by_role("button", name="Mute", exact=True).click()
        time.sleep(1)
        check("merge: Mute applies to bob's mic (calls stay up)", bob.get_by_role("button", name="Unmute").count() == 1 and bob.get_by_role("button", name="Hang up").count() >= 2)
        bob.get_by_role("button", name="Unmute").click()
        # #75: changing the microphone while merged re-merges with the new mic: still one conference, both still hear bob
        try:
            bob.get_by_role("button", name="Audio", exact=True).click()
            sheet = bob.get_by_role("dialog", name="Audio devices")
            mics = sheet.get_by_role("radiogroup", name="Microphone").get_by_role("radio")
            deadline = time.time() + 10
            while mics.count() < 2 and time.time() < deadline:
                time.sleep(0.5)
            mics.nth(mics.count() - 1).click()
            sheet.get_by_role("button", name="Close").click()
            expect(bob.get_by_text("Conference").first).to_be_visible(timeout=15000)
            got = {who: _recv(page) for who, page in (("alice", alice), ("carol", carol))}
            grew = {}
            deadline = time.time() + 25
            while time.time() < deadline:
                time.sleep(1.5)
                grew = {who: _recv(page) - got[who] for who, page in (("alice", alice), ("carol", carol))}
                if all(v > 500 for v in grew.values()):
                    break
            held = bob.get_by_text("On hold").count()
            check("merge: switching the microphone keeps the conference (both still hear audio)", all(v > 500 for v in grew.values()) and held == 0, f"{grew} held rows={held}")
            bob.get_by_role("button", name="Audio", exact=True).click()
            mics.first.click()  # back to the system default
            sheet.get_by_role("button", name="Close").click()
        except AssertionError as e:
            check("merge: switching the microphone keeps the conference (both still hear audio)", False, " | ".join(str(e).splitlines()[:3]))
        # one party leaves: the other reverts to a normal call
        bob.get_by_role("button", name="Hang up carol").or_(bob.get_by_role("button", name="Hang up 1003")).first.click()
        expect(carol.get_by_label("Number")).to_be_visible(timeout=15000)
        time.sleep(1.5)
        a, b = _grows(bob, 3)
        check("merge: when carol leaves, bob and alice continue as a normal call", b > a and bob.get_by_text("Conference").count() == 0, f"{a}->{b}")
        _cleanup(bob, alice)
        expect(alice.get_by_label("Number")).to_be_visible(timeout=15000)
    except AssertionError as e:
        check("local 3-way merge", False, " | ".join(str(e).splitlines()[:3]))
        mod.shot(bob, "24x-fail-bob")
        _cleanup(alice, bob, carol)
        time.sleep(2)

    # ---- Replaces guard on /ws-sip ------------------------------------------------------------------------------
    try:
        forged = bob.evaluate(_FORGE, ["somebody-elses-call@host", True])
        control = bob.evaluate(_FORGE, ["unused", False])
        f403 = any(m.startswith("SIP/2.0 403") for m in forged)
        c403 = any(m.startswith("SIP/2.0 403") for m in control)
        check("Replaces guard: forged REFER+Replaces for a foreign dialog is answered 403 by the proxy", f403, str(forged)[:160])
        check("Replaces guard: an ordinary REFER is not blocked by the proxy", not c403, str(control)[:160])
    except Exception as e:  # noqa: BLE001
        check("Replaces guard (forged REFER)", False, str(e).splitlines()[0])
    carol.context.close()
