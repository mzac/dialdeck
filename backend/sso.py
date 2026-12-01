"""Single sign-on: trusted reverse-proxy header auth and OpenID Connect (authorization code + PKCE)."""

import asyncio
import base64
import hashlib
import ipaddress
import json
import logging
import os
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from functools import lru_cache

import jwt
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from . import config
from .auth import hash_password
from .crypto import derive
from .models import User
from .models_ops import OidcLink, UserTotp
from .schemas import USERNAME_RE

log = logging.getLogger("dialdeck.sso")

# ---- trusted proxy header ---------------------------------------------------------------


def install_peer_capture() -> None:
    """Remember the *direct* TCP peer before uvicorn's --proxy-headers rewrites scope["client"].

    Once a trusted proxy is in front of us, scope["client"] is the end user's address from X-Forwarded-For, so it
    can't tell us whether the request really came through the proxy. This records the real peer in
    scope["dialdeck_peer"]. Clients can't forge it: ASGI scope keys aren't taken from request headers.
    """
    try:
        from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware
    except ImportError:  # pragma: no cover
        return
    if getattr(ProxyHeadersMiddleware, "_dialdeck_patched", False):
        return
    original = ProxyHeadersMiddleware.__call__

    async def __call__(self, scope, receive, send):
        if scope.get("type") in ("http", "websocket") and scope.get("client"):
            scope["dialdeck_peer"] = scope["client"][0]
        return await original(self, scope, receive, send)

    ProxyHeadersMiddleware.__call__ = __call__
    ProxyHeadersMiddleware._dialdeck_patched = True


def peer_host(scope) -> str | None:
    if "dialdeck_peer" in scope:
        return scope["dialdeck_peer"]
    client = scope.get("client")  # no uvicorn proxy middleware (tests, --no-proxy-headers): this is the peer
    return client[0] if client else None


@lru_cache(maxsize=8)
def _parse_trusted(value: str) -> tuple[tuple, str | None]:
    """(networks, problem). Any wildcard or invalid entry makes the whole setting unusable (fail closed)."""
    nets, problem = [], None
    for item in value.split(","):
        item = item.strip()
        if not item:
            continue
        if item == "*":
            problem = "'*' would let anyone set the header"
            continue
        try:
            net = ipaddress.ip_network(item, strict=False)
        except ValueError:
            problem = f"{item!r} is not an IP address or CIDR"
            continue
        if net.prefixlen == 0:
            problem = f"{item} matches every address"
            continue
        nets.append(net)
    if not nets and not problem:
        problem = "it is empty"
    return tuple(nets), problem


def proxy_auth_problem() -> str | None:
    """Why header auth is unusable (None when it is fine or not configured)."""
    if not config.AUTH_PROXY_HEADER:
        return None
    return _parse_trusted(config.AUTH_PROXY_TRUSTED_IPS)[1]


def proxy_auth_enabled() -> bool:
    return bool(config.AUTH_PROXY_HEADER) and proxy_auth_problem() is None


def validate_startup() -> None:
    """Log configuration mistakes once at startup."""
    problem = proxy_auth_problem()
    if problem:
        log.error(
            "AUTH_PROXY_HEADER is set but AUTH_PROXY_TRUSTED_IPS is unusable (%s): header sign-in is DISABLED. "
            "List your reverse proxy's IPs/CIDRs explicitly (never '*'); FORWARDED_ALLOW_IPS is not consulted.",
            problem,
        )
    if config.AUTH_PROXY_ADMIN_GROUP and not config.AUTH_PROXY_GROUPS_HEADER:
        log.error(
            "AUTH_PROXY_ADMIN_GROUP is set but AUTH_PROXY_GROUPS_HEADER is not: no group is ever seen, so the admin "
            "group is IGNORED (roles are left as they are). Set AUTH_PROXY_GROUPS_HEADER too."
        )
    if config.OIDC_ENABLED and not config.OIDC_REDIRECT_URL:
        log.warning(
            "OIDC_REDIRECT_URL is not set: the callback URL is derived from the request's Host header. "
            "Set it to https://<your host>/api/auth/oidc/callback."
        )


def peer_trusted(host: str | None) -> bool:
    nets, problem = _parse_trusted(config.AUTH_PROXY_TRUSTED_IPS)
    if problem:
        return False
    try:
        ip = ipaddress.ip_address(host or "")
    except ValueError:
        return False
    return any(ip in n for n in nets)


def _groups(raw: str) -> set[str]:
    return {g.strip() for g in re.split(r"[,|;]", raw) if g.strip()}


def request_from_trusted_proxy(request) -> bool:
    """Header auth is on and the direct TCP peer is a trusted proxy (whether or not the header is present)."""
    return proxy_auth_enabled() and peer_trusted(peer_host(request.scope))


