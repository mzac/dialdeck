"""SIP server discovery through DNS SRV (RFC 3263 / RFC 2782), done by DialDeck instead of Asterisk.

Applies to an account whose server is a domain name (not an IP) and whose port the user left empty. DialDeck looks up
`_sip._udp.<domain>` (UDP accounts) or `_sip._tcp.<domain>` (TCP accounts), picks a target by priority and weight,
resolves its address and hands render.py a `SrvTarget`, which becomes the endpoint's and registration's
`outbound_proxy`. The domain stays in the From/To/Request-URI. No SRV record: nothing changes (domain:5060 through the
system resolver, as before).

The account's transport is respected as chosen. DialDeck has no TLS transport, so `_sips._tcp` is not queried.

Results are cached per profile: TTL clamped to 5 min .. 1 h, so a changed record is picked up within the hour; a
profile whose registration is failing is looked up again (at most once a minute). A lookup that fails (timeout,
SERVFAIL) keeps the previous result. The caller re-renders a profile only when its result changed.
"""

import asyncio
import ipaddress
import logging
import random
import socket
import time
from dataclasses import dataclass, replace

from . import dnssrv
from .asterisk.render import ProfileConf, SrvTarget
from .schemas import HOST_RE

log = logging.getLogger("dialdeck.srv")

MIN_TTL = 300
MAX_TTL = 3600
FAIL_RETRY = 60  # after a failed lookup, and the shortest gap between registration-failure lookups
TOTAL_TIMEOUT = 8.0  # for all lookups of one pass

# What was last written to Asterisk, by profile id. The refresh loop compares against it.
applied: dict[int, SrvTarget | None] = {}


@dataclass
class _Entry:
    key: tuple[str, str]  # (domain, transport): a changed server or transport invalidates it
    target: SrvTarget | None
    resolved_at: float
    expires: float


_cache: dict[int, _Entry] = {}


def forget(pid: int) -> None:
    _cache.pop(pid, None)
    applied.pop(pid, None)


def eligible(c: ProfileConf) -> bool:
    """A domain name with no explicit port. IP literals and explicit ports never use SRV (current behaviour)."""
    if c.port_explicit:
        return False
    try:
        ipaddress.ip_address(c.server_host)
        return False
    except ValueError:
        return True


def service_name(domain: str, transport: str) -> str:
    return f"_sip._{'tcp' if transport == 'tcp' else 'udp'}.{domain}"


def order(records: list[dnssrv.SrvRecord], prefer: tuple[str, int] | None = None, rng=random) -> list[dnssrv.SrvRecord]:
    """RFC 2782 order: ascending priority; inside a priority, weighted random. `prefer` (the previous target) is moved first inside its priority
    group when it is still offered, so a re-lookup does not flip between equal targets and re-register for nothing."""
    out: list[dnssrv.SrvRecord] = []
    for prio in sorted({r.priority for r in records}):
        group = [r for r in records if r.priority == prio]
        if prefer:
            pref = [r for r in group if (r.target, r.port) == prefer]
            if pref:
                out.append(pref[0])
                group.remove(pref[0])
        while group:
            # zero-weight records go first in the running-sum list (RFC 2782) so they keep a small chance
            group.sort(key=lambda r: r.weight != 0)
            total = sum(r.weight for r in group)
            pick = group[-1]
            if total == 0:  # all weights zero: any of them, evenly
                pick = rng.choice(group)
            else:
                point = rng.randint(0, total)
                acc = 0
                for r in group:
                    acc += r.weight
                    if acc >= point:
                        pick = r
                        break
            out.append(pick)
            group.remove(pick)
    return out


def _vetted(ip: str) -> bool:
    """A server on this machine or a metadata/link-local/multicast address is never a SIP server worth following."""
    a = ipaddress.ip_address(ip)
    if a.version == 6 and a.ipv4_mapped:
        a = a.ipv4_mapped
    return not (a.is_loopback or a.is_unspecified or a.is_multicast or a.is_link_local or a.is_reserved)


