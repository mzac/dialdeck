"""The single choke point for every outbound HTTP(S) request made on behalf of users or admins (SSRF guard).

Guarantees (see docs/plan-round4.md, H1):
- The host must be on the admin allowlist OUTBOUND_ALLOWED_HOSTS (exact names or `*.suffix`, optional `:port`; an entry
  written `http://host` also permits plain HTTP). Empty list = feature unusable.
- DNS is resolved once; every address is vetted. Loopback, link-local (incl. cloud metadata), unspecified, multicast,
  reserved and IPv4-mapped/NAT64 forms of those are ALWAYS refused. Private ranges (RFC 1918, ULA, CGNAT) only when
  OUTBOUND_ALLOW_PRIVATE is on.
- The TCP connection goes to the vetted IP (no second lookup, so DNS rebinding cannot swap it). SNI and Host carry the
  name; TLS is verified (default trust store or a per-integration CA).
- Redirects: at most 3, followed by hand, each re-validated; cross-origin and https->http hops are refused.
- Connect timeout 5 s, total 15 s, body cap, no Accept-Encoding, no proxy variables, at most 64 headers.
- One audit log line per request (purpose, host, status), never credentials.
"""

import asyncio
import ipaddress
import logging
import os
import re
import socket
import ssl
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

audit = logging.getLogger("dialdeck.audit")

MAX_REDIRECTS = 3
CONNECT_TIMEOUT = 5.0
MAX_HEADERS = 64
MAX_HEADER_BYTES = 32 * 1024
# Web Push services (browser vendors' endpoints). Used for api/push.py and push.py, never the admin's outbound list.
PUSH_ALLOWED_DEFAULT = (
    "fcm.googleapis.com, *.push.services.mozilla.com, updates.push.services.mozilla.com, "
    "*.notify.windows.com, web.push.apple.com, *.push.apple.com"
)


class NetguardError(Exception):
    """A request refused or failed. The message is safe to show to the user."""


def validate_hosts(v: str) -> str:
    out = []
    for raw in v.replace("\n", ",").split(","):
        e = raw.strip()
        if not e:
            continue
        if not re.fullmatch(r"(https?://)?(\*\.)?[A-Za-z0-9._\-\[\]:]{1,253}", e):
            raise ValueError(f"'{e}' is not a host entry (use name, *.suffix, name:port or http://name)")
        out.append(e)
    return ", ".join(out)


def settings_specs() -> dict:
    """Specs for the integrator: settings.register(("directories", "Address books & directories"), specs)."""
    from .settings import Spec

    return {
        s.key: s
        for s in [
            Spec("OUTBOUND_ALLOWED_HOSTS", "str", "", "directories", "Allowed outbound hosts",
                 "Servers DialDeck may contact for address books and directories (CardDAV, LDAP, ...). Comma "
                 "separated: names, *.suffix, name:port. HTTPS is required unless written http://name. Empty means "
                 "these features are off.",
                 validate=validate_hosts, placeholder="cloud.example.com, *.contacts.example.net"),
            Spec("OUTBOUND_ALLOW_PRIVATE", "bool", False, "directories", "Allow private networks",
                 "Let the allowed hosts resolve to private addresses (192.168/16, 10/8, 172.16/12, fc00::/7, CGNAT). "
                 "Needed for a Nextcloud on your LAN. Loopback and link-local are always refused.",
                 sensitive=True),
        ]
    }  # fmt: skip


def _cfg(key: str):
    """Live admin setting; falls back to the environment while the specs are not registered."""
    from . import settings

    if key in settings.SPECS:
        return settings.get(key)
    raw = os.getenv(key, "")
    if key == "OUTBOUND_ALLOW_PRIVATE":
        return raw.strip().lower() in ("1", "true", "yes", "on")
    return raw


# ---- host policy ------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Entry:
    host: str
    port: int | None
    wildcard: bool
    plain_http: bool


def _entries(allowed: str | None = None) -> list[_Entry]:
    """Parsed allowlist: the admin's OUTBOUND_ALLOWED_HOSTS, or the explicit list a caller (Web Push) passes."""
    out = []
    raw_all = str(_cfg("OUTBOUND_ALLOWED_HOSTS") or "") if allowed is None else allowed
    for raw in raw_all.replace("\n", ",").split(","):
        e = raw.strip().lower()
        if not e:
            continue
        plain = e.startswith("http://")
        e = re.sub(r"^https?://", "", e)
        port = None
        m = re.fullmatch(r"(\[[0-9a-f:.]+\]|[^:\[\]]+):(\d{1,5})", e)
        if m:
            e, port = m.group(1), int(m.group(2))
        e = e.strip("[]")
        wild = e.startswith("*.")
        out.append(_Entry(e[2:] if wild else e, port, wild, plain))
    return out


def _match(host: str, port: int, scheme: str, allowed: str | None = None) -> bool:
    host = host.lower().rstrip(".")
    for e in _entries(allowed):
        ok = host.endswith("." + e.host) if e.wildcard else host == e.host
        if ok and (e.port is None or e.port == port) and (scheme == "https" or e.plain_http):
            return True
    return False


