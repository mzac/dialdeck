"""Single sign-on: trusted reverse-proxy header auth and OpenID Connect (authorization code + PKCE)."""

import asyncio
import base64
import hashlib
import ipaddress
import json
import logging
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from functools import lru_cache

import jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from . import config
from .auth import hash_password
from .crypto import derive
from .models import User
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
def _parse_trusted(value: str):
    nets, star = [], False
    for item in value.split(","):
        item = item.strip()
        if item == "*":
            star = True
        elif item:
            try:
                nets.append(ipaddress.ip_network(item, strict=False))
            except ValueError:
                log.warning("ignoring invalid trusted proxy address %r", item)
    return star, tuple(nets)


def peer_trusted(host: str | None) -> bool:
    star, nets = _parse_trusted(config.AUTH_PROXY_TRUSTED_IPS)
    if star:
        return True
    try:
        ip = ipaddress.ip_address(host or "")
    except ValueError:
        return False
    return any(ip in n for n in nets)


def _groups(raw: str) -> set[str]:
    return {g.strip() for g in re.split(r"[,|;]", raw) if g.strip()}


def proxy_header_active(request) -> bool:
    """True when header auth is on and this request carries the header from a trusted direct peer."""
    return bool(
        config.AUTH_PROXY_HEADER
        and request.headers.get(config.AUTH_PROXY_HEADER)
        and peer_trusted(peer_host(request.scope))
    )


async def proxy_user(request, db: AsyncSession) -> User | None:
    """The user named by the trusted proxy header, or None if header auth doesn't apply to this request."""
    if not proxy_header_active(request):
        return None
    raw = request.headers[config.AUTH_PROXY_HEADER]
    username = raw.strip().lower()
    if not USERNAME_RE.match(username):
        return None
    groups_raw = request.headers.get(config.AUTH_PROXY_GROUPS_HEADER, "") if config.AUTH_PROXY_GROUPS_HEADER else ""
    is_admin = bool(config.AUTH_PROXY_ADMIN_GROUP and config.AUTH_PROXY_ADMIN_GROUP in _groups(groups_raw))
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
        await db.commit()
        log.info("created user %r from proxy header", username)
    elif is_admin and user.role != "admin" and not user.is_disabled:
        user.role = "admin"
        await db.commit()
    return None if user.is_disabled else user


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
    """Verify signature (against the JWKS), iss, aud, exp and nonce. Returns the claims."""
    try:
        header = jwt.get_unverified_header(token)
        keys = jwt.PyJWKSet.from_dict(key_set).keys
        kid = header.get("kid")
        matches = [k for k in keys if kid is None or k.key_id == kid]
        if not matches:
            raise OIDCError("no matching signing key")
        claims = jwt.decode(
            token,
            matches[0].key,
            algorithms=ID_TOKEN_ALGS,
            audience=client_id,
            issuer=issuer,
            leeway=30,
            options={"require": ["exp", "iss", "aud", "sub"]},
        )
    except jwt.PyJWTError as exc:
        raise OIDCError(f"invalid id_token: {exc}") from exc
    if not isinstance(claims.get("nonce"), str) or not secrets.compare_digest(claims["nonce"], nonce):
        raise OIDCError("nonce mismatch")
    return claims


def pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def pack_state(state: str, nonce: str, verifier: str) -> str:
    exp = datetime.now(timezone.utc) + timedelta(minutes=10)
    return jwt.encode({"s": state, "n": nonce, "v": verifier, "exp": exp}, derive("oidc-state"), algorithm="HS256")


def unpack_state(token: str) -> dict | None:
    try:
        return jwt.decode(token, derive("oidc-state"), algorithms=["HS256"])
    except jwt.PyJWTError:
        return None


def username_from_claims(claims: dict) -> str | None:
    name = claims.get("preferred_username")
    if not isinstance(name, str) or not name.strip():
        email = claims.get("email")
        name = email.split("@")[0] if isinstance(email, str) and "@" in email else ""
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
