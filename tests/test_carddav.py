"""CardDAV sync against an in-process fake server (netguard.fetch is replaced; netguard has its own tests)."""

import pytest

from backend import carddav, netguard
from backend.api import carddav as carddav_api
from backend.main import app
from backend.netguard import Response

if not any(getattr(r, "path", "").startswith("/api/carddav") for r in app.routes):
    app.include_router(carddav_api.router)

NS = 'xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:carddav" xmlns:cs="http://calendarserver.org/ns/"'
BOOK = "/dav/bob/contacts/"


def vcard(name, tel):
    return f"BEGIN:VCARD\r\nVERSION:3.0\r\nFN:{name}\r\nORG:ACME\r\nTEL;TYPE=CELL:{tel}\r\nEND:VCARD\r\n"


class FakeDav:
    def __init__(self):
        self.cards = {BOOK + "a.vcf": ("e1", vcard("Dora CardDAV", "+1 555 010 0001")),
                      BOOK + "b.vcf": ("e2", vcard("Eli Remote", "555-010-0002"))}  # fmt: skip
        self.token = 1
        self.log: list[tuple[str, str]] = []
        self.sync_support = True
        self.doctype = False
        self.fail_status = 0
        self.gone: list[str] = []

    def change(self, href, name=None, tel="5550100003"):
        et = f"e{self.token + 10}"
        self.cards[href] = (et, vcard(name or "New", tel))
        self.token += 1

    def remove(self, href):
        del self.cards[href]
        self.gone.append(href)
        self.token += 1

    def resp(self, status, body):
        if self.doctype:
            body = '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]>' + body
        return Response(status, {}, body.encode(), "")

    async def __call__(self, url, *, method, headers, body, max_bytes, purpose, ca_pem=None, **kw):
        assert purpose == "carddav" and headers["Authorization"].startswith("Basic ")
        body = (body or b"").decode()
        path = url.split("//", 1)[1].split("/", 1)[1]
        path = "/" + path
        self.log.append((method, path))
        if self.fail_status:
            return Response(self.fail_status, {}, b"", url)
        if method == "PROPFIND":
            if path in ("/", "/.well-known/carddav"):
                return self.resp(
                    207,
                    f"<d:multistatus {NS}><d:response><d:href>{path}</d:href><d:propstat><d:prop>"
                    f"<d:current-user-principal><d:href>/dav/bob/</d:href></d:current-user-principal>"
                    f"</d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response></d:multistatus>",
                )
            if path == "/dav/bob/":
                return self.resp(
                    207,
                    f"<d:multistatus {NS}><d:response><d:href>{path}</d:href><d:propstat><d:prop>"
                    f"<c:addressbook-home-set><d:href>/dav/bob/</d:href></c:addressbook-home-set>"
                    f"</d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>"
                    f"<d:response><d:href>{BOOK}</d:href><d:propstat><d:prop><d:resourcetype><d:collection/><c:addressbook/></d:resourcetype>"
                    f"</d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response></d:multistatus>",
                )
            if path == BOOK:
                return self.resp(
                    207,
                    f"<d:multistatus {NS}><d:response><d:href>{BOOK}</d:href><d:propstat><d:prop>"
                    f"<d:resourcetype><c:addressbook/></d:resourcetype><cs:getctag>ct{self.token}</cs:getctag>"
                    f"</d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response></d:multistatus>",
                )
            return Response(404, {}, b"", url)
        assert path == BOOK
        if "sync-collection" in body:
            if not self.sync_support:
                return Response(501, {}, b"", url)
            seen = "<d:sync-token>tok-" in body
            rs = ""
            for h, (et, _) in self.cards.items():
                if not seen or et not in ("e1", "e2"):
                    rs += f'<d:response><d:href>{h}</d:href><d:propstat><d:prop><d:getetag>"{et}"</d:getetag></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>'
            if seen:
                for h in self.gone:
                    rs += f"<d:response><d:href>{h}</d:href><d:status>HTTP/1.1 404 Not Found</d:status></d:response>"
            return self.resp(
                207, f"<d:multistatus {NS}>{rs}<d:sync-token>tok-{self.token}</d:sync-token></d:multistatus>"
            )
        if "addressbook-query" in body:
            rs = f"<d:response><d:href>{BOOK}</d:href><d:propstat><d:prop><d:resourcetype/></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>"
            for h, (et, _) in self.cards.items():
                rs += f'<d:response><d:href>{h}</d:href><d:propstat><d:prop><d:getetag>"{et}"</d:getetag></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>'
            return self.resp(207, f"<d:multistatus {NS}>{rs}</d:multistatus>")
        if "addressbook-multiget" in body:
            rs = ""
            for h, (et, vc) in self.cards.items():
                if f"<d:href>{h}</d:href>" in body:
                    rs += (
                        f'<d:response><d:href>{h}</d:href><d:propstat><d:prop><d:getetag>"{et}"</d:getetag>'
                        f"<c:address-data>{vc}</c:address-data></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>"
                    )
            self.multiget_count = getattr(self, "multiget_count", 0) + 1
            return self.resp(207, f"<d:multistatus {NS}>{rs}</d:multistatus>")
        return Response(400, {}, b"", url)


