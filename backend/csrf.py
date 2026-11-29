"""Same-origin checks: CSRF protection for /api and the Origin check for the phone WebSocket.

The session cookie is SameSite=Lax, which already stops cross-site POSTs in current browsers. This is the second layer
(old browsers, same-site sibling hosts, SameSite quirks). For an unsafe request (POST/PUT/PATCH/DELETE) on /api:

1. `Sec-Fetch-Site` present (every current browser sends it): must be `same-origin` or `none` (typed/bookmarked).
   `same-site` (a sibling subdomain) is only accepted when `Origin` also matches this host.
2. otherwise `Origin` present: its host must be this host (Host header, X-Forwarded-Host from a trusted proxy, or the
   PUBLIC_URL host).
3. neither header (curl, scripts, tests, very old browsers): allowed, unless the request carries the session cookie
   *and* a non-JSON body. A cross-site HTML form can only send form/multipart/text bodies, so a cookie-bearing form
   POST is refused while `curl -b cookie -H 'Content-Type: application/json'` and body-less calls keep working.
"""

import logging
from urllib.parse import urlparse

from starlette.datastructures import Headers
from starlette.responses import JSONResponse

from . import config, sso

log = logging.getLogger("dialdeck.csrf")

UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


def _own_hosts(headers: Headers, scope) -> set[str]:
    hosts = {headers.get("host", "").strip().lower()}
    fwd = headers.get("x-forwarded-host")
    if fwd and sso.forwarded_peer_trusted(scope):  # only a trusted proxy may say what the public host is
        hosts.add(fwd.split(",")[0].strip().lower())
    if config.PUBLIC_URL:
        hosts.add(urlparse(config.PUBLIC_URL).netloc.lower())
    hosts.discard("")
    return hosts


def origin_matches(headers: Headers, scope) -> bool:
    origin = headers.get("origin")
    if not origin or origin == "null":
        return False
    return urlparse(origin).netloc.lower() in _own_hosts(headers, scope)


def origin_mismatch_detail(headers: Headers, scope) -> str:
    """What a refused cross-origin check saw, for the server log: the usual cause is a reverse proxy that rewrites Host
    without a trusted-proxy setting (FORWARDED_ALLOW_IPS / PUBLIC_URL)."""
    peer = (scope.get("client") or ("?",))[0]
    return (
        f"Origin={headers.get('origin')!r} Host={headers.get('host')!r} "
        f"X-Forwarded-Host={headers.get('x-forwarded-host')!r} peer={peer} "
        f"accepted hosts={sorted(_own_hosts(headers, scope))} - behind a reverse proxy, keep the original Host "
        "(or set PUBLIC_URL, and trust the proxy's address in FORWARDED_ALLOW_IPS)"
    )


def allowed(scope, headers: Headers) -> bool:
    site = headers.get("sec-fetch-site")
    if site in ("same-origin", "none"):
        return True
    if site == "same-site":
        return origin_matches(headers, scope)
    if site:  # cross-site
        return False
    if headers.get("origin"):
        return origin_matches(headers, scope)
    from .auth import COOKIE_NAME

    if COOKIE_NAME + "=" not in headers.get("cookie", ""):
        return True
    ctype = headers.get("content-type", "").split(";")[0].strip().lower()
    has_body = headers.get("content-length", "0") not in ("", "0") or "transfer-encoding" in headers
    return not has_body or ctype == "application/json" or ctype.endswith("+json")


class CsrfMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] in UNSAFE:
            path = scope["path"]
            rel = path.removeprefix(scope.get("root_path", ""))
            if (rel.startswith("/api/") or path.startswith(config.under_base("/api/"))) and not allowed(
                scope, Headers(scope=scope)
            ):
                h = Headers(scope=scope)
                log.warning(
                    "cross-site request blocked: %s %s Sec-Fetch-Site=%r %s",
                    scope["method"],
                    path,
                    h.get("sec-fetch-site"),
                    origin_mismatch_detail(h, scope),
                )
                await JSONResponse({"detail": "Cross-site request blocked"}, status_code=403)(scope, receive, send)
                return
        await self.app(scope, receive, send)
