"""Who may send an account's inbound calls: the ACL on each `pN-up` endpoint.

Inbound requests reach `pN-up` through the registration's `line=` token. Without a source check anybody who learns the
token (it is not secret: it is in every INVITE the PBX sends) could ring the user. The endpoint therefore only accepts
requests from the addresses the account's server name resolves to (A/AAAA, and the SRV target when SRV is used) plus
the admin's "Trusted upstream networks" setting. Resolution is repeated by the refresh loop (profiles.py); a failed
lookup keeps the last good answer.
"""

import asyncio
import ipaddress
import logging
import socket
import time
from dataclasses import replace

from . import config
from .asterisk.render import ProfileConf
from .schemas import refused_server_address

log = logging.getLogger("dialdeck.upstream")

CACHE_SECONDS = 30
_cache: dict[str, tuple[float, tuple[str, ...]]] = {}


def _lookup(host: str) -> tuple[str, ...]:
    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_DGRAM)
    except OSError:
        return ()
    return tuple(sorted({str(i[4][0]).split("%", 1)[0] for i in infos}))


def _vet(ips: tuple[str, ...]) -> tuple[str, ...]:
    out = []
    for ip in ips:
        try:
            if not refused_server_address(ipaddress.ip_address(ip)):
                out.append(ip)
        except ValueError:
            continue
    return tuple(out)


async def resolve(host: str, now: float | None = None) -> tuple[str, ...]:
    try:
        return (str(ipaddress.ip_address(host.strip("[]"))),)
    except ValueError:
        pass
    now = time.monotonic() if now is None else now
    hit = _cache.get(host)
    if hit and now - hit[0] < CACHE_SECONDS:
        return hit[1]
    try:
        ips = _vet(await asyncio.wait_for(asyncio.to_thread(_lookup, host), 5))
    except TimeoutError:
        ips = ()
    if not ips and hit:
        ips = hit[1]  # keep the last good answer through a DNS hiccup
    _cache[host] = (now, ips)
    return ips


def trusted_nets() -> tuple[str, ...]:
    raw = str(getattr(config, "UPSTREAM_TRUSTED_NETS", "") or "")
    return tuple(i for i in raw.replace(",", " ").split() if i)


async def attach(confs: list[ProfileConf]) -> list[ProfileConf]:
    """Set `upstream_nets` on every profile: the resolved server address(es), the SRV target, the trusted networks."""
    extra = trusted_nets()
    hosts = {c.server_host for c in confs}
    for gone in [h for h in _cache if h not in hosts]:
        del _cache[gone]
    out = []
    for c in confs:
        nets = list(await resolve(c.server_host))
        if c.srv:
            nets.append(c.srv.ip)
            nets.extend(c.srv.pool)  # in-dialog requests may come from any target of the SRV pool
        nets.extend(extra)
        out.append(replace(c, upstream_nets=tuple(dict.fromkeys(nets))))
    return out