@pytest.fixture
def dav(monkeypatch):
    f = FakeDav()
    monkeypatch.setattr(netguard, "fetch", f)
    monkeypatch.setattr(carddav_api, "SYNC_COOLDOWN", 0.0)
    return f


def acct(url="https://dav.example.com" + BOOK, **kw):
    return {"label": "Work", "url": url, "username": "bob", "password": "app-pass-123", **kw}


async def add_and_sync(c, **kw):
    a = (await c.post("/api/carddav/accounts", json=acct(**kw))).json()
    r = await c.post(f"/api/carddav/accounts/{a['id']}/sync")
    assert r.status_code == 200, r.text
    return r.json()


async def test_initial_sync_and_cards(make_user, dav):
    c = await make_user("cdu1")
    a = await add_and_sync(c)
    assert a["last_error"] == "" and a["card_count"] == 2 and a["last_sync_at"]
    r = await c.get("/api/carddav/cards")
    cards = r.json()
    assert [x["name"] for x in cards] == ["Dora CardDAV", "Eli Remote"]
    assert cards[0]["numbers"][0] == {"label": "mobile", "number": "+15550100001", "digits": "15550100001"}
    assert cards[0]["badge"] == "Work" and cards[0]["source"] == "carddav"
    assert (await c.get("/api/carddav/cards", headers={"If-None-Match": r.headers["etag"]})).status_code == 304


async def test_password_never_returned(make_user, dav):
    c = await make_user("cdu2")
    r = await c.post("/api/carddav/accounts", json=acct())
    assert "app-pass-123" not in r.text and r.json()["has_password"] is True
    assert "secret_ciphertext" not in r.text
    await add_and_sync(c, label="Two")
    assert "app-pass-123" not in (await c.get("/api/carddav/accounts")).text


async def test_incremental_token_and_deletes(make_user, dav):
    c = await make_user("cdu3")
    a = await add_and_sync(c)
    dav.change(BOOK + "c.vcf", "Frank New", "5550100003")
    dav.remove(BOOK + "b.vcf")
    dav.log.clear()
    dav.multiget_count = 0
    r = await c.post(f"/api/carddav/accounts/{a['id']}/sync")
    assert r.json()["last_error"] == "" and r.json()["card_count"] == 2
    assert [x["name"] for x in (await c.get("/api/carddav/cards")).json()] == ["Dora CardDAV", "Frank New"]
    assert dav.multiget_count == 1 and not any(m == "PROPFIND" for m, _ in dav.log)  # token path, no rediscovery