def proxy_header_active(request) -> bool:
    """True when header auth is on and this request carries the header from a trusted direct peer."""
    return bool(request_from_trusted_proxy(request) and request.headers.get(config.AUTH_PROXY_HEADER))


async def sync_admin_role(db: AsyncSession, user: User, is_admin: bool, configured: bool, source: str) -> None:
    """Make the role follow the SSO group (promote *and* demote) when an admin group is configured.

    The last active admin is never demoted. Caller commits.
    """
    if not configured or user.is_disabled:
        return
    if is_admin and user.role != "admin":
        user.role = "admin"
        log.info("promoted %r to admin from %s group", user.username, source)
    elif not is_admin and user.role == "admin":
        others = await db.scalar(
            select(func.count()).where(User.role == "admin", User.is_disabled.is_(False), User.id != user.id)
        )
        if others:
            user.role = "user"
            log.info("demoted %r to user: no longer in the %s admin group", user.username, source)
        else:
            log.warning(
                "%r is not in the %s admin group but is the last active admin: not demoted", user.username, source
            )


async def delete_user_auth_data(db: AsyncSession, user_id: int) -> None:
    """Remove a user's TOTP secret and OIDC links. SQLite only cascades when PRAGMA foreign_keys is on, so call this
    when deleting a user. Does not commit."""
    await db.execute(delete(UserTotp).where(UserTotp.user_id == user_id))
    await db.execute(delete(OidcLink).where(OidcLink.user_id == user_id))


async def proxy_user(request, db: AsyncSession) -> User | None:
    """The user named by the trusted proxy header, or None if header auth doesn't apply to this request."""
    if not proxy_header_active(request):
        return None
    raw = request.headers[config.AUTH_PROXY_HEADER]
    username = raw.strip().lower()
    if not USERNAME_RE.match(username):
        return None
    groups_raw = request.headers.get(config.AUTH_PROXY_GROUPS_HEADER, "") if config.AUTH_PROXY_GROUPS_HEADER else ""
    group_sync = bool(config.AUTH_PROXY_ADMIN_GROUP and config.AUTH_PROXY_GROUPS_HEADER)  # no header: never demote
    is_admin = bool(group_sync and config.AUTH_PROXY_ADMIN_GROUP in _groups(groups_raw))
    user = await db.scalar(select(User).where(User.username == username))
    if not user:
        if not config.AUTH_PROXY_AUTOCREATE:
            return None
        user = User(
            username=username,
            password_hash=hash_password(secrets.token_urlsafe(32)),
            role="admin" if is_admin else "user",
        )
        db.add(user)
        try:
            await db.commit()
            log.info("created user %r from proxy header", username)
        except IntegrityError:  # a concurrent first request created it
            await db.rollback()
            user = await db.scalar(select(User).where(User.username == username))
            if not user:
                return None
    if user.is_disabled:
        return None
    if group_sync:
        before = user.role
        await sync_admin_role(db, user, is_admin, True, "proxy")
        if user.role != before:
            await db.commit()
    return user


# ---- OIDC -------------------------------------------------------------------------------

ID_TOKEN_ALGS = ["RS256", "RS384", "RS512", "PS256", "PS384", "PS512", "ES256", "ES384", "ES512", "EdDSA"]
_cache: dict[str, tuple[float, dict]] = {}


class OIDCError(Exception):
    pass


def _http(url: str, data: dict | None = None) -> dict:
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:  # noqa: S310  (operator-configured issuer)
            return json.loads(r.read(1_000_000))
    except urllib.error.HTTPError as exc:
        raise OIDCError(f"{url} returned {exc.code}") from exc
    except (OSError, ValueError) as exc:
        raise OIDCError(f"could not reach {url}: {exc}") from exc


async def _cached(key: str, loader, ttl: float = 3600, force: bool = False) -> dict:
    hit = _cache.get(key)
    if hit and not force and time.monotonic() - hit[0] < ttl:
        return hit[1]
    value = await asyncio.to_thread(loader)
    _cache[key] = (time.monotonic(), value)
    return value


async def discovery() -> dict:
    url = config.OIDC_ISSUER + "/.well-known/openid-configuration"
    doc = await _cached("disc", lambda: _http(url))
    if str(doc.get("issuer", "")).rstrip("/") != config.OIDC_ISSUER:
        raise OIDCError("issuer in discovery document doesn't match OIDC_ISSUER")
    return doc


async def jwks(force: bool = False) -> dict:
    uri = (await discovery())["jwks_uri"]
    return await _cached("jwks", lambda: _http(uri), ttl=600, force=force)


