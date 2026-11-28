"""Tiny read-only CardDAV fixture for E2E. Stdlib only.

For the integrator's shared fixtures server: `from carddav import PREFIXES, handle`, then route any request whose path
starts with one of PREFIXES to `handle(method, path, headers, body) -> (status, headers, body)`.
Standalone (plain HTTP, local debugging only): `python carddav.py [port]`.

Users alice and bob, password `demo-pass`. Bob's address book is /dav/bob/contacts/ (also found via /dav/bob/,
/.well-known/carddav and `/`). It has "Dora CardDAV" with number 1001 (alice's demo extension), so a call from alice
shows that name.
"""

import base64
import hashlib
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PREFIXES = ("/dav/", "/.well-known/carddav")
PASSWORD = "demo-pass"
NS = 'xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:carddav" xmlns:cs="http://calendarserver.org/ns/"'
CARDS = {
    "bob": {
        "dora.vcf": ("Dora CardDAV", "1001", "Fixture Co"),
        "eli.vcf": ("Eli Fixture", "+1 555 010 0002", ""),
    },
    "alice": {"gus.vcf": ("Gus Remote", "+1 555 010 0003", "")},
}


def _vcard(name: str, tel: str, org: str) -> str:
    org_line = f"ORG:{org}\r\n" if org else ""
    return f"BEGIN:VCARD\r\nVERSION:3.0\r\nFN:{name}\r\n{org_line}TEL;TYPE=CELL:{tel}\r\nEND:VCARD\r\n"


def _etag(user: str, f: str) -> str:
    return '"' + hashlib.sha1(repr((user, f, CARDS[user][f])).encode()).hexdigest()[:10] + '"'


def _resp(href: str, props: str, status: str = "200 OK") -> str:
    return (
        f"<d:response><d:href>{href}</d:href><d:propstat><d:prop>{props}</d:prop>"
        f"<d:status>HTTP/1.1 {status}</d:status></d:propstat></d:response>"
    )


def _multi(inner: str, extra: str = "") -> tuple[int, dict, bytes]:
    body = f'<?xml version="1.0"?><d:multistatus {NS}>{inner}{extra}</d:multistatus>'
    return 207, {"Content-Type": "application/xml; charset=utf-8"}, body.encode()


def _user_of(headers: dict) -> str | None:
    h = headers.get("authorization", "")
    if not h.startswith("Basic "):
        return None
    try:
        user, _, pw = base64.b64decode(h[6:]).decode().partition(":")
    except Exception:
        return None
    return user if user in CARDS and pw == PASSWORD else None


def handle(method: str, path: str, headers: dict, body: bytes) -> tuple[int, dict, bytes]:
    headers = {k.lower(): v for k, v in headers.items()}
    user = _user_of(headers)
    if user is None:
        return 401, {"WWW-Authenticate": 'Basic realm="fixtures"'}, b""
    home, book = f"/dav/{user}/", f"/dav/{user}/contacts/"
    if path in ("/", "/dav/", "/.well-known/carddav", "/dav"):
        return _multi(_resp(path, f"<d:current-user-principal><d:href>{home}</d:href></d:current-user-principal>"))
    if not path.startswith(home):
        return 404, {}, b""  # other users' books do not exist for this login
    text = body.decode("utf-8", "replace")
    if method == "PROPFIND":
        if path == home:
            return _multi(
                _resp(home, f"<c:addressbook-home-set><d:href>{home}</d:href></c:addressbook-home-set>")
                + _resp(book, "<d:resourcetype><d:collection/><c:addressbook/></d:resourcetype>")
            )
        if path == book:
            return _multi(
                _resp(book, "<d:resourcetype><d:collection/><c:addressbook/></d:resourcetype>"
                      "<cs:getctag>ctag-1</cs:getctag><d:sync-token>tok-1</d:sync-token>")
            )  # fmt: skip
    if method == "GET" and path.startswith(book):
        f = path[len(book) :]
        if f in CARDS[user]:
            return 200, {"Content-Type": "text/vcard"}, _vcard(*CARDS[user][f]).encode()
    if method == "REPORT" and path == book:
        etags = lambda f: f"<d:getetag>{_etag(user, f)}</d:getetag>"  # noqa: E731
        if "addressbook-multiget" in text:
            want = re.findall(r"<(?:\w+:)?href>([^<]+)</(?:\w+:)?href>", text)
            rs = "".join(
                _resp(book + f, etags(f) + f"<c:address-data>{_vcard(*CARDS[user][f])}</c:address-data>")
                for f in CARDS[user]
                if book + f in want
            )
            return _multi(rs)
        rs = "".join(_resp(book + f, etags(f)) for f in CARDS[user])
        if "sync-collection" in text:
            return _multi(rs, "<d:sync-token>tok-1</d:sync-token>")
        if "addressbook-query" in text:
            return _multi(rs)
    return 404, {}, b""


class _H(BaseHTTPRequestHandler):
    def _go(self):
        n = int(self.headers.get("Content-Length") or 0)
        st, hd, body = handle(self.command, self.path.split("?")[0], dict(self.headers), self.rfile.read(n))
        self.send_response(st)
        for k, v in hd.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_PROPFIND = do_REPORT = _go


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", int(sys.argv[1]) if len(sys.argv) > 1 else 8080), _H).serve_forever()
