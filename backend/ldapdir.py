"""LDAP directory lookup (batch H2): admin settings, server-side search, reverse lookup, cache, rate limit.

The directory is never bulk-exported: queries need at least 2 characters, results are capped (default 20, hard 50),
and there is no list-all endpoint. User text only reaches the server as an RFC 4515-escaped assertion value.
Blocking socket work runs in a thread (`ldapmin.Connection`).
"""

import asyncio
import logging
import os
import re
import time
from collections import OrderedDict, defaultdict, deque
from contextlib import closing

from . import ldapmin, netguard, schemas
from .ldapmin import LdapError

log = logging.getLogger("dialdeck.ldap")

GROUP = ("ldap", "Directory (LDAP)")
MIN_QUERY = 2
MAX_QUERY = 64
HARD_MAX_RESULTS = 50
CACHE_SIZE = 1000
CACHE_TTL = 600
RATE_LIMIT = 30  # requests per user per minute
_ATTR_LIST_RE = re.compile(r"[A-Za-z][A-Za-z0-9;-]{0,63}(,[A-Za-z][A-Za-z0-9;-]{0,63}){0,7}")
_ATTR_RE = re.compile(r"[A-Za-z][A-Za-z0-9;-]{0,63}")
DEFAULT_SEARCH_FILTER = "(|(cn=*{q}*)(telephoneNumber=*{q}*)(mobile=*{q}*))"


def _dn(v: str) -> str:
    return schemas.validate_label(v, max_len=512)


def _host(v: str) -> str:
    v = v.strip().lower()
    if not re.fullmatch(r"[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?", v):
        raise ValueError("a host name (no scheme, no port)")
    return v


def _port(v: int) -> int:
    if not 0 <= v <= 65535:
        raise ValueError("0 (default for the encryption mode) or 1-65535")
    return v


def _attr(v: str) -> str:
    v = v.strip()
    if not _ATTR_RE.fullmatch(v):
        raise ValueError("an LDAP attribute name such as cn")
    return v


def _attrs(v: str) -> str:
    v = v.replace(" ", "")
    if not _ATTR_LIST_RE.fullmatch(v):
        raise ValueError("up to 8 attribute names separated by commas")
    return v


def _search_filter(v: str) -> str:
    v = v.strip()
    if "{q}" not in v:
        raise ValueError("must contain {q}, where the search text goes")
    try:
        ldapmin.encode_filter(ldapmin.build_filter(v, "x"))
    except LdapError as exc:
        raise ValueError(f"not a valid LDAP filter: {exc}") from None
    return v


def _user_filter(v: str) -> str:
    v = v.strip()
    try:
        ldapmin.encode_filter(v)
    except LdapError as exc:
        raise ValueError(f"not a valid LDAP filter: {exc}") from None
    return v


def _ca_pem(v: str) -> str:
    v = v.strip()
    if len(v) > 20000 or not v.startswith("-----BEGIN CERTIFICATE-----") or "\x00" in v:
        raise ValueError("a PEM certificate (-----BEGIN CERTIFICATE-----)")
    return v


def _max_results(v: int) -> int:
    if not 1 <= v <= HARD_MAX_RESULTS:
        raise ValueError(f"between 1 and {HARD_MAX_RESULTS}")
    return v


