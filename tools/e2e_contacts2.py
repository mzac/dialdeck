"""Contacts II checks for tools/e2e.py (batch C2): vCard import, duplicate detection, export, per-contact ringtone.
Needs alice (1001) and bob (1002) signed in, idle on the Phone page, and tools/fixtures/contacts.vcf.

Integrator: call from e2e.py's main() after e2e_contacts.checks and before e2e_calls (bob must have no "Alice Demo"
contact left over):

    import e2e_contacts2
    e2e_contacts2.checks(browser, alice, bob, sys.modules[__name__])

The fixture is 3 cards (one with a folded name, one quoted-printable). The same bytes are generated here as a buffer
so the module also works when run from a different working directory.
"""

import time
from pathlib import Path

from playwright.sync_api import expect

VCF = (
    "BEGIN:VCARD\r\nVERSION:3.0\r\nFN:Import Alpha\r\nTEL;TYPE=CELL:+1 555 010 0001\r\nEND:VCARD\r\n"
    "BEGIN:VCARD\r\nVERSION:4.0\r\nFN:Import Beta With A Very Long Name That Needs\r\n  Folding Across Lines\r\n"
    "TEL;TYPE=work:555-010-0002\r\nEND:VCARD\r\n"
    "BEGIN:VCARD\r\nVERSION:2.1\r\nN;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:G=C3=BCnther;Import;;;\r\n"
    "TEL;HOME:555 010 0003\r\nEND:VCARD\r\n"
)
NAMES = ["Import Alpha", "Import Beta With A Very Long Name That Needs Folding Across Lines", "Import Günther"]


def checks(browser, alice, bob, h) -> None:
    check = h.check
    fixture = Path(__file__).parent / "fixtures" / "contacts.vcf"
    if fixture.exists():
        assert fixture.read_bytes() == VCF.encode(), "tools/fixtures/contacts.vcf differs from the generated buffer"

    bob.get_by_role("button", name="Contacts", exact=True).click()
    bob.get_by_label("Import contacts").click()
    dlg = bob.get_by_role("dialog", name="Import contacts")
    expect(dlg).to_be_visible(timeout=15000)
    dlg.get_by_label("Contact file").set_input_files(
        files=[{"name": "contacts.vcf", "mimeType": "text/vcard", "buffer": VCF.encode()}]
    )
    expect(dlg.get_by_text("3 contacts found")).to_be_visible(timeout=15000)
    check("import preview lists all 3 cards (folded + QP decoded)", all(n in dlg.inner_text() for n in NAMES))
    dlg.get_by_role("button", name="Import selected").click()
    expect(dlg.get_by_text("Imported 3 contacts")).to_be_visible(timeout=15000)
    dlg.get_by_role("button", name="Done").click()
    check("3 imported contacts appear in the list", all(bob.get_by_text(n).first.is_visible() for n in NAMES))

    # the same file again: all flagged as duplicates and unchecked
    bob.get_by_label("Import contacts").click()
    dlg = bob.get_by_role("dialog", name="Import contacts")
    dlg.get_by_label("Contact file").set_input_files(
        files=[{"name": "contacts.vcf", "mimeType": "text/vcard", "buffer": VCF.encode()}]
    )
    expect(dlg.get_by_text("3 already in contacts")).to_be_visible(timeout=15000)
    check("duplicate import shows 'already in contacts'", dlg.get_by_text("already in contacts").count() >= 3)
    check("duplicates default to unchecked", not dlg.get_by_label("Select Import Alpha").is_checked())
    dlg.get_by_label("Close").click()

    # export downloads a vCard containing them
    with bob.expect_download(timeout=10000) as dl:
        bob.get_by_label("Export contacts").click()
    body = Path(dl.value.path()).read_text(encoding="utf-8")
    check("export is a vCard with the imported contacts", "BEGIN:VCARD" in body and "Import Alpha" in body and "Günther" in body)

    # per-contact ringtone: bob's contact for alice rings with a non-default tone
    bob.get_by_label("Add contact").click()
    sheet = bob.get_by_role("dialog", name="Add contact")
    sheet.get_by_label("Name", exact=True).fill("Ring Alice")
    sheet.get_by_label("Number 1", exact=True).fill("1001")
    sheet.get_by_text("Ringtone").first.click()
    sheet.get_by_role("group", name="Contact ringtone").get_by_role("radio", name="Marimba", exact=True).check()
    sheet.get_by_role("button", name="Save").click()
    expect(sheet).not_to_be_visible(timeout=15000)
    bob.get_by_role("button", name="Phone", exact=True).click()
    h.wait_ready(alice, 20)
    alice.get_by_label("Number").fill("1002")
    alice.get_by_role("button", name="Call", exact=True).click()
    try:
        expect(bob.get_by_role("dialog", name="Incoming call")).to_be_visible(timeout=15000)
        time.sleep(0.5)
        rid = bob.evaluate("window.dialdeck.ringtone()")
        check("incoming call from the contact uses its ringtone (builtin:marimba)", rid == "builtin:marimba", str(rid))
    finally:
        alice.get_by_role("button", name="Hang up").click()
        time.sleep(1)

    # cleanup: delete everything this module created. Bob's screen is still settling after the call (incoming dialog
    # closing, list re-rendering), which can re-mount the detail view under a click: wait, then retry each delete.
    expect(bob.get_by_role("dialog", name="Incoming call")).to_have_count(0, timeout=15000)
    bob.get_by_role("button", name="Contacts", exact=True).click()
    left = []
    for n in ["Ring Alice", *NAMES]:
        for attempt in range(3):
            if attempt and bob.get_by_text(n).count() == 0:
                break  # an earlier attempt deleted it after all
            try:
                bob.get_by_text(n).first.click(timeout=10000)
                bob.get_by_label("Delete contact").click(timeout=10000)
                bob.get_by_role("alertdialog").get_by_role("button", name="Delete").click(timeout=10000)
                expect(bob.get_by_text(n)).to_have_count(0, timeout=15000)
                break
            except Exception:  # noqa: BLE001  (Playwright TimeoutError/AssertionError): go back to the list and retry
                bob.keyboard.press("Escape")
                bob.get_by_role("button", name="Contacts", exact=True).click()
        else:
            left.append(n)
    check("contacts cleanup: everything this module created is deleted", not left, f"left={left}")
    bob.get_by_role("button", name="Phone", exact=True).click()