def _addresses(host: str) -> list[str]:
    """A/AAAA of the SRV target through the system resolver (IPv4 first: the transports bind 0.0.0.0)."""
    if not HOST_RE.match(host):
        return []
    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_DGRAM)
    except OSError:
        return []
    ips = []
    for info in infos:
        ip = str(info[4][0]).split("%", 1)[0]
        try:
            if _vetted(ip) and ip not in ips:
                ips.append(ip)
        except ValueError:
            continue
    return sorted(ips, key=lambda i: ":" in i)


def lookup(
    domain: str,
    transport: str,
    prefer: tuple[str, int] | None = None,
    *,
    query=dnssrv.query_srv,
    addresses=_addresses,
) -> tuple[SrvTarget | None, int]:
    """(target or None, ttl seconds). Raises dnssrv.DnsError when the lookup failed (keep the old result)."""
    answer = query(service_name(domain, transport))
    ttl = min(max(answer.ttl, MIN_TTL), MAX_TTL)
    recs = [r for r in answer.records if 1 <= r.port <= 65535 and HOST_RE.match(r.target)]
    chosen: tuple[dnssrv.SrvRecord, list[str]] | None = None
    pool: list[str] = []
    for rec in order(recs, prefer)[:12]:
        ips = addresses(rec.target)
        if ips and chosen is None:
            chosen = (rec, ips)
        pool.extend(i for i in ips if i not in pool)
    if chosen is None:
        return None, ttl
    rec, ips = chosen
    return SrvTarget(ips[0], rec.port, rec.target, tuple(pool)), ttl


async def _resolve_one(c: ProfileConf, now: float, old: _Entry | None) -> None:
    key = (c.server_host, c.transport)
    prefer = (old.target.target, old.target.port) if old and old.target and old.key == key else None
    try:
        target, ttl = await asyncio.to_thread(lookup, c.server_host, c.transport, prefer)
    except (dnssrv.DnsError, ValueError) as exc:
        log.warning("profile %s: SRV lookup for %s failed: %s", c.id, c.server_host, exc)
        keep = old.target if old and old.key == key else None
        _cache[c.id] = _Entry(key, keep, now, now + FAIL_RETRY)
        return
    if target and (not old or old.target != target):
        log.info(
            "profile %s: %s found via DNS SRV: %s:%s (%s)", c.id, c.server_host, target.ip, target.port, target.target
        )
    _cache[c.id] = _Entry(key, target, now, now + ttl)


async def attach(confs: list[ProfileConf], retry: frozenset[int] = frozenset()) -> list[ProfileConf]:
    """Fill in `srv` for eligible profiles, looking up the ones that are new, expired or listed in `retry`.

    `retry` = profiles whose registration is failing: looked up again unless they were looked up within FAIL_RETRY.
    """
    now = time.monotonic()
    ids = {c.id for c in confs}
    for pid in [i for i in _cache if i not in ids]:
        forget(pid)
    todo = []
    for c in confs:
        if not eligible(c):
            _cache.pop(c.id, None)
            continue
        e = _cache.get(c.id)
        stale = (
            e is None
            or e.key != (c.server_host, c.transport)
            or now >= e.expires
            or (c.id in retry and now - e.resolved_at >= FAIL_RETRY)
        )
        if stale:
            todo.append((c, e))
    if todo:
        try:
            await asyncio.wait_for(asyncio.gather(*(_resolve_one(c, now, e) for c, e in todo)), TOTAL_TIMEOUT)
        except TimeoutError:
            for c, e in todo:  # a stuck resolver must never block start-up or a save: retry soon, keep what we had
                if _cache.get(c.id) is e:
                    _cache[c.id] = _Entry((c.server_host, c.transport), e.target if e else None, now, now + FAIL_RETRY)
    return [replace(c, srv=_cache[c.id].target) if c.id in _cache else c for c in confs]


def found(pid: int) -> SrvTarget | None:
    """The SRV result in use for a profile (status page)."""
    e = _cache.get(pid)
    return e.target if e else None
