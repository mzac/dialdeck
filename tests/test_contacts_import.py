"""Contacts import/export: vCard + CSV parsing edge cases, dedupe, limits, ownership, revision bump."""

import pytest

from backend import contacts_io

VCF = (
    "BEGIN:VCARD\r\nVERSION:3.0\r\nFN:Jane Bloggs\r\nN:Bloggs;Jane;;;\r\nORG:ACME;Sales\r\n"
    "TEL;TYPE=CELL,VOICE:+1 (555) 010-2030\r\nTEL;TYPE=WORK:1001\r\nNOTE:Line one\\nLine two\\, ok\r\nEND:VCARD\r\n"
    # folded name (v4.0)
    "BEGIN:VCARD\r\nVERSION:4.0\r\nFN:A very long na\r\n me that was folded\r\n"
    'TEL;TYPE="home,voice";VALUE=uri:tel:+44 20 7946 0958\r\nEND:VCARD\r\n'
    # old Android/iOS: quoted-printable UTF-8 with soft break, bare 2.1 params, no FN
    "BEGIN:VCARD\r\nVERSION:2.1\r\nN;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:M=C3=BCller;J=C3=BCr=\r\ngen;;;\r\n"
    "TEL;CELL;VOICE:0151 234567\r\nEND:VCARD\r\n"
)


def test_parse_vcard_variants():
    cards, skipped = contacts_io.parse_vcard(VCF)
    assert skipped == 0 and len(cards) == 3
    jane = cards[0]
    assert jane["company"] == "ACME" and jane["notes"] == "Line one\nLine two, ok"
    assert [(n["label"], n["number"]) for n in jane["numbers"]] == [("mobile", "+1 (555) 010-2030"), ("work", "1001")]
    assert cards[1]["name"] == "A very long name that was folded"
    assert cards[1]["numbers"][0] == {"label": "home", "number": "+44 20 7946 0958"}
    assert cards[2]["name"] == "Jürgen Müller" and cards[2]["numbers"][0]["label"] == "mobile"


def test_parse_vcard_bad_input():
    assert contacts_io.parse_vcard("") == ([], 0)
    assert contacts_io.parse_vcard("garbage\x00\x01 no card") == ([], 0)
    cards, skipped = contacts_io.parse_vcard(
        "BEGIN:VCARD\nFN:No Number\nEND:VCARD\nBEGIN:VCARD\nTEL:123\nFN:Unterminated"
    )
    assert cards == [] and skipped == 1
    assert contacts_io.decode_bytes("Zoë".encode("cp1252")) == "Zoë"
    assert contacts_io.decode_bytes(b"\xef\xbb\xbfabc") == "abc"


def test_parse_vcard_card_limit():
    big = "BEGIN:VCARD\nFN:x\nTEL:1\nEND:VCARD\n" * (contacts_io.MAX_CARDS + 1)
    with pytest.raises(ValueError):
        contacts_io.parse_vcard(big)


def test_parse_csv_header_and_delimiters():
    text = "First Name;Last Name;Mobile Phone;Work Phone\nAda;Lovelace;0151 1;0151 2\nNo;Num;;\n"
    rows, skipped, info = contacts_io.parse_csv(text)
    assert skipped == 1 and rows[0]["name"] == "Ada Lovelace"
    assert [(n["label"], n["number"]) for n in rows[0]["numbers"]] == [("mobile", "0151 1"), ("work", "0151 2")]
    assert info["headers"][0] == "First Name"
    rows, _, _ = contacts_io.parse_csv('Name,Number,Label\n"Doe, John",1234567,work\n')
    assert rows[0]["name"] == "Doe, John" and rows[0]["numbers"][0]["label"] == "work"
    rows, _, _ = contacts_io.parse_csv("Bob\t+49 30 123456\nEve\t999\n")  # no header
    assert [r["name"] for r in rows] == ["Bob", "Eve"]


def test_export_escaping_and_folding():
    c = {
        "name": "A;B,C\\D",
        "company": "",
        "notes": "x\ny" + "é" * 80,
        "numbers": [{"label": "sip", "number": "bob@pbx.example.com"}],
    }
    out = contacts_io.to_vcard([c])
    assert "FN:A\\;B\\,C\\\\D" in out and "TEL;TYPE=VOICE:sip:bob@pbx.example.com" in out
    assert all(len(ln.encode()) <= 75 for ln in out.split("\r\n"))
    back, _ = contacts_io.parse_vcard(out)
    assert back[0]["name"] == c["name"] and back[0]["notes"] == c["notes"]
    row = {"name": "=cmd()", "company": "", "notes": "", "numbers": [{"label": "mobile", "number": "+1 555"}]}
    csv_out = contacts_io.to_csv([row])
    assert "'=cmd()" in csv_out and ",+1 555," in csv_out


# ---- API ---------------------------------------------------------------------------------------


