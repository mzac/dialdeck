"""BER codec, RFC 4515 filters and the connection logic of backend/ldapmin.py (batch H2)."""

import importlib.util
import socket
import threading
import time
from pathlib import Path

import pytest

from backend import ldapmin as L
from backend.ldapmin import LdapError

_spec = importlib.util.spec_from_file_location(
    "ldap_fixture", Path(__file__).resolve().parents[1] / "demo" / "fixtures" / "ldap_fixture.py"
)
fx = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fx)


# ---- BER ---------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("n", [0, 1, 127, 128, 255, 256, 65535, 65536, 2**31 - 1, -1, -128, -129, -32768])
def test_integer_round_trip(n):
    assert L.decode(L.enc_int(n)).int() == n


@pytest.mark.parametrize("n", [0, 1, 127, 128, 255, 256, 70000, 500000])
def test_length_round_trip_and_minimal_encoding(n):
    enc = L.enc_len(n)
    assert (enc[0] < 0x80) == (n < 0x80)
    node = L.decode(L.tlv(L.T_OCTET, b"x" * n))
    assert len(node.value) == n


def test_known_vectors():
    assert L.enc_int(0) == b"\x02\x01\x00"
    assert L.enc_int(128) == b"\x02\x02\x00\x80"
    assert L.enc_int(-129) == b"\x02\x02\xff\x7f"
    assert L.enc_octets("hi") == b"\x04\x02hi"
    assert L.enc_bool(True) == b"\x01\x01\xff"
    assert L.enc_len(300) == b"\x82\x01\x2c"
    # bind request, version 3, anonymous: a well-known 14-byte message
    assert L.bind_request(1, "", "") == bytes.fromhex("300c020101600702010304008000")


def test_nested_structure_round_trip():
    data = L.enc_seq(L.enc_int(7), L.enc_seq(L.enc_octets("a"), L.enc_octets(b"\x00\xff")), L.enc_bool(False))
    n = L.decode(data)
    assert n.children[0].int() == 7
    assert n.children[1].children[1].value == b"\x00\xff"
    assert n.children[2].value == b"\x00"


def test_unicode_values_round_trip():
    n = L.decode(L.enc_octets("Zoë Müller 田中"))
    assert n.value.decode() == "Zoë Müller 田中"


def nest(depth: int) -> bytes:
    data = L.enc_int(1)
    for _ in range(depth):
        data = L.enc_seq(data)
    return data


def test_nesting_limit():
    L.decode(nest(L.MAX_DEPTH - 1))
    with pytest.raises(LdapError, match="deep"):
        L.decode(nest(L.MAX_DEPTH + 1))
    with pytest.raises(LdapError):
        L.decode(nest(5000))  # must not hit Python's recursion limit either


@pytest.mark.parametrize(
    "bad",
    [
        b"",
        b"\x30",
        b"\x30\x05\x02\x01",  # truncated
        b"\x30\x80\x02\x01\x01\x00\x00",  # indefinite
        b"\x30\x85\x00\x00\x00\x00\x01\x00",  # length field > 4 bytes
        b"\x30\x84\xff\xff\xff\xff",  # huge length
        b"\x30\x84\x00\x10\x00\x00" + b"x" * 10,  # > 512 KB declared, short body
        b"\x30\x82\x00\x05\x02\x01\x01\x00\x00",  # non-minimal length encoding
        b"\x1f\x81\x01\x00",  # multi-byte tag
        b"\x04\x01a\x04\x01b",  # trailing bytes
        b"\x30\x03\x02\x05\x01",  # child overruns parent
        b"\x30\x84\x7f\xff\xff\xff",  # 2 GB
    ],
)
def test_malformed_pdus_raise(bad):
    with pytest.raises(LdapError):
        L.decode(bad)


def test_oversize_pdu_rejected():
    with pytest.raises(LdapError):
        L.decode(L.tlv(L.T_OCTET, b"x" * 100) + b"\x00" * (L.MAX_PDU + 100))
    with pytest.raises(LdapError, match="large"):
        L.read_header(b"\x04\x83\x10\x00\x00" + b"\x00", 0)


def test_bad_integer_nodes():
    with pytest.raises(LdapError):
        L.decode(b"\x02\x00").int()
    with pytest.raises(LdapError):
        L.decode(b"\x02\x09" + b"\x01" * 9).int()


