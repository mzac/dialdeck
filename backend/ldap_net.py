"""Outbound-connection gate for the LDAP client.

TODO(integrator): H1's `backend/netguard.py` is the real SSRF layer. Once it is merged, replace the body of
`allowed_target()` with `return netguard.check_host(host, port, "ldap")` (same contract: returns the list of resolved
IPs to connect to, raises an exception when the target is refused; wrap it to raise `ldapmin.LdapError` or let the
caller map it) and delete the helpers below.

Until then this stand-in enforces the same rules: the host must be listed in OUTBOUND_ALLOWED_HOSTS (comma list of
exact names or `*.suffix`, optional `:port`; empty list = refused), and loopback / link-local / unspecified / multicast
addresses are always refused, whatever the allowlist says.
"""

import ipaddress
import os
import socket

from .ldapmin import LdapError


def _allowlist() -> list[str]:
    raw = os.getenv("OUTBOUND_ALLOWED_HOSTS", "")
    from . import settings

    if "OUTBOUND_ALLOWED_HOSTS" in settings.SPECS:
        raw = settings.get("OUTBOUND_ALLOWED_HOSTS") or ""
    return [e.strip().lower() for e in raw.split(",") if e.strip()]


def _listed(host: str, port: int) -> bool:
    host = host.lower()
    for entry in _allowlist():
        name, want = entry, ""
        if entry.count(":") == 1:
            name, want = entry.split(":")
        if want and want != str(port):
            continue
        if name == host or (name.startswith("*.") and host.endswith(name[1:]) and host != name[2:]):
            return True
    return False


def allowed_target(host: str, port: int) -> list[str]:
    """Resolve `host` and return the IPs the caller may connect to; raise LdapError when the target is not allowed."""
    if not _listed(host, port):
        raise LdapError("this server is not in the admin's allowed outbound hosts (OUTBOUND_ALLOWED_HOSTS)")
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        raise LdapError("could not resolve the server name") from None
    ips: list[str] = []
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_loopback or ip.is_link_local or ip.is_unspecified or ip.is_multicast:
            raise LdapError("loopback, link-local and multicast addresses are never allowed")
        if str(ip) not in ips:
            ips.append(str(ip))
    if not ips:
        raise LdapError("could not resolve the server name")
    return ips
