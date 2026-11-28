"""One small process serving every directory fixture for the E2E run (about 30 MB).

- CardDAV over HTTPS on :8443 (carddav.py), certificate for the name `fixtures`
- LDAP with StartTLS on :3389 and LDAPS on :6636 (ldap_fixture.py)

At start it generates a throwaway CA-style certificate and writes it to $CA_DIR/ca.pem (shared volume), so the app
can trust it through CARDDAV_CA_PEM / LDAP_CA_PEM. Nothing here is meant for anything but tests.
"""

import os
import ssl
import sys
import tempfile
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import carddav  # noqa: E402
import ldap_fixture  # noqa: E402


def main() -> None:
    host = os.environ.get("FIXTURES_HOST", "fixtures")
    cert, key = ldap_fixture.make_selfsigned([host, "localhost"])
    ca_dir = Path(os.environ.get("CA_DIR", "/ca"))
    ca_dir.mkdir(parents=True, exist_ok=True)
    (ca_dir / "ca.pem").write_bytes(cert)

    ldap_fixture.LdapFixture(("0.0.0.0", 3389), cert_pem=cert, key_pem=key).start()  # noqa: S104
    ldap_fixture.LdapFixture(("0.0.0.0", 6636), cert_pem=cert, key_pem=key, implicit_tls=True).start()  # noqa: S104

    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "c.pem").write_bytes(cert)
        (Path(d) / "k.pem").write_bytes(key)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(Path(d) / "c.pem", Path(d) / "k.pem")
    srv = ThreadingHTTPServer(("0.0.0.0", 8443), carddav._H)  # noqa: S104
    srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    print("fixtures: carddav https://:8443, ldap :3389 (StartTLS) :6636 (LDAPS)", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
