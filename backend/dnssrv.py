"""Minimal DNS SRV client (RFC 1035 / RFC 2782), no dependencies.

Why this exists: Asterisk on Alpine (musl) gets no nameservers, so PJSIP cannot look up SRV records. DialDeck does it
itself and points the account's outbound proxy at the result (see sipsrv.py).

Scope and limits
- One question (SRV, class IN) per query, sent to the nameservers in /etc/resolv.conf (Docker's 127.0.0.11 and
  Kubernetes cluster DNS are just entries there). UDP first, TCP when the answer is truncated.
- The query name has already been validated by schemas.py (letters, digits, hyphen, dots). It is re-checked here.
- Parsing is strict and bounded: the message is capped at 64 KiB, compression pointers must point backwards (so a
  loop is impossible) and are limited in number, names are limited to 255 octets, record counts are capped, and any
  malformed section raises DnsError instead of returning partial data.
- Only the answer section is read. Nothing from the response is ever written anywhere unvalidated: callers must
  validate target names and ports again before use.
- This is DNS to the system's own resolver for a host the user typed in the account, the same class of lookup that
  Asterisk's getaddrinfo() does; it is not an HTTP/LDAP request to a user-chosen host, so it does not go through
  netguard.
"""

import ipaddress
import re
import secrets
import socket
import struct
import time
from dataclasses import dataclass
from pathlib import Path

TYPE_SRV = 33
CLASS_IN = 1
MAX_MESSAGE = 65535
MAX_UDP = 4096  # we advertise nothing (no EDNS), but accept what a resolver sends
MAX_RECORDS = 64  # answers kept (a real SIP SRV set has a handful)
MAX_COUNT = 512  # header counts above this are refused outright
MAX_POINTERS = 16  # compression pointers followed per name
MAX_NAME = 255
RESOLV_CONF = Path("/etc/resolv.conf")
MAX_NAMESERVERS = 3

_QNAME_RE = re.compile(
    r"^(?:[A-Za-z0-9_](?:[A-Za-z0-9_-]{0,61}[A-Za-z0-9_])?\.)*[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$"
)


class DnsError(Exception):
    """Malformed response, network failure or server error (SERVFAIL, REFUSED...). Try another server or later."""


@dataclass(frozen=True)
class SrvRecord:
    priority: int
    weight: int
    port: int
    target: str  # lowercase, no trailing dot
    ttl: int


@dataclass(frozen=True)
class SrvAnswer:
    records: tuple[SrvRecord, ...]  # empty for NXDOMAIN / NOERROR with no SRV / a "." target (service not offered)
    ttl: int  # smallest TTL of the records, or of nothing: 0


def build_query(name: str, qid: int) -> bytes:
    name = name.rstrip(".")
    if not name or len(name) > 253 or not _QNAME_RE.match(name):
        raise ValueError("invalid DNS name")
    out = struct.pack("!HHHHHH", qid, 0x0100, 1, 0, 0, 0)  # RD set
    for label in name.split("."):
        out += bytes([len(label)]) + label.encode("ascii")
    return out + b"\x00" + struct.pack("!HH", TYPE_SRV, CLASS_IN)


def _read_name(msg: bytes, pos: int) -> tuple[str, int]:
    """Decode a (possibly compressed) name at `pos`. Returns (name, offset after the name in the ORIGINAL position)."""
    labels: list[str] = []
    end = -1
    pointers = 0
    total = 0
    while True:
        if pos >= len(msg):
            raise DnsError("name runs past the message")
        n = msg[pos]
        if n == 0:
            pos += 1
            break
        if n & 0xC0 == 0xC0:
            if pos + 1 >= len(msg):
                raise DnsError("truncated compression pointer")
            target = ((n & 0x3F) << 8) | msg[pos + 1]
            if end < 0:
                end = pos + 2
            pointers += 1
            # Strictly backwards: a pointer can never reach itself or anything after it, so there are no loops.
            if pointers > MAX_POINTERS or target >= pos:
                raise DnsError("bad compression pointer")
            pos = target
            continue
        if n & 0xC0:
            raise DnsError("unsupported label type")
        if pos + 1 + n > len(msg):
            raise DnsError("label runs past the message")
        total += n + 1
        if total > MAX_NAME:
            raise DnsError("name too long")
        try:
            labels.append(msg[pos + 1 : pos + 1 + n].decode("ascii"))
        except UnicodeDecodeError:
            raise DnsError("non-ASCII label") from None
        pos += 1 + n
    return ".".join(labels).lower(), (end if end >= 0 else pos)