async def test_parse_endpoint_and_import_flow(make_user):
    c = await make_user("imp1")
    rev0 = (await c.get("/api/contacts")).headers["etag"]
    r = await c.post("/api/contacts/parse", content=VCF.encode())
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["format"] == "vcard" and len(j["contacts"]) == 3 and not any(x["duplicate"] for x in j["contacts"])
    r = await c.post("/api/contacts/import", json={"contacts": j["contacts"]})
    assert r.json() == {"created": 3, "duplicates": 0, "invalid": 0}
    etag = (await c.get("/api/contacts")).headers["etag"]
    assert etag != rev0  # revision bumped by the import
    assert (await c.get("/api/contacts", headers={"If-None-Match": etag})).status_code == 304
    # same file again: all duplicates (formatting differences do not matter)
    j2 = (await c.post("/api/contacts/parse", content=VCF.encode())).json()
    assert all(x["duplicate"] for x in j2["contacts"])
    r = await c.post("/api/contacts/import", json={"contacts": j2["contacts"], "skip_duplicates": True})
    assert r.json()["created"] == 0 and r.json()["duplicates"] == 3
    assert (await c.get("/api/contacts", headers={"If-None-Match": etag})).status_code == 304  # no write, no bump
    assert len((await c.get("/api/contacts")).json()) == 3


async def test_import_dry_run_invalid_and_intra_batch_dupes(make_user):
    c = await make_user("imp2")
    items = [
        {"name": "A", "numbers": [{"label": "work", "number": "5551234567"}]},
        {"name": "A again", "numbers": [{"label": "mobile", "number": "+1 555 123 4567"}]},  # same tail
        {"name": "Bad", "numbers": [{"label": "mobile", "number": "not a number!"}]},
        {"name": "", "numbers": []},
        {"name": "x\x00y", "numbers": [{"label": "nonsense", "number": "42"}]},
    ]
    r = await c.post("/api/contacts/import", json={"contacts": items, "dry_run": True})
    j = r.json()
    assert j["would_create"] == 3 and j["duplicates"] == 1 and j["invalid"] == 2
    assert (await c.get("/api/contacts")).json() == []  # nothing stored
    r = await c.post("/api/contacts/import", json={"contacts": items})
    assert r.json() == {"created": 3, "duplicates": 1, "invalid": 2}
    names = {x["name"]: x for x in (await c.get("/api/contacts")).json()}
    assert names["xy"]["numbers"][0]["label"] == "other"


async def test_import_limits(make_user):
    c = await make_user("imp3")
    too_many = [{"name": f"n{i}", "numbers": [{"number": str(1000 + i)}]} for i in range(1001)]
    assert (await c.post("/api/contacts/import", json={"contacts": too_many})).status_code == 422
    r = await c.post("/api/contacts/parse", content=b"x" * (contacts_io.MAX_BYTES + 1))
    assert r.status_code == 413
    assert (await c.post("/api/contacts/parse", content=b"nothing useful here")).status_code == 400
    assert (await c.post("/api/contacts/parse", content=b"")).status_code == 400
    many = "BEGIN:VCARD\nFN:x\nTEL:1\nEND:VCARD\n" * (contacts_io.MAX_CARDS + 1)
    assert (await c.post("/api/contacts/parse", content=many.encode())).status_code == 400


async def test_export_only_own_and_import_is_per_user(make_user):
    a, b = await make_user("exp_a"), await make_user("exp_b")
    await a.post("/api/contacts/import", json={"contacts": [{"name": "Only A", "numbers": [{"number": "111"}]}]})
    await b.post("/api/contacts/import", json={"contacts": [{"name": "Only B", "numbers": [{"number": "111"}]}]})
    assert len((await b.get("/api/contacts")).json()) == 1  # same number in another user's book is no duplicate
    r = await a.get("/api/contacts/export.vcf")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    assert "Only A" in r.text and "Only B" not in r.text
    r = await b.get("/api/contacts/export.csv")
    assert "Only B" in r.text and "Only A" not in r.text and r.headers["content-type"].startswith("text/csv")


def test_quoted_printable_soft_breaks_parse_in_linear_time():
    import time

    from backend.contacts_io import parse_vcard

    text = "BEGIN:VCARD\nFN:A\nTEL:123\nNOTE;ENCODING=QUOTED-PRINTABLE:a=\n" + "aaaaaaa=\n" * 120_000 + "a\nEND:VCARD\n"
    assert len(text) > 1_000_000
    t = time.perf_counter()
    cards, _ = parse_vcard(text)
    assert time.perf_counter() - t < 2 and cards and cards[0]["name"] == "A"
    folded = "BEGIN:VCARD\nFN:A\nTEL:123\nNOTE:x\n" + " y\n" * 400_000 + "END:VCARD\n"
    t = time.perf_counter()
    parse_vcard(folded)
    assert time.perf_counter() - t < 2