# ---- filters -----------------------------------------------------------------------------------------------------


def test_escape_rfc4515():
    assert L.escape_filter_value("a*b(c)d\\e\x00f") == "a\\2ab\\28c\\29d\\5ce\\00f"
    assert L.escape_filter_value("plain Zoë") == "plain Zoë"


def test_equality_filter_bytes():
    assert L.encode_filter("(cn=ab)") == bytes.fromhex("a30a04026364" "00")[:0] + b"\xa3\x08\x04\x02cn\x04\x02ab"
    f = L.decode(L.encode_filter("(cn=ab)"))
    assert f.tag == 0xA3 and f.children[0].value == b"cn" and f.children[1].value == b"ab"


def test_present_substring_and_or_not():
    assert L.decode(L.encode_filter("(mail=*)")).tag == 0x87
    s = L.decode(L.encode_filter("(cn=a*b*c*d)"))
    assert s.tag == 0xA4
    assert [(c.tag, c.value) for c in s.children[1].children] == [
        (0x80, b"a"),
        (0x81, b"b"),
        (0x81, b"c"),
        (0x82, b"d"),
    ]
    mid = L.decode(L.encode_filter("(cn=*ed*)"))
    assert [(c.tag, c.value) for c in mid.children[1].children] == [(0x81, b"ed")]
    f = L.decode(L.encode_filter("(&(a=1)(|(b=2)(!(c=3))))"))
    assert f.tag == 0xA0 and f.children[1].tag == 0xA1 and f.children[1].children[1].tag == 0xA2
    assert L.decode(L.encode_filter("(age>=18)")).tag == 0xA5
    assert L.decode(L.encode_filter("(age<=18)")).tag == 0xA6


def test_escaped_values_decode_to_bytes():
    f = L.decode(L.encode_filter("(cn=a\\2ab\\28\\29\\5c)"))
    assert f.children[1].value == b"a*b()\\"
    f = L.decode(L.encode_filter("(cn=Zo\\c3\\ab)"))
    assert f.children[1].value == "Zoë".encode()


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "cn=a",
        "(cn=a",
        "(cn=a))",
        "(cn)",
        "(=a)",
        "(&)",
        "(|)",
        "(!(a=1)(b=2))",
        "(cn=a(b))",
        "(cn=a\\zz)",
        "(cn=a\\2)",
        "(c n=a)",
        "(cn=*(*)",
        "(&(a=1)",
        "(a=1)(b=2)",
        "(cn=a\x00b)",
        "(" * 50 + "a=1" + ")" * 50,
        "(cn=" + "x" * 3000 + ")",
    ],
)
def test_malformed_filters_raise(bad):
    with pytest.raises(LdapError):
        L.encode_filter(bad)


HOSTILE = [
    "*",
    ")(uid=*",
    "*)(objectClass=*",
    "a)(|(cn=*",
    "\\",
    "\\2a",
    "x\x00y",
    ")",
    "(",
    "*)(|(userPassword=*",
    "))(&(a=*",
    "a*)(!(cn=b",
    "\\29(cn=*",
]


@pytest.mark.parametrize("q", HOSTILE)
def test_filter_injection_is_neutralised(q):
    """Whatever the user types, the template's shape is unchanged: one OR with exactly three substring clauses."""
    template = "(|(cn=*{q}*)(telephoneNumber=*{q}*)(mobile=*{q}*))"
    f = L.decode(L.encode_filter(L.build_filter(template, q)))
    assert f.tag == 0xA1 and len(f.children) == 3
    for c in f.children:
        assert c.tag == 0xA4  # substrings, never a nested boolean or a present filter
        subs = c.children[1].children
        assert len(subs) == 1 and subs[0].tag == 0x81
        assert subs[0].value == q.encode()  # the hostile text is only ever a literal value


def test_injection_cannot_widen_a_and_template():
    f = L.decode(L.encode_filter(L.build_filter("(&(objectClass=person)(cn=*{q}*))", "*)(objectClass=*")))
    assert f.tag == 0xA0 and len(f.children) == 2 and f.children[1].tag == 0xA4


def test_unescaped_template_would_have_been_injectable():
    """Sanity check of the test itself: without escaping the same input changes the filter shape."""
    raw = "(|(cn=*{q}*)(x=*{q}*))".replace("{q}", ")(uid=*")
    assert len(L.decode(L.encode_filter(raw)).children) == 4  # escaping keeps it at 2