def validate_id_token(token: str, key_set: dict, issuer: str, client_id: str, nonce: str) -> dict:
    """Verify signature (against the JWKS), iss, aud, azp, exp and nonce. Returns the claims."""
    try:
        header = jwt.get_unverified_header(token)
        keys = [k for k in jwt.PyJWKSet.from_dict(key_set).keys if k.public_key_use in (None, "sig")]
        kid = header.get("kid")
        # With a kid use that key; without one try every signing key (a JWKS may hold several).
        candidates = [k for k in keys if k.key_id == kid] if kid is not None else keys
        if not candidates:
            raise OIDCError("no matching signing key")
        claims, last = None, None
        for key in candidates:
            try:
                claims = jwt.decode(
                    token,
                    key.key,
                    algorithms=ID_TOKEN_ALGS,
                    audience=client_id,
                    issuer=issuer,
                    leeway=30,
                    options={"require": ["exp", "iss", "aud", "sub"]},
                )
                break
            except (jwt.InvalidSignatureError, jwt.InvalidAlgorithmError) as exc:
                last = exc  # wrong key of several: try the next
        if claims is None:
            raise last or OIDCError("no matching signing key")
    except jwt.PyJWTError as exc:
        raise OIDCError(f"invalid id_token: {exc}") from exc
    aud, azp = claims["aud"], claims.get("azp")
    if azp is not None and azp != client_id:
        raise OIDCError("id_token was issued to a different authorized party (azp)")
    if isinstance(aud, list) and len(aud) > 1 and azp != client_id:
        raise OIDCError("id_token has several audiences and no matching azp")
    if not isinstance(claims.get("nonce"), str) or not secrets.compare_digest(claims["nonce"], nonce):
        raise OIDCError("nonce mismatch")
    return claims


def pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def safe_next(path: str) -> str:
    """A same-site path to return to after re-confirming at the provider: never another origin."""
    if not path.startswith("/") or path.startswith("//") or "\\" in path or len(path) > 200:
        return "/"
    return path


def pack_state(
    state: str,
    nonce: str,
    verifier: str,
    connect_user: int | None = None,
    reauth_next: str | None = None,
    remember: bool = False,
) -> str:
    """Signed state cookie. `connect_user` marks the "Connect SSO" flow, bound to that signed-in user id; `reauth_next`
    marks a re-confirmation of the current session (where to go afterwards)."""
    exp = datetime.now(timezone.utc) + timedelta(minutes=10)
    claims = {"s": state, "n": nonce, "v": verifier, "exp": exp}
    if connect_user is not None:
        claims["c"] = connect_user
    if reauth_next is not None:
        claims["r"] = reauth_next
    if remember:
        claims["m"] = 1  # "Keep me signed in" ticked on the login page
    return jwt.encode(claims, derive("oidc-state"), algorithm="HS256")


def unpack_state(token: str) -> dict | None:
    try:
        return jwt.decode(token, derive("oidc-state"), algorithms=["HS256"])
    except jwt.PyJWTError:
        return None


def username_from_claims(claims: dict) -> str | None:
    """preferred_username, or the local part of the email only when the provider says it is verified."""
    name = claims.get("preferred_username")
    if not isinstance(name, str) or not name.strip():
        email = claims.get("email")
        verified = claims.get("email_verified") in (True, "true")
        name = email.split("@")[0] if verified and isinstance(email, str) and "@" in email else ""
    name = name.strip().lower()
    return name if USERNAME_RE.match(name) else None


def claims_are_admin(claims: dict) -> bool:
    groups = claims.get(config.OIDC_GROUPS_CLAIM)
    if isinstance(groups, str):
        groups = _groups(groups)
    return bool(config.OIDC_ADMIN_GROUP and isinstance(groups, (list, set)) and config.OIDC_ADMIN_GROUP in groups)


async def exchange_code(code: str, verifier: str, redirect_uri: str) -> dict:
    doc = await discovery()
    data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        "client_id": config.OIDC_CLIENT_ID,
        "code_verifier": verifier,
    }
    if config.OIDC_CLIENT_SECRET:
        data["client_secret"] = config.OIDC_CLIENT_SECRET
    return await asyncio.to_thread(_http, doc["token_endpoint"], data)


def forwarded_peer_trusted(scope) -> bool:
    """Is the direct TCP peer one of FORWARDED_ALLOW_IPS (uvicorn's setting, default 127.0.0.1)? Only then may
    X-Forwarded-* headers (Host here) be believed."""
    raw = os.getenv("FORWARDED_ALLOW_IPS", "127.0.0.1")
    if raw.strip() == "*":
        return True
    try:
        ip = ipaddress.ip_address(peer_host(scope) or "")
    except ValueError:
        return False
    for item in raw.split(","):
        try:
            if item.strip() and ip in ipaddress.ip_network(item.strip(), strict=False):
                return True
        except ValueError:
            continue
    return False