def build_settings() -> dict:
    """The Specs for `settings.register(ldapdir.GROUP, ldapdir.SETTINGS)` (the integrator calls it in main.py)."""
    from .settings import Spec as S

    return {
        s.key: s
        for s in [
            S(
                "LDAP_SERVER",
                "str",
                "",
                "ldap",
                "Server",
                "Host name of the LDAP / Active Directory server. Empty "
                "turns the directory off. It must also be in the allowed outbound hosts.",
                validate=_host,
                placeholder="ldap.example.com",
            ),
            S(
                "LDAP_TLS",
                "enum",
                "starttls",
                "ldap",
                "Encryption",
                "LDAPS (implicit TLS, port 636), StartTLS (port "
                "389) or none. 'none' also needs the plaintext switch below.",
                options=("starttls", "ldaps", "none"),
            ),
            S(
                "LDAP_PORT",
                "int",
                0,
                "ldap",
                "Port",
                "0 uses 636 for LDAPS and 389 otherwise.",
                validate=_port,
                min=0,
                max=65535,
            ),
            S(
                "LDAP_ALLOW_PLAINTEXT",
                "bool",
                False,
                "ldap",
                "Allow unencrypted LDAP",
                "Lets the bind password and "
                "directory data cross the network unencrypted. Only for a trusted lab network.",
                sensitive=True,
            ),
            S(
                "LDAP_CA_PEM",
                "str",
                "",
                "ldap",
                "CA certificate (PEM)",
                "Trust this CA for the server's certificate " "(for a private CA). Empty uses the system store.",
                validate=_ca_pem,
            ),
            S(
                "LDAP_BIND_DN",
                "str",
                "",
                "ldap",
                "Bind DN",
                "Account used to search. Empty binds anonymously.",
                validate=_dn,
                placeholder="cn=reader,dc=example,dc=com",
            ),
            S("LDAP_BIND_PASSWORD", "secret", "", "ldap", "Bind password", "Never shown again after saving."),
            S(
                "LDAP_BASE_DN",
                "str",
                "",
                "ldap",
                "Search base",
                "Where the search starts.",
                validate=_dn,
                placeholder="ou=people,dc=example,dc=com",
            ),
            S(
                "LDAP_USER_FILTER",
                "str",
                "(objectClass=person)",
                "ldap",
                "Entry filter",
                "Only entries matching this " "are ever returned.",
                validate=_user_filter,
            ),
            S(
                "LDAP_SEARCH_FILTER",
                "str",
                DEFAULT_SEARCH_FILTER,
                "ldap",
                "Search filter",
                "{q} is replaced by what " "the user types (escaped, so it cannot change the filter).",
                validate=_search_filter,
            ),
            S("LDAP_ATTR_NAME", "str", "cn", "ldap", "Name attribute", "Shown as the person's name.", validate=_attr),
            S(
                "LDAP_ATTR_NUMBERS",
                "str",
                "telephoneNumber,mobile,homePhone,ipPhone",
                "ldap",
                "Phone attributes",
                "Comma-separated attributes that hold phone numbers.",
                validate=_attrs,
            ),
            S(
                "LDAP_MAX_RESULTS",
                "int",
                20,
                "ldap",
                "Maximum results",
                f"Per search, at most {HARD_MAX_RESULTS}.",
                validate=_max_results,
                min=1,
                max=HARD_MAX_RESULTS,
            ),
        ]
    }


SETTINGS = build_settings()


def cfg(key: str):
    """Setting value: through settings.get once registered, else environment / default (so tests need no DB)."""
    from . import settings

    if key in settings.SPECS:
        return settings.get(key)
    spec = SETTINGS[key]
    raw = os.getenv(key)
    if raw in (None, ""):
        return spec.default
    if spec.type == "int":
        return int(raw)
    if spec.type == "bool":
        return raw.lower() in ("1", "true", "yes", "on")
    return raw


def enabled() -> bool:
    return bool(cfg("LDAP_SERVER") and cfg("LDAP_BASE_DN"))


def _number_attrs() -> list[str]:
    return [a for a in cfg("LDAP_ATTR_NUMBERS").split(",") if a]


def _allowed_target(host: str, port: int) -> list[str]:
    """Blocking wrapper around netguard.check_host (runs in worker threads, never on the event loop)."""
    try:
        return asyncio.run(netguard.check_host(host, port, "ldap"))
    except netguard.NetguardError as exc:
        raise LdapError(str(exc)) from None


def _connect() -> ldapmin.Connection:
    host, mode = cfg("LDAP_SERVER"), cfg("LDAP_TLS")
    if mode == "none" and not cfg("LDAP_ALLOW_PLAINTEXT"):
        raise LdapError("unencrypted LDAP is off (enable 'Allow unencrypted LDAP' or use StartTLS / LDAPS)")
    port = cfg("LDAP_PORT") or (636 if mode == "ldaps" else 389)
    ips = _allowed_target(host, port)
    conn = ldapmin.Connection(host, port, tls=mode, ca_pem=cfg("LDAP_CA_PEM"), connect_ip=ips[0])
    conn.open()
    try:
        conn.bind(cfg("LDAP_BIND_DN"), cfg("LDAP_BIND_PASSWORD"))
    except Exception:
        conn.close()
        raise
    return conn


# ---- results ---------------------------------------------------------------------------------------------------------

_NUMBER_RE = re.compile(r"[0-9+*#()\-.\s/]{2,40}")


def _clean_number(n: str) -> str:
    n = n.strip()
    return re.sub(r"[^0-9+*#]", "", n) if _NUMBER_RE.fullmatch(n) else ""


def _to_people(entries) -> list[dict]:
    name_attr = cfg("LDAP_ATTR_NAME").lower()
    people = []
    for _dn_, attrs in entries:
        name = (attrs.get(name_attr) or [""])[0].strip()[:128]
        nums: list[str] = []
        for a in _number_attrs():
            for v in attrs.get(a.lower(), []):
                n = _clean_number(v)
                if n and n not in nums:
                    nums.append(n)
        if name and nums:
            people.append({"name": name, "numbers": nums[:6]})
    return people


def _fetch(filt: str, limit: int) -> list[dict]:
    full = f"(&{cfg('LDAP_USER_FILTER')}{filt})"
    attrs = [cfg("LDAP_ATTR_NAME"), *_number_attrs()]
    with closing(_connect()) as conn:
        return _to_people(conn.search(cfg("LDAP_BASE_DN"), full, attrs, size_limit=limit, time_limit=5))