# ---- messages ----------------------------------------------------------------------------------------------------


def test_search_request_structure():
    pdu = L.decode(L.search_request(5, "dc=x", "(cn=*a*)", ["cn", "mail"], size_limit=50, time_limit=5))
    assert pdu.children[0].int() == 5
    op = pdu.children[1]
    assert op.tag == L.APP_SEARCH_REQ
    base, scope, deref, size, tlim, types, filt, attrs = op.children
    assert (base.value, scope.int(), deref.int(), size.int(), tlim.int()) == (b"dc=x", 2, 0, 50, 5)
    assert filt.tag == 0xA4 and [a.value for a in attrs.children] == [b"cn", b"mail"]


def test_entry_parsing():
    e = L.enc_seq(
        L.enc_octets("uid=a,dc=x"),
        L.enc_seq(L.enc_seq(L.enc_octets("CN"), L.enc_seq(L.enc_octets("Al"), tag=L.T_SET))),
        tag=L.APP_SEARCH_ENTRY,
    )
    assert L.parse_entry(L.decode(e)) == ("uid=a,dc=x", {"cn": ["Al"]})
    with pytest.raises(LdapError):
        L.parse_entry(L.decode(L.enc_seq(L.enc_octets("x"), tag=L.APP_SEARCH_ENTRY)))


# ---- connection against the fixture server -------------------------------------------------------------------------


@pytest.fixture(scope="module")
def certs():
    pytest.importorskip("cryptography")
    return fx.make_selfsigned(["localhost", "127.0.0.1"])


@pytest.fixture
def starttls_server(certs):
    srv = fx.LdapFixture(cert_pem=certs[0], key_pem=certs[1]).start()
    yield srv
    srv.stop()


@pytest.fixture
def ldaps_server(certs):
    srv = fx.LdapFixture(cert_pem=certs[0], key_pem=certs[1], implicit_tls=True).start()
    yield srv
    srv.stop()


@pytest.fixture
def plain_server():
    srv = fx.LdapFixture().start()
    yield srv
    srv.stop()


def search_ed(conn):
    return conn.search(fx.BASE, "(cn=*ed*)", ["cn", "telephoneNumber"], size_limit=10)


def test_starttls_bind_search(starttls_server, certs):
    with L.Connection("localhost", starttls_server.port, tls="starttls", ca_pem=certs[0].decode()) as c:
        c.bind(fx.BIND_DN, fx.BIND_PW)
        rows = search_ed(c)
    assert sorted(a["cn"][0] for _, a in rows) == ["Ed LDAP", "Edith Directory"]


def test_ldaps_bind_search(ldaps_server, certs):
    with L.Connection("localhost", ldaps_server.port, tls="ldaps", ca_pem=certs[0].decode()) as c:
        c.bind(fx.BIND_DN, fx.BIND_PW)
        assert len(search_ed(c)) == 2


def test_untrusted_certificate_is_refused(starttls_server):
    c = L.Connection("localhost", starttls_server.port, tls="starttls")  # system CAs only
    with pytest.raises(LdapError):
        c.open()


def test_hostname_mismatch_is_refused(starttls_server, certs):
    c = L.Connection(
        "not-localhost.example", starttls_server.port, tls="starttls", ca_pem=certs[0].decode(), connect_ip="127.0.0.1"
    )
    with pytest.raises(LdapError):
        c.open()


def test_plaintext_and_wrong_password(plain_server):
    with L.Connection("127.0.0.1", plain_server.port, tls="none") as c:
        with pytest.raises(LdapError, match="bind failed"):
            c.bind(fx.BIND_DN, "wrong")
    with L.Connection("127.0.0.1", plain_server.port, tls="none") as c:
        with pytest.raises(LdapError, match="unauthenticated"):
            c.bind(fx.BIND_DN, "")
    with L.Connection("127.0.0.1", plain_server.port, tls="none") as c:
        c.bind(fx.BIND_DN, fx.BIND_PW)
        assert len(search_ed(c)) == 2


def test_starttls_refused_by_server(plain_server):
    with pytest.raises(LdapError, match="StartTLS"):
        L.Connection("127.0.0.1", plain_server.port, tls="starttls").open()