def _literal(host: str) -> str | None:
    """Canonical IP when `host` is an IP in any spelling inet_aton accepts (decimal, octal, hex, short forms)."""
    h = host.strip("[]")
    try:
        return str(ipaddress.ip_address(h))
    except ValueError:
        pass
    if re.fullmatch(r"[0-9a-fA-FxX.]+", h):
        try:
            return socket.inet_ntoa(socket.inet_aton(h))
        except OSError:
            pass
    return None


def _unwrap(ip):
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped:
            return ip.ipv4_mapped
        if ip in ipaddress.ip_network("64:ff9b::/96"):  # NAT64
            return ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
        if ip.sixtofour:
            return ip.sixtofour
    return ip


def vet_ip(addr: str, allow_private: bool | None = None) -> str | None:
    """None when the address may be contacted, else a reason."""
    ip = _unwrap(ipaddress.ip_address(addr.split("%")[0]))
    if ip.is_loopback or ip.is_link_local or ip.is_unspecified or ip.is_multicast or ip.is_reserved:
        return "loopback, link-local, multicast and reserved addresses are never allowed"
    if allow_private is None:
        allow_private = bool(_cfg("OUTBOUND_ALLOW_PRIVATE"))
    if not ip.is_global and not allow_private:
        return "it resolves to a private network address (an admin can allow private networks)"
    return None


def host_allowed(host: str, port: int, scheme: str, allowed: str) -> bool:
    """Pure allowlist check (no DNS) against an explicit list, e.g. at subscribe time."""
    return _literal(host) is None and _match(host, port, scheme, allowed)


Resolver = Callable[[str, int], list[str]]


def _system_resolver(host: str, port: int) -> list[str]:
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(i[4][0] for i in infos))


resolver: Resolver = _system_resolver  # tests replace this


async def check_host(
    host: str, port: int, purpose: str, *, scheme: str = "https", allowed: str | None = None,
    allow_private: bool | None = None,
) -> list[str]:  # fmt: skip
    """Allowlist + DNS + range checks for any protocol. Returns the vetted IPs (connect to one of these).

    `allowed` replaces the admin list for this call and `allow_private=False` pins private ranges off (Web Push)."""
    host = host.strip("[]")
    if not _entries(allowed):
        raise NetguardError(
            "No outbound hosts are allowed yet: an admin must add this server to 'Allowed outbound hosts'"
        )
    if not _match(host, port, scheme, allowed):
        raise NetguardError(f"'{host}:{port}' is not on the admin's allowed outbound hosts list")
    lit = _literal(host)
    try:
        addrs = [lit] if lit else await asyncio.to_thread(resolver, host, port)
    except OSError:
        raise NetguardError(f"could not resolve '{host}'") from None
    if not addrs:
        raise NetguardError(f"could not resolve '{host}'")
    for a in addrs:
        why = vet_ip(a, allow_private)
        if why:
            audit.warning("netguard refused purpose=%s host=%s reason=%s", purpose, host, why)
            raise NetguardError(f"'{host}' refused: {why}")
    return addrs


# ---- HTTP client ------------------------------------------------------------------------------------------------


@dataclass
class Response:
    status: int
    headers: dict[str, str]
    body: bytes
    url: str


async def _open_connection(ip: str, port: int, host: str, tls: bool, ca_pem: str | None):
    """Connect to the vetted IP. SNI/hostname verification use the name. Tests replace this seam."""
    ctx = None
    if tls:
        ctx = ssl.create_default_context()
        if ca_pem:
            ctx.load_verify_locations(cadata=ca_pem)
    return await asyncio.wait_for(
        asyncio.open_connection(ip, port, ssl=ctx, server_hostname=host if tls else None), CONNECT_TIMEOUT
    )


async def _read_response(reader: asyncio.StreamReader, max_bytes: int, head_only: bool) -> tuple[int, dict, bytes]:
    try:
        head = await reader.readuntil(b"\r\n\r\n")
    except (asyncio.LimitOverrunError, asyncio.IncompleteReadError):
        raise NetguardError("malformed response from the server") from None
    if len(head) > MAX_HEADER_BYTES:
        raise NetguardError("response headers too large")
    lines = head.decode("latin-1").split("\r\n")
    m = re.fullmatch(r"HTTP/1\.[01] (\d{3})(?: .*)?", lines[0])
    if not m:
        raise NetguardError("the server did not answer with HTTP")
    status = int(m.group(1))
    if status < 200:
        raise NetguardError("the server sent an interim (1xx) response, which is not supported")
    hl = [x for x in lines[1:] if x]
    if len(hl) > MAX_HEADERS:
        raise NetguardError("too many response headers")
    headers: dict[str, str] = {}
    for x in hl:
        k, _, v = x.partition(":")
        headers.setdefault(k.strip().lower(), v.strip())
    if head_only or status in (204, 304):
        return status, headers, b""
    too_big = NetguardError(f"response larger than {max_bytes} bytes")
    body = bytearray()
    if "chunked" in headers.get("transfer-encoding", "").lower():
        while True:
            try:
                size_line = (await reader.readline()).split(b";")[0].strip()
            except (ValueError, asyncio.LimitOverrunError):
                raise NetguardError("malformed chunked response") from None
            try:
                size = int(size_line, 16)
            except ValueError:
                raise NetguardError("malformed chunked response") from None
            if size == 0:
                break
            if size < 0 or len(body) + size > max_bytes:
                raise too_big
            body += await reader.readexactly(size)
            await reader.readexactly(2)
    elif "content-length" in headers:
        try:
            n = int(headers["content-length"])
        except ValueError:
            raise NetguardError("malformed Content-Length") from None
        if n < 0 or n > max_bytes:
            raise too_big
        body += await reader.readexactly(n)
    else:
        while chunk := await reader.read(65536):
            body += chunk
            if len(body) > max_bytes:
                raise too_big
    return status, headers, bytes(body)