def parse_response(msg: bytes, qid: int, qname: str) -> tuple[SrvAnswer, bool]:
    """Parse a response to our query. Returns (answer, truncated). Raises DnsError on anything unexpected."""
    if len(msg) > MAX_MESSAGE:
        raise DnsError("response too large")
    if len(msg) < 12:
        raise DnsError("short response")
    rid, flags, qd, an, _ns, _ar = struct.unpack("!HHHHHH", msg[:12])
    if rid != qid:
        raise DnsError("transaction id mismatch")
    if not flags & 0x8000:
        raise DnsError("not a response")
    if flags & 0x7800:
        raise DnsError("unexpected opcode")
    if qd != 1 or an > MAX_COUNT:
        raise DnsError("unexpected section counts")
    truncated = bool(flags & 0x0200)
    rcode = flags & 0x000F
    pos = 12
    qn, pos = _read_name(msg, pos)
    if pos + 4 > len(msg):
        raise DnsError("truncated question")
    qtype, qclass = struct.unpack("!HH", msg[pos : pos + 4])
    pos += 4
    if qn != qname.rstrip(".").lower() or qtype != TYPE_SRV or qclass != CLASS_IN:
        raise DnsError("response does not match the question")
    if rcode == 3:  # NXDOMAIN
        return SrvAnswer((), 0), False
    if rcode != 0:
        raise DnsError(f"server error (rcode {rcode})")
    if truncated:
        return SrvAnswer((), 0), True
    records: list[SrvRecord] = []
    for _ in range(an):
        _owner, pos = _read_name(msg, pos)
        if pos + 10 > len(msg):
            raise DnsError("truncated record")
        rtype, rclass, ttl, rdlen = struct.unpack("!HHIH", msg[pos : pos + 10])
        pos += 10
        rdata_end = pos + rdlen
        if rdata_end > len(msg):
            raise DnsError("record data runs past the message")
        if rtype == TYPE_SRV and rclass == CLASS_IN:
            if rdlen < 7:
                raise DnsError("short SRV record")
            prio, weight, port = struct.unpack("!HHH", msg[pos : pos + 6])
            target, after = _read_name(msg, pos + 6)
            if after > rdata_end:
                raise DnsError("SRV target runs past the record")
            if len(records) < MAX_RECORDS:
                records.append(SrvRecord(prio, weight, port, target, min(ttl & 0x7FFFFFFF, 86400 * 7)))
        pos = rdata_end
    # RFC 2782: a single "." target means "this service is decidedly not available at this domain".
    records = [r for r in records if r.target]
    return SrvAnswer(tuple(records), min((r.ttl for r in records), default=0)), False


def read_nameservers(path: Path = RESOLV_CONF) -> list[str]:
    """Nameserver IPs from resolv.conf (at most 3, IPv6 zone ids dropped). Falls back to 127.0.0.1."""
    out: list[str] = []
    try:
        text = path.read_text(errors="replace")
    except OSError:
        text = ""
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0] == "nameserver":
            try:
                ip = str(ipaddress.ip_address(parts[1].split("%", 1)[0]))
            except ValueError:
                continue
            if ip not in out:
                out.append(ip)
        if len(out) >= MAX_NAMESERVERS:
            break
    return out or ["127.0.0.1"]


def _udp(server: str, query: bytes, timeout: float) -> bytes:
    fam = socket.AF_INET6 if ":" in server else socket.AF_INET
    with socket.socket(fam, socket.SOCK_DGRAM) as s:
        s.settimeout(timeout)
        s.connect((server, 53))  # a connected socket drops datagrams from any other source
        s.send(query)
        return s.recv(MAX_UDP)


def _tcp(server: str, query: bytes, timeout: float) -> bytes:
    fam = socket.AF_INET6 if ":" in server else socket.AF_INET
    deadline = time.monotonic() + timeout
    with socket.socket(fam, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        s.connect((server, 53))
        s.sendall(struct.pack("!H", len(query)) + query)

        def read(n: int) -> bytes:
            buf = b""
            while len(buf) < n:
                s.settimeout(max(deadline - time.monotonic(), 0.05))
                chunk = s.recv(n - len(buf))
                if not chunk:
                    raise DnsError("connection closed")
                buf += chunk
            return buf

        (length,) = struct.unpack("!H", read(2))
        return read(length)


def query_srv(
    name: str,
    nameservers: list[str] | None = None,
    timeout: float = 2.0,
    *,
    udp=_udp,
    tcp=_tcp,
) -> SrvAnswer:
    """SRV lookup of `name`. NXDOMAIN and "no such records" return an empty answer; failures raise DnsError."""
    servers = nameservers if nameservers is not None else read_nameservers()
    last: Exception = DnsError("no nameserver answered")
    for server in servers[:MAX_NAMESERVERS]:
        qid = secrets.randbelow(65536)
        query = build_query(name, qid)
        try:
            answer, truncated = parse_response(udp(server, query, timeout), qid, name)
            if truncated:
                answer, truncated = parse_response(tcp(server, query, timeout), qid, name)
                if truncated:
                    raise DnsError("truncated over TCP")
            return answer
        except (OSError, DnsError, struct.error) as exc:
            last = exc if isinstance(exc, DnsError) else DnsError(f"{server}: {exc}")
    raise last