async def test_fallback_ctag_and_etag_diff(make_user, dav):
    dav.sync_support = False
    c = await make_user("cdu4")
    a = await add_and_sync(c)
    assert a["card_count"] == 2
    dav.log.clear()
    await c.post(f"/api/carddav/accounts/{a['id']}/sync")  # same ctag: no REPORT at all
    assert [m for m, _ in dav.log].count("REPORT") == 1  # only the failed sync-collection probe
    dav.change(BOOK + "a.vcf", "Dora Renamed", "5550100001")
    dav.remove(BOOK + "b.vcf")
    r = await c.post(f"/api/carddav/accounts/{a['id']}/sync")
    assert r.json()["card_count"] == 1
    assert [x["name"] for x in (await c.get("/api/carddav/cards")).json()] == ["Dora Renamed"]


async def test_discovery_from_root(make_user, dav):
    c = await make_user("cdu5")
    a = await add_and_sync(c, url="https://dav.example.com")
    assert a["last_error"] == "" and a["card_count"] == 2
    assert dav.log[0] == ("PROPFIND", "/.well-known/carddav")
    assert sum(1 for m, _ in dav.log if m == "PROPFIND") <= 4


async def test_doctype_refused(make_user, dav):
    dav.doctype = True
    c = await make_user("cdu6")
    a = await add_and_sync(c)
    assert "DTD" in a["last_error"] and a["card_count"] == 0
    with pytest.raises(carddav.DavError):
        carddav.parse_xml(b'<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol">]><a>&lol;</a>')
    with pytest.raises(carddav.DavError):
        carddav.parse_xml("<!DOCTYPE a><a/>".encode("utf-16"))


async def test_errors_surface(make_user, dav, monkeypatch):
    c = await make_user("cdu7")
    dav.fail_status = 401
    a = await add_and_sync(c)
    assert "sign-in refused" in a["last_error"]

    async def blocked(*a, **k):
        raise netguard.NetguardError("'dav.example.com:443' is not on the admin's allowed outbound hosts list")

    monkeypatch.setattr(netguard, "fetch", blocked)
    r = await c.post(f"/api/carddav/accounts/{a['id']}/sync")
    assert "not on the admin" in r.json()["last_error"]


async def test_cross_user_404_and_limits(make_user, dav):
    a, b = await make_user("cda"), await make_user("cdb")
    acc = await add_and_sync(a)
    for m, p in (("put", ""), ("delete", ""), ("post", "/sync")):
        r = await getattr(b, m)(f"/api/carddav/accounts/{acc['id']}{p}", **({"json": acct()} if m == "put" else {}))
        assert r.status_code == 404
    assert (await b.get("/api/carddav/accounts")).json()["accounts"] == []
    assert (await b.get("/api/carddav/cards")).json() == []
    for i in range(2):
        assert (await a.post("/api/carddav/accounts", json=acct(label=f"x{i}"))).status_code == 201
    assert (await a.post("/api/carddav/accounts", json=acct(label="four"))).status_code == 409


async def test_update_keeps_password_and_delete_cleans(make_user, dav):
    c = await make_user("cdu8")
    a = await add_and_sync(c)
    r = await c.put(f"/api/carddav/accounts/{a['id']}", json=acct(label="Renamed", password=""))
    assert r.json()["label"] == "Renamed" and r.json()["has_password"] is True and r.json()["card_count"] == 2
    await c.post(f"/api/carddav/accounts/{a['id']}/sync")
    assert (await c.delete(f"/api/carddav/accounts/{a['id']}")).status_code == 204
    assert (await c.get("/api/carddav/cards")).json() == []


async def test_validation(make_user, dav):
    c = await make_user("cdu9")
    assert (await c.post("/api/carddav/accounts", json=acct(url="ftp://x/"))).status_code == 422
    assert (await c.post("/api/carddav/accounts", json=acct(url="https://u:p@dav.example.com/"))).status_code == 422


async def test_lookup_name(make_user, dav, app):
    from backend import database

    c = await make_user("cdu10")
    await add_and_sync(c)
    async with database.SessionLocal() as db:
        from sqlalchemy import select

        from backend.models import User

        uid = await db.scalar(select(User.id).where(User.username == "cdu10"))
        assert await carddav.lookup_name(db, uid, "+1 (555) 010-0001") == "Dora CardDAV"
        assert await carddav.lookup_name(db, uid, "5550109999") is None


