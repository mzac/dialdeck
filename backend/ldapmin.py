"""A minimal LDAPv3 client (stdlib socket + ssl only; no ldap3 / python-ldap).

Scope: simple Bind, Search (and / or / not / equality / substrings / present / >= / <=), SearchResultEntry and
SearchResultDone (SearchResultReference is ignored), the StartTLS extended operation and Unbind. BER with definite
lengths only. The decoder is strict: PDUs over 512 KB, nesting deeper than 8, length fields over 4 bytes, indefinite
lengths, multi-byte tags and a mismatching message id are all `LdapError`. Everything blocks with a socket timeout and
an overall deadline, so call it from a thread (`asyncio.to_thread`).

User input must go through `escape_filter_value()` (RFC 4515) before it is put into a filter string.
"""

from __future__ import annotations

import socket
import ssl
import time
from dataclasses import dataclass, field

MAX_PDU = 512 * 1024
MAX_DEPTH = 8
MAX_LEN_BYTES = 4

# Universal / application / context tags used here
T_BOOL, T_INT, T_OCTET, T_ENUM, T_SEQ, T_SET = 0x01, 0x02, 0x04, 0x0A, 0x30, 0x31
APP_BIND_REQ, APP_BIND_RES = 0x60, 0x61
APP_UNBIND = 0x42
APP_SEARCH_REQ, APP_SEARCH_ENTRY, APP_SEARCH_DONE, APP_SEARCH_REF = 0x63, 0x64, 0x65, 0x73
APP_EXT_REQ, APP_EXT_RES = 0x77, 0x78
STARTTLS_OID = b"1.3.6.1.4.1.1466.20037"

RC_SUCCESS, RC_SIZE_LIMIT = 0, 4
SCOPE_BASE, SCOPE_ONE, SCOPE_SUB = 0, 1, 2


class LdapError(Exception):
    """Anything wrong: bad PDU, protocol violation, server refusal, timeout, connection failure."""


# ---- BER encode ------------------------------------------------------------------------------------------------------