# ---- cache + rate limit ----------------------------------------------------------------------------------------------

_cache: OrderedDict[tuple, tuple[float, list[dict]]] = OrderedDict()
_hits: dict[tuple[str, int], deque[float]] = defaultdict(deque)
_sem = asyncio.Semaphore(4)


class RateLimited(Exception):
    pass


def rate_check(user_id: int, bucket: str = "search") -> None:
    now = time.monotonic()
    q = _hits[(bucket, user_id)]
    while q and q[0] < now - 60:
        q.popleft()
    if len(q) >= RATE_LIMIT:
        raise RateLimited
    q.append(now)
    if len(_hits) > 10000:
        for k in [k for k, v in _hits.items() if not v or v[-1] < now - 60]:
            del _hits[k]


def _fingerprint() -> tuple:
    keys = ("LDAP_SERVER", "LDAP_BASE_DN", "LDAP_USER_FILTER", "LDAP_SEARCH_FILTER", "LDAP_ATTR_NAME")
    return tuple(cfg(k) for k in (*keys, "LDAP_ATTR_NUMBERS", "LDAP_MAX_RESULTS", "LDAP_BIND_DN"))


async def _cached(kind: str, key: str, make) -> list[dict]:
    ck = (kind, key, _fingerprint())
    hit = _cache.get(ck)
    if hit and hit[0] > time.monotonic():
        _cache.move_to_end(ck)
        return hit[1]
    async with _sem:
        res = await asyncio.to_thread(make)
    _cache[ck] = (time.monotonic() + CACHE_TTL, res)
    _cache.move_to_end(ck)
    while len(_cache) > CACHE_SIZE:
        _cache.popitem(last=False)
    return res


def clear_cache() -> None:
    _cache.clear()


async def search(q: str) -> list[dict]:
    """Directory people matching `q` ([{name, numbers}]), at most LDAP_MAX_RESULTS. [] when not configured."""
    q = " ".join(q.split())
    if not enabled() or not MIN_QUERY <= len(q) <= MAX_QUERY:
        return []
    limit = min(cfg("LDAP_MAX_RESULTS"), HARD_MAX_RESULTS)
    filt = ldapmin.build_filter(cfg("LDAP_SEARCH_FILTER"), q)
    return await _cached("s", q.lower(), lambda: _fetch(filt, limit))


def _same_number(stored: str, digits: str) -> bool:
    """Exact digit match; suffix match (country code / trunk prefix) only when both sides have 7+ digits."""
    if not stored:
        return False
    if len(stored) >= 7 and len(digits) >= 7:
        return stored.endswith(digits) or digits.endswith(stored)
    return stored == digits


async def lookup(number: str) -> dict | None:
    """Reverse lookup: the person owning `number` (matched on its last 10 digits), or None."""
    digits = re.sub(r"\D", "", number)
    if not enabled() or len(digits) < 4:
        return None
    tail = digits[-10:]
    # Short numbers (extensions) filter on every digit so a 4-digit tail cannot match a crowd; long numbers use the last
    # 4 (directories store them formatted, "555-0142", which a longer contiguous run would miss) and are matched below.
    last4 = ldapmin.escape_filter_value(tail if len(tail) < 7 else tail[-4:])
    filt = "(|" + "".join(f"({a}=*{last4}*)" for a in _number_attrs()) + ")"

    def make() -> list[dict]:
        people = _fetch(filt, HARD_MAX_RESULTS)
        return [p for p in people if any(_same_number(re.sub(r"\D", "", n), tail) for n in p["numbers"])]

    found = await _cached("l", tail, make)
    return found[0] if found else None


def test_connection() -> dict:
    """Admin check (blocking): connect, bind, read the base entry. Never raises; returns {ok, message}."""
    if not cfg("LDAP_SERVER"):
        return {"ok": False, "message": "No server is configured."}
    try:
        with closing(_connect()) as conn:
            conn.search(cfg("LDAP_BASE_DN"), "(objectClass=*)", ["1.1"], size_limit=1, scope=ldapmin.SCOPE_BASE)
            n = len(conn.search(cfg("LDAP_BASE_DN"), cfg("LDAP_USER_FILTER"), ["1.1"], size_limit=5))
    except LdapError as exc:
        return {"ok": False, "message": str(exc)}
    except Exception as exc:  # noqa: BLE001
        log.warning("LDAP test failed: %s", exc)
        return {"ok": False, "message": f"unexpected error ({exc.__class__.__name__})"}
    more = "+" if n >= 5 else ""
    return {"ok": True, "message": f"Connected and signed in. {n}{more} matching entries found under the search base."}
