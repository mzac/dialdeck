"""A tiny LDAP server for tests and the demo fixtures container, built on backend/ldapmin's BER codec.

Serves a handful of entries; supports simple bind, search (and / or / not / equality / substrings / present, size
limit), StartTLS and LDAPS (when given a certificate) and unbind. Not a real directory: read-only, in-memory.

    python ldap_fixture.py [--plain 3389] [--ldaps 6636] [--cert cert.pem --key key.pem]

Without --cert a self-signed certificate is generated (needs `cryptography`); with --write-ca PATH the certificate is
also written there, so a client can trust it via LDAP_CA_PEM. Integrator: `demo/fixtures/server.py` can import
`LdapFixture` and start it next to the CardDAV fixture. Defaults: bind `cn=reader,dc=example,dc=com` / `reader-pass`,
base `ou=people,dc=example,dc=com`.
"""

from __future__ import annotations

import argparse
import socket
import socketserver
import ssl
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend import ldapmin as L  # noqa: E402

BASE = "ou=people,dc=example,dc=com"
BIND_DN, BIND_PW = "cn=reader,dc=example,dc=com", "reader-pass"

ENTRIES: list[dict[str, list[str]]] = [
    {"cn": ["Ed LDAP"], "sn": ["LDAP"], "telephoneNumber": ["+1 555 0104"], "mobile": ["1004"], "uid": ["ed"]},
    {"cn": ["Edith Directory"], "sn": ["Directory"], "telephoneNumber": ["1005"], "uid": ["edith"]},
    {
        "cn": ["Frank Fixture"],
        "sn": ["Fixture"],
        "telephoneNumber": ["(555) 010-0106"],
        "mobile": ["1006"],
        "uid": ["frank"],
    },
    {"cn": ["Grace Nonumber"], "sn": ["Nonumber"], "uid": ["grace"]},
]
for _e in ENTRIES:
    _e["objectClass"] = ["top", "person", "inetOrgPerson"]
    _e["dn"] = [f"uid={_e['uid'][0]},{BASE}"]


def make_selfsigned(hosts: list[str]) -> tuple[bytes, bytes]:
    """-> (cert_pem, key_pem) for the given DNS names / IPs (needs `cryptography`)."""
    import datetime
    import ipaddress

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, hosts[0])])
    sans: list[x509.GeneralName] = []
    for h in hosts:
        try:
            sans.append(x509.IPAddress(ipaddress.ip_address(h)))
        except ValueError:
            sans.append(x509.DNSName(h))
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=30))
        .add_extension(x509.SubjectAlternativeName(sans), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    return (
        cert.public_bytes(serialization.Encoding.PEM),
        key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()),
    )


# ---- filter evaluation over decoded BER ------------------------------------------------------------------------------


def _vals(entry: dict[str, list[str]], attr: bytes) -> list[str]:
    key = attr.decode().lower()
    for k, v in entry.items():
        if k.lower() == key:
            return [s.lower() for s in v]
    return []


def matches(f: L.Node, entry: dict[str, list[str]]) -> bool:
    t = f.tag
    if t == 0xA0:
        return all(matches(c, entry) for c in f.children)
    if t == 0xA1:
        return any(matches(c, entry) for c in f.children)
    if t == 0xA2:
        return not matches(f.children[0], entry)
    if t == 0x87:
        return bool(_vals(entry, f.value))
    if t == 0xA3:
        want = f.children[1].value.decode().lower()
        return want in _vals(entry, f.children[0].value)
    if t == 0xA4:
        subs = f.children[1].children
        for v in _vals(entry, f.children[0].value):
            pos, ok = 0, True
            for i, s in enumerate(subs):
                piece = s.value.decode().lower()
                if s.tag == 0x80:
                    ok = v.startswith(piece)
                    pos = len(piece)
                elif s.tag == 0x81:
                    j = v.find(piece, pos)
                    ok = j >= 0
                    pos = j + len(piece)
                else:
                    ok = v.endswith(piece) and len(v) - len(piece) >= pos
                if not ok:
                    break
            if ok:
                return True
        return False
    return False  # >=, <= and anything else: no match


def _result(msg_id: int, tag: int, code: int = 0, text: str = "") -> bytes:
    return L.message(msg_id, L.enc_seq(L.enc_int(code, L.T_ENUM), L.enc_octets(""), L.enc_octets(text), tag=tag))