async def test_demo_fixture_server_roundtrip(make_user, monkeypatch):
    """The E2E fixture (demo/fixtures/carddav.py) is a valid server for this client."""
    import importlib.util
    from pathlib import Path

    path = Path(__file__).parent.parent / "demo/fixtures/carddav.py"
    spec = importlib.util.spec_from_file_location("fx_carddav", path)
    fx = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fx)

    async def fake(url, *, method, headers, body, **kw):
        st, hd, b = fx.handle(method, "/" + url.split("//", 1)[1].split("/", 1)[1], headers, body or b"")
        return Response(st, hd, b, url)

    monkeypatch.setattr(netguard, "fetch", fake)
    monkeypatch.setattr(carddav_api, "SYNC_COOLDOWN", 0.0)
    c = await make_user("cdfix")
    url = "https://fixtures:8443/dav/bob/"
    r = await c.post("/api/carddav/accounts", json=acct(url=url, username="bob", password="demo-pass"))
    r = await c.post(f"/api/carddav/accounts/{r.json()['id']}/sync")
    assert r.json()["last_error"] == "" and r.json()["card_count"] == 2
    names = {x["name"]: x for x in (await c.get("/api/carddav/cards")).json()}
    assert names["Dora CardDAV"]["numbers"][0]["digits"] == "1001"


def test_element_bomb_is_refused():
    body = b'<d:multistatus xmlns:d="DAV:">' + b"<a/>" * 250_000 + b"</d:multistatus>"
    assert len(body) < carddav.MAX_PROPFIND
    with pytest.raises(carddav.DavError, match="oversized"):
        carddav.parse_xml(body)
    assert carddav.parse_xml(b'<d:multistatus xmlns:d="DAV:"><d:response/></d:multistatus>').tag == "{DAV:}multistatus"


def test_origin_normalises_default_ports():
    from urllib.parse import urlsplit

    o = lambda u: carddav._origin(urlsplit(u))  # noqa: E731
    assert o("https://h.example") == o("https://H.example:443/x")
    assert o("http://h.example") == o("http://h.example:80")
    assert o("https://h.example") != o("https://h.example:8443")


async def test_multiget_ignores_unrequested_hrefs(make_user, dav, monkeypatch):
    extra = BOOK + "evil.vcf"
    orig = dav.__call__.__func__

    async def padded(url, **kw):
        r = await orig(dav, url, **kw)
        if "addressbook-multiget" in kw["body"].decode():
            vc = vcard("Injected", "5559990000")
            more = (
                f'<d:response><d:href>{extra}</d:href><d:propstat><d:prop><d:getetag>"x"</d:getetag>'
                f"<c:address-data>{vc}</c:address-data></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>"
            )
            r = Response(r.status, {}, r.body.replace(b"</d:multistatus>", more.encode() + b"</d:multistatus>"), "")
        return r

    monkeypatch.setattr(netguard, "fetch", padded)
    c = await make_user("cdu_extra")
    a = await add_and_sync(c)
    assert a["card_count"] == 2
    assert "Injected" not in (await c.get("/api/carddav/cards")).text


async def test_card_cap_enforced_on_stored_total(make_user, dav, monkeypatch):
    monkeypatch.setattr(carddav, "MAX_CARDS", 1)
    c = await make_user("cdu_cap")
    a = await add_and_sync(c)
    assert "more than" in a["last_error"] and a["card_count"] == 0


async def test_changing_host_requires_password(make_user, dav):
    c = await make_user("cdu_host")
    a = (await c.post("/api/carddav/accounts", json=acct())).json()
    body = acct(url="https://evil.example.com" + BOOK)
    body.pop("password")
    assert (await c.put(f"/api/carddav/accounts/{a['id']}", json=body)).status_code == 400
    body["url"] = "https://dav.example.com:443" + BOOK  # same host: fine without a password
    assert (await c.put(f"/api/carddav/accounts/{a['id']}", json=body)).status_code == 200