async def _once(method, url, headers, body, max_bytes, purpose, ca_pem, allowed=None, allow_private=None) -> Response:
    u = urlsplit(url)
    scheme = u.scheme.lower()
    if scheme not in ("https", "http") or not u.hostname:
        raise NetguardError("only http(s) URLs are supported")
    if u.username or u.password:
        raise NetguardError("credentials in the URL are not allowed")
    host = u.hostname
    port = u.port or (443 if scheme == "https" else 80)
    ips = await check_host(host, port, purpose, scheme=scheme, allowed=allowed, allow_private=allow_private)
    path = (u.path or "/") + (f"?{u.query}" if u.query else "")
    h = {"Host": host + (f":{u.port}" if u.port else ""), "User-Agent": "DialDeck", "Connection": "close"}
    for k, v in (headers or {}).items():
        if k.lower() in ("host", "accept-encoding", "connection", "content-length", "transfer-encoding"):
            continue
        if re.search(r"[\r\n\0]", f"{k}{v}"):
            raise NetguardError("invalid header")
        h[k] = v
    if len(h) > MAX_HEADERS:
        raise NetguardError("too many request headers")
    if body is not None:
        h["Content-Length"] = str(len(body))
    req = f"{method} {path} HTTP/1.1\r\n" + "".join(f"{k}: {v}\r\n" for k, v in h.items()) + "\r\n"
    last: Exception | None = None
    for ip in ips[:3]:
        try:
            reader, writer = await _open_connection(ip, port, host, scheme == "https", ca_pem)
            break
        except ssl.SSLError as e:
            raise NetguardError(f"TLS verification failed for '{host}' ({e.reason or 'certificate error'})") from None
        except (OSError, asyncio.TimeoutError) as e:
            last = e
    else:
        raise NetguardError(f"could not connect to '{host}'") from last
    try:
        writer.write(req.encode("latin-1") + (body or b""))
        await writer.drain()
        status, rh, rb = await _read_response(reader, max_bytes, method == "HEAD")
    except (asyncio.IncompleteReadError, ConnectionError, ssl.SSLError):
        raise NetguardError("the connection was closed unexpectedly") from None
    finally:
        writer.close()
    audit.info("netguard purpose=%s host=%s status=%s", purpose, host, status)
    return Response(status, rh, rb, url)


def _origin(u) -> tuple:
    return (u.scheme.lower(), (u.hostname or "").lower(), u.port or (443 if u.scheme.lower() == "https" else 80))


async def fetch(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body: bytes | None = None,
    max_bytes: int = 1_000_000,
    timeout: float = 15,
    purpose: str,
    ca_pem: str | None = None,
    allowed: str | None = None,
    allow_private: bool | None = None,
    follow_redirects: bool = True,
) -> Response:
    """The only way the app talks to user/admin-configured HTTP servers. Raises NetguardError.

    `allowed`/`allow_private` override the admin policy for one call (Web Push uses a fixed push-service list and never
    private ranges). `follow_redirects=False` hands any 3xx back to the caller untouched."""

    async def run() -> Response:
        cur = url
        for hop in range(MAX_REDIRECTS + 1):
            r = await _once(method, cur, headers, body, max_bytes, purpose, ca_pem, allowed, allow_private)
            loc = r.headers.get("location")
            if not follow_redirects or r.status not in (301, 302, 303, 307, 308) or not loc:
                return r
            if r.status == 303 and method.upper() not in ("GET", "HEAD"):
                raise NetguardError("refused a 303 redirect for a request with a body")
            if hop == MAX_REDIRECTS:
                break
            nxt = urljoin(cur, loc)
            a, b = urlsplit(cur), urlsplit(nxt)
            if a.scheme == "https" and b.scheme != "https":
                raise NetguardError("refused a redirect from https to http")
            if _origin(a) != _origin(b):
                raise NetguardError("refused a redirect to another server")
            cur = nxt
        raise NetguardError("too many redirects")

    try:
        return await asyncio.wait_for(run(), timeout)
    except asyncio.TimeoutError:
        raise NetguardError("the server took too long to answer") from None