def test_size_limit_gives_partial_results(plain_server):
    with L.Connection("127.0.0.1", plain_server.port, tls="none") as c:
        c.bind(fx.BIND_DN, fx.BIND_PW)
        assert len(c.search(fx.BASE, "(objectClass=person)", ["cn"], size_limit=2)) == 2


def test_connection_refused_is_ldaperror():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    with pytest.raises(LdapError):
        L.Connection("127.0.0.1", port, tls="none", timeout=1).open()


class Rogue:
    """A TCP server that answers every connection with `payload`, then optionally stalls."""

    def __init__(self, payload: bytes, stall: bool = False):
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(5)
        self.port = self.sock.getsockname()[1]
        self.payload, self.stall = payload, stall
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        while True:
            try:
                c, _ = self.sock.accept()
            except OSError:
                return
            try:
                c.recv(4096)
                c.sendall(self.payload)
                if self.stall:
                    time.sleep(3)
            except OSError:
                pass
            finally:
                c.close()


@pytest.mark.parametrize(
    "payload",
    [
        b"\x30\x80\x02\x01\x01\x61\x00\x00\x00",  # indefinite length
        b"\x30\x84\xff\xff\xff\xff",  # absurd length
        b"\x30\x05\x02\x01\x01",  # truncated, then EOF
        b"\x00\x01\x02",  # not a sequence
        L.message(
            99, L.enc_seq(L.enc_int(0, L.T_ENUM), L.enc_octets(""), L.enc_octets(""), tag=L.APP_BIND_RES)
        ),  # wrong id
        b"\x30\x0a\x02\x01\x01"
        + L.enc_seq(L.enc_seq(L.enc_seq(L.enc_seq(L.enc_seq(L.enc_seq(L.enc_seq(L.enc_int(1)))))))),
    ],
)
def test_malicious_server_replies_raise_not_hang(payload):
    r = Rogue(payload)
    t0 = time.monotonic()
    with L.Connection("127.0.0.1", r.port, tls="none", timeout=1, deadline=2) as c:
        with pytest.raises(LdapError):
            c.bind("", "")
    assert time.monotonic() - t0 < 3
    r.sock.close()


def test_stalled_server_times_out():
    r = Rogue(b"", stall=True)
    t0 = time.monotonic()
    with L.Connection("127.0.0.1", r.port, tls="none", timeout=0.3, deadline=0.6) as c:
        with pytest.raises(LdapError):
            c.bind("", "")
    assert time.monotonic() - t0 < 2.5
    r.sock.close()


def test_slow_drip_is_cut_off_by_the_deadline():
    class Drip(Rogue):
        def run(self):
            c, _ = self.sock.accept()
            c.recv(4096)
            for _ in range(40):  # one byte every 0.1 s would outlast the per-recv timeout forever
                try:
                    c.sendall(b"\x30")
                except OSError:
                    return
                time.sleep(0.1)

    r = Drip(b"")
    t0 = time.monotonic()
    with L.Connection("127.0.0.1", r.port, tls="none", timeout=1, deadline=0.8) as c:
        with pytest.raises(LdapError):
            c.bind("", "")
    assert time.monotonic() - t0 < 2.5
    r.sock.close()


def test_starttls_trailing_bytes_are_refused():
    """Bytes smuggled after the StartTLS reply must never be read as if they came over TLS (CVE-2011-0411)."""
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]

    def serve():
        c, _ = srv.accept()
        c.recv(4096)
        ok = L.enc_seq(L.enc_int(0, L.T_ENUM), L.enc_octets(""), L.enc_octets(""), tag=L.APP_EXT_RES)
        forged = L.message(2, L.enc_seq(L.enc_int(0, L.T_ENUM), L.enc_octets(""), L.enc_octets(""), tag=L.APP_BIND_RES))
        c.sendall(L.message(1, ok) + forged)
        time.sleep(2)
        c.close()

    threading.Thread(target=serve, daemon=True).start()
    conn = L.Connection("localhost", port, tls="starttls", timeout=2, deadline=4)
    with pytest.raises(LdapError, match="after StartTLS"):
        conn.open()
    srv.close()


def test_range_operators_only_in_attribute_part():
    assert L._item("cn=a>=b")[0] == 0xA3  # a value containing ">=" stays an equality match
    assert L._item("age>=5")[0] == 0xA5
    assert L._item("age<=5")[0] == 0xA6