def enc_len(n: int) -> bytes:
    if n < 0:
        raise LdapError("negative length")
    if n < 0x80:
        return bytes([n])
    b = n.to_bytes((n.bit_length() + 7) // 8, "big")
    if len(b) > MAX_LEN_BYTES:
        raise LdapError("length too large")
    return bytes([0x80 | len(b)]) + b


def tlv(tag: int, content: bytes) -> bytes:
    return bytes([tag]) + enc_len(len(content)) + content


def enc_int(n: int, tag: int = T_INT) -> bytes:
    size = max(1, (n.bit_length() + 8) // 8)  # room for the sign bit
    return tlv(tag, n.to_bytes(size, "big", signed=True))


def enc_octets(v: bytes | str, tag: int = T_OCTET) -> bytes:
    return tlv(tag, v.encode("utf-8") if isinstance(v, str) else v)


def enc_bool(v: bool) -> bytes:
    return tlv(T_BOOL, b"\xff" if v else b"\x00")


def enc_seq(*parts: bytes, tag: int = T_SEQ) -> bytes:
    return tlv(tag, b"".join(parts))


# ---- BER decode ------------------------------------------------------------------------------------------------------


@dataclass
class Node:
    tag: int
    value: bytes = b""
    children: list[Node] = field(default_factory=list)

    def int(self) -> int:
        if not self.value or len(self.value) > 8:
            raise LdapError("bad integer")
        return int.from_bytes(self.value, "big", signed=True)


def read_header(buf: bytes, pos: int, end: int | None = None) -> tuple[int, int, int]:
    """-> (tag, content_start, content_length) for the TLV at buf[pos]; strict."""
    end = len(buf) if end is None else end
    if pos + 2 > end:
        raise LdapError("truncated PDU")
    tag = buf[pos]
    if tag & 0x1F == 0x1F:
        raise LdapError("multi-byte tags are not supported")
    first = buf[pos + 1]
    pos += 2
    if first < 0x80:
        length = first
    elif first == 0x80:
        raise LdapError("indefinite length is not allowed")
    else:
        n = first & 0x7F
        if n > MAX_LEN_BYTES:
            raise LdapError("length field too long")
        if pos + n > end:
            raise LdapError("truncated PDU")
        if buf[pos] == 0:
            raise LdapError("non-minimal length")
        length = int.from_bytes(buf[pos : pos + n], "big")
        pos += n
    if length > MAX_PDU:
        raise LdapError("PDU too large")
    if pos + length > end:
        raise LdapError("truncated PDU")
    return tag, pos, length


def _parse(buf: bytes, pos: int, end: int, depth: int) -> tuple[Node, int]:
    if depth > MAX_DEPTH:
        raise LdapError("nesting too deep")
    tag, start, length = read_header(buf, pos, end)
    stop = start + length
    if tag & 0x20:
        node = Node(tag)
        p = start
        while p < stop:
            child, p = _parse(buf, p, stop, depth + 1)
            node.children.append(child)
        return node, stop
    return Node(tag, buf[start:stop]), stop


def decode(buf: bytes) -> Node:
    """Decode exactly one TLV (no trailing bytes)."""
    if len(buf) > MAX_PDU + 16:
        raise LdapError("PDU too large")
    node, end = _parse(buf, 0, len(buf), 1)
    if end != len(buf):
        raise LdapError("trailing bytes after PDU")
    return node


# ---- RFC 4515 filters ------------------------------------------------------------------------------------------------


def escape_filter_value(v: str) -> str:
    """Escape user input for use as an assertion value (RFC 4515: * ( ) \\ NUL)."""
    return "".join(f"\\{ord(c):02x}" if c in "*()\\\x00" else c for c in v)


_MAX_FILTER_LEN = 2048
_MAX_FILTER_DEPTH = 6
_ATTR_OK = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-.;")


def _unescape(s: str) -> bytes:
    out = bytearray()
    i = 0
    b = s.encode("utf-8")
    while i < len(b):
        c = b[i]
        if c == 0x5C:  # backslash + two hex digits
            hx = b[i + 1 : i + 3]
            try:
                if len(hx) != 2:
                    raise ValueError
                out.append(int(hx.decode("ascii"), 16))
            except ValueError:
                raise LdapError("bad escape in filter") from None
            i += 3
        elif c in (0x28, 0x29, 0x2A, 0):
            raise LdapError("unescaped special character in filter value")
        else:
            out.append(c)
            i += 1
    return bytes(out)


def _split_unescaped_star(s: str) -> list[str]:
    parts, cur, i = [], "", 0
    while i < len(s):
        if s[i] == "\\":
            cur += s[i : i + 3]
            i += 3
        elif s[i] == "*":
            parts.append(cur)
            cur = ""
            i += 1
        else:
            cur += s[i]
            i += 1
    parts.append(cur)
    return parts


def _check_attr(attr: str) -> None:
    if not attr or not set(attr) <= _ATTR_OK:
        raise LdapError("bad attribute name in filter")


def _item(body: str) -> bytes:
    if "=" not in body:
        raise LdapError("filter item needs '='")
    attr, val = body.split("=", 1)
    if attr[-1:] in (">", "<"):
        _check_attr(attr[:-1])
        return enc_seq(enc_octets(attr[:-1]), enc_octets(_unescape(val)), tag=0xA5 if attr[-1] == ">" else 0xA6)
    _check_attr(attr)
    if val == "*":
        return enc_octets(attr, tag=0x87)  # present
    parts = _split_unescaped_star(val)
    if len(parts) == 1:
        return enc_seq(enc_octets(attr), enc_octets(_unescape(val)), tag=0xA3)  # equalityMatch
    subs = []
    if parts[0]:
        subs.append(enc_octets(_unescape(parts[0]), tag=0x80))  # initial
    for mid in parts[1:-1]:
        if mid:
            subs.append(enc_octets(_unescape(mid), tag=0x81))  # any
    if parts[-1]:
        subs.append(enc_octets(_unescape(parts[-1]), tag=0x82))  # final
    if not subs:
        return enc_octets(attr, tag=0x87)  # only stars: same as present
    return enc_seq(enc_octets(attr), enc_seq(*subs), tag=0xA4)


def _parse_filter(s: str, i: int, depth: int) -> tuple[bytes, int]:
    if depth > _MAX_FILTER_DEPTH:
        raise LdapError("filter nested too deeply")
    if i >= len(s) or s[i] != "(":
        raise LdapError("filter must start with '('")
    i += 1
    if i >= len(s):
        raise LdapError("truncated filter")
    if s[i] in "&|":
        tag = 0xA0 if s[i] == "&" else 0xA1
        i += 1
        kids = []
        while i < len(s) and s[i] == "(":
            k, i = _parse_filter(s, i, depth + 1)
            kids.append(k)
        if not kids or i >= len(s) or s[i] != ")":
            raise LdapError("bad and/or filter")
        return tlv(tag, b"".join(kids)), i + 1
    if s[i] == "!":
        k, i = _parse_filter(s, i + 1, depth + 1)
        if i >= len(s) or s[i] != ")":
            raise LdapError("bad not filter")
        return tlv(0xA2, k), i + 1
    j = i
    while j < len(s) and s[j] != ")":
        if s[j] == "(":
            raise LdapError("unexpected '(' in filter item")
        j += 2 if s[j] == "\\" else 1
    if j >= len(s):
        raise LdapError("truncated filter")
    return _item(s[i:j]), j + 1


def encode_filter(s: str) -> bytes:
    """RFC 4515 string filter -> BER. Raises LdapError for anything malformed."""
    s = s.strip()
    if len(s) > _MAX_FILTER_LEN:
        raise LdapError("filter too long")
    out, end = _parse_filter(s, 0, 1)
    if end != len(s):
        raise LdapError("trailing text after filter")
    return out


def build_filter(template: str, q: str) -> str:
    """Fill every {q} in an admin template with the escaped user text (one pass; the result is re-parsed by
    encode_filter(), which rejects anything the escaping failed to neutralise)."""
    return template.replace("{q}", escape_filter_value(q))


# ---- messages --------------------------------------------------------------------------------------------------------


def message(msg_id: int, op: bytes) -> bytes:
    return enc_seq(enc_int(msg_id), op)


def bind_request(msg_id: int, dn: str, password: str) -> bytes:
    return message(msg_id, enc_seq(enc_int(3), enc_octets(dn), enc_octets(password, tag=0x80), tag=APP_BIND_REQ))


def unbind_request(msg_id: int) -> bytes:
    return message(msg_id, tlv(APP_UNBIND, b""))


def starttls_request(msg_id: int) -> bytes:
    return message(msg_id, enc_seq(enc_octets(STARTTLS_OID, tag=0x80), tag=APP_EXT_REQ))


def search_request(
    msg_id: int,
    base: str,
    filt: str,
    attrs: list[str],
    *,
    scope: int = SCOPE_SUB,
    size_limit: int = 0,
    time_limit: int = 0,
) -> bytes:
    op = enc_seq(
        enc_octets(base),
        enc_int(scope, T_ENUM),
        enc_int(0, T_ENUM),  # neverDerefAliases
        enc_int(size_limit),
        enc_int(time_limit),
        enc_bool(False),
        encode_filter(filt),
        enc_seq(*[enc_octets(a) for a in attrs]),
        tag=APP_SEARCH_REQ,
    )
    return message(msg_id, op)


@dataclass
class Result:
    code: int
    matched_dn: str
    text: str


def parse_result(node: Node) -> Result:
    c = node.children
    if len(c) < 3 or c[0].tag != T_ENUM:
        raise LdapError("malformed LDAPResult")
    return Result(c[0].int(), c[1].value.decode("utf-8", "replace"), c[2].value.decode("utf-8", "replace"))


def parse_entry(node: Node) -> tuple[str, dict[str, list[str]]]:
    c = node.children
    if len(c) < 2 or c[1].tag != T_SEQ:
        raise LdapError("malformed SearchResultEntry")
    attrs: dict[str, list[str]] = {}
    for a in c[1].children:
        if len(a.children) != 2 or a.children[1].tag != T_SET:
            raise LdapError("malformed attribute")
        name = a.children[0].value.decode("utf-8", "replace").lower()
        attrs.setdefault(name, []).extend(v.value.decode("utf-8", "replace") for v in a.children[1].children)
    return c[0].value.decode("utf-8", "replace"), attrs


# ---- connection ------------------------------------------------------------------------------------------------------


class Connection:
    """One short-lived LDAP session. tls: "ldaps" (implicit), "starttls" or "none" (plaintext)."""

    def __init__(
        self,
        host: str,
        port: int,
        *,
        tls: str = "starttls",
        ca_pem: str = "",
        timeout: float = 5.0,
        deadline: float = 15.0,
        connect_ip: str | None = None,
    ):
        self.host, self.port, self.tls, self.ca_pem = host, port, tls, ca_pem
        self.timeout, self.connect_ip = timeout, connect_ip
        self._deadline = time.monotonic() + deadline
        self._id = 0
        self._sock: socket.socket | ssl.SSLSocket | None = None
        self._buf = b""

    def __enter__(self) -> Connection:
        self.open()
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # -- transport
    def _ctx(self) -> ssl.SSLContext:
        ctx = ssl.create_default_context(cadata=self.ca_pem) if self.ca_pem.strip() else ssl.create_default_context()
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        return ctx

    def open(self) -> None:
        try:
            raw = socket.create_connection((self.connect_ip or self.host, self.port), timeout=self.timeout)
            raw.settimeout(self.timeout)
            self._sock = raw
            if self.tls == "ldaps":
                self._sock = self._ctx().wrap_socket(raw, server_hostname=self.host)
            elif self.tls == "starttls":
                self._starttls()
        except (OSError, ssl.SSLError) as exc:
            self._drop()
            raise LdapError(f"connection failed: {exc.__class__.__name__}: {exc}") from None
        except LdapError:
            self._drop()
            raise

    def _drop(self) -> None:
        s, self._sock = self._sock, None
        if s:
            try:
                s.close()
            except OSError:
                pass

    def close(self) -> None:
        if self._sock:
            try:
                self._sock.sendall(unbind_request(self._next_id()))
            except OSError:
                pass
        self._drop()

    def _next_id(self) -> int:
        self._id += 1
        return self._id

    def _send(self, data: bytes) -> None:
        if not self._sock:
            raise LdapError("not connected")
        try:
            self._sock.sendall(data)
        except OSError as exc:
            raise LdapError(f"send failed: {exc}") from None

    def _recv_exact(self, n: int) -> bytes:
        while len(self._buf) < n:
            left = self._deadline - time.monotonic()
            if left <= 0 or not self._sock:
                raise LdapError("operation timed out")
            self._sock.settimeout(min(self.timeout, left))
            try:
                chunk = self._sock.recv(max(4096, n - len(self._buf)))
            except (OSError, ssl.SSLError) as exc:
                raise LdapError(f"receive failed: {exc.__class__.__name__}") from None
            if not chunk:
                raise LdapError("connection closed by server")
            self._buf += chunk
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def _read_pdu(self) -> Node:
        head = self._recv_exact(2)
        if head[0] != T_SEQ:
            raise LdapError("PDU is not an LDAPMessage")
        n = 0
        if head[1] & 0x80:
            n = head[1] & 0x7F
            if head[1] == 0x80 or n > MAX_LEN_BYTES:
                raise LdapError("bad length in PDU header")
            head += self._recv_exact(n)
        length = head[1] if n == 0 else int.from_bytes(head[2 : 2 + n], "big")
        if length > MAX_PDU:
            raise LdapError("PDU too large")
        return decode(head + self._recv_exact(length))

    def _read_msg(self, msg_id: int) -> Node:
        """Next LDAPMessage as its protocolOp node; the message id must match the request."""
        pdu = self._read_pdu()
        if len(pdu.children) < 2 or pdu.children[0].tag != T_INT or pdu.children[0].int() != msg_id:
            raise LdapError("unexpected message id")
        return pdu.children[1]

    # -- operations
    def _starttls(self) -> None:
        mid = self._next_id()
        self._send(starttls_request(mid))
        op = self._read_msg(mid)
        if op.tag != APP_EXT_RES or parse_result(op).code != RC_SUCCESS:
            raise LdapError("server refused StartTLS")
        if self._buf:
            raise LdapError("data after StartTLS response")
        self._buf = b""
        assert self._sock
        self._sock = self._ctx().wrap_socket(self._sock, server_hostname=self.host)

    def bind(self, dn: str, password: str) -> None:
        if dn and not password:
            raise LdapError("refusing an unauthenticated bind (DN without a password)")
        mid = self._next_id()
        self._send(bind_request(mid, dn, password))
        op = self._read_msg(mid)
        if op.tag != APP_BIND_RES:
            raise LdapError("unexpected reply to bind")
        if parse_result(op).code != RC_SUCCESS:
            raise LdapError("bind failed (wrong DN or password)")

    def search(
        self,
        base: str,
        filt: str,
        attrs: list[str],
        *,
        size_limit: int = 50,
        time_limit: int = 5,
        scope: int = SCOPE_SUB,
    ) -> list[tuple[str, dict[str, list[str]]]]:
        mid = self._next_id()
        self._send(search_request(mid, base, filt, attrs, scope=scope, size_limit=size_limit, time_limit=time_limit))
        entries: list[tuple[str, dict[str, list[str]]]] = []
        while True:
            op = self._read_msg(mid)
            if op.tag == APP_SEARCH_ENTRY:
                if not size_limit or len(entries) < size_limit:
                    entries.append(parse_entry(op))
            elif op.tag == APP_SEARCH_REF:
                continue
            elif op.tag == APP_SEARCH_DONE:
                res = parse_result(op)
                if res.code not in (RC_SUCCESS, RC_SIZE_LIMIT):
                    raise LdapError(f"search failed (result {res.code})")
                return entries
            else:
                raise LdapError("unexpected reply to search")
