"""'Why didn't it ring?' checks for tools/e2e.py (batch E3).

Needs bob signed in and registered. Call it from e2e.py's main() after the other check modules:

    import e2e_ring
    e2e_ring.checks(browser, alice, bob, sys.modules[__name__])

`mod` is the e2e module (check, ...), so results land in its list.
"""

from playwright.sync_api import expect


def checks(browser, alice, bob, mod) -> None:
    check = mod.check
    try:
        bob.evaluate("location.hash = 'diag'")
        bob.get_by_role("button", name="Why didn't it ring?").click()
        expect(bob.get_by_text("This device is registered").first).to_be_visible(timeout=15000)
        check("ring check: this device is registered", True)

        # Do Not Disturb is flagged, and can be turned off from the checklist.
        bob.evaluate("window.dialdeck.setDnd(true)")
        expect(bob.get_by_text("Do Not Disturb is on")).to_be_visible(timeout=15000)
        check("ring check: DND flagged", True)
        bob.get_by_role("button", name="Turn off Do Not Disturb").click()
        expect(bob.get_by_text("Do Not Disturb is off")).to_be_visible(timeout=15000)
        check("ring check: DND fix action clears it", True)
    except Exception as e:  # noqa: BLE001
        check("ring check checklist", False, str(e).splitlines()[0])

    try:
        bob.get_by_role("button", name="Test network").click()
        expect(bob.get_by_text("Paths found:")).to_be_visible(timeout=40000)  # includes the 10 s echo call
        text = bob.get_by_text("Paths found:").inner_text()
        check("network test completes with candidate types", any(t in text for t in ("host", "srflx", "relay", "none")), text)
    except Exception as e:  # noqa: BLE001
        check("network test completes with candidate types", False, str(e).splitlines()[0])
    finally:
        bob.evaluate("window.dialdeck.setDnd(false)")  # leave DND off whatever happened above
        bob.evaluate("location.hash = 'phone'")