class Handler(socketserver.BaseRequestHandler):
    server: "LdapFixture"

    def _read(self, sock) -> L.Node | None:
        def exact(n: int) -> bytes:
            buf = b""
            while len(buf) < n:
                chunk = sock.recv(n - len(buf))
                if not chunk:
                    raise EOFError
                buf += chunk
            return buf

        head = exact(2)
        n = head[1] & 0x7F if head[1] & 0x80 else 0
        if n:
            head += exact(n)
        length = head[1] if not n else int.from_bytes(head[2:], "big")
        return L.decode(head + exact(length))

    def handle(self) -> None:
        sock = self.request
        try:
            if self.server.ldaps_ctx and self.server.implicit_tls:
                sock = self.server.ldaps_ctx.wrap_socket(sock, server_side=True)
            sock.settimeout(10)
            bound = False
            while True:
                pdu = self._read(sock)
                mid, op = pdu.children[0].int(), pdu.children[1]
                if op.tag == L.APP_UNBIND:
                    return
                if op.tag == L.APP_EXT_REQ:
                    if self.server.ldaps_ctx and not self.server.implicit_tls:
                        sock.sendall(_result(mid, L.APP_EXT_RES))
                        sock = self.server.ldaps_ctx.wrap_socket(sock, server_side=True)
                    else:
                        sock.sendall(_result(mid, L.APP_EXT_RES, 2, "StartTLS not available"))
                elif op.tag == L.APP_BIND_REQ:
                    dn, pw = op.children[1].value.decode(), op.children[2].value.decode()
                    ok = (dn, pw) == (BIND_DN, BIND_PW) or (not dn and not pw)
                    bound = ok
                    sock.sendall(_result(mid, L.APP_BIND_RES, 0 if ok else 49, "" if ok else "invalid credentials"))
                elif op.tag == L.APP_SEARCH_REQ:
                    if not bound:
                        sock.sendall(_result(mid, L.APP_SEARCH_DONE, 50, "bind first"))
                        continue
                    size = op.children[3].int()
                    sent = 0
                    for e in ENTRIES:
                        if not matches(op.children[6], e):
                            continue
                        if size and sent >= size:
                            sock.sendall(_result(mid, L.APP_SEARCH_DONE, 4))
                            break
                        attrs = [
                            L.enc_seq(L.enc_octets(k), L.enc_seq(*[L.enc_octets(v) for v in vs], tag=L.T_SET))
                            for k, vs in e.items()
                            if k != "dn"
                        ]
                        sock.sendall(
                            L.message(
                                mid, L.enc_seq(L.enc_octets(e["dn"][0]), L.enc_seq(*attrs), tag=L.APP_SEARCH_ENTRY)
                            )
                        )
                        sent += 1
                    else:
                        sock.sendall(_result(mid, L.APP_SEARCH_DONE))
        except (EOFError, OSError, L.LdapError, ssl.SSLError):
            return


class LdapFixture(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        addr=("127.0.0.1", 0),
        *,
        cert_pem: bytes | None = None,
        key_pem: bytes | None = None,
        implicit_tls: bool = False,
    ):
        super().__init__(addr, Handler)
        self.implicit_tls = implicit_tls
        self.ldaps_ctx: ssl.SSLContext | None = None
        if cert_pem and key_pem:
            d = Path(tempfile.mkdtemp(prefix="ldapfx-"))
            (d / "c.pem").write_bytes(cert_pem)
            (d / "k.pem").write_bytes(key_pem)
            self.ldaps_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            self.ldaps_ctx.load_cert_chain(d / "c.pem", d / "k.pem")

    @property
    def port(self) -> int:
        return self.server_address[1]

    def start(self) -> "LdapFixture":
        threading.Thread(target=self.serve_forever, daemon=True).start()
        return self

    def stop(self) -> None:
        self.shutdown()
        self.server_close()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")  # noqa: S104
    ap.add_argument("--plain", type=int, default=3389, help="ldap:// port (StartTLS available)")
    ap.add_argument("--ldaps", type=int, default=6636)
    ap.add_argument("--cert")
    ap.add_argument("--key")
    ap.add_argument("--hostname", default="fixtures", help="name in the generated certificate")
    ap.add_argument("--write-ca", help="write the (self-signed) certificate here for LDAP_CA_PEM")
    a = ap.parse_args()
    if a.cert and a.key:
        cert, key = Path(a.cert).read_bytes(), Path(a.key).read_bytes()
    else:
        cert, key = make_selfsigned([a.hostname, "localhost"])
    if a.write_ca:
        Path(a.write_ca).write_bytes(cert)
    LdapFixture((a.host, a.plain), cert_pem=cert, key_pem=key).start()
    LdapFixture((a.host, a.ldaps), cert_pem=cert, key_pem=key, implicit_tls=True).start()
    print(f"ldap fixture: ldap://:{a.plain} (StartTLS) ldaps://:{a.ldaps}", flush=True)
    threading.Event().wait()


if __name__ == "__main__":
    main()
