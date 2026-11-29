"""Admin "setup checks": common misconfigurations, explained with a fix."""

import os
import re
import time

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import config, push, sso
from ..asterisk.manager import asterisk
from ..database import get_db
from ..logbuffer import buffer
from ..deps import require_admin
from ..models import SipProfile, User
from ..profiles import _decryptable

router = APIRouter(prefix="/api/system", tags=["system"])


_ACL_REJECT = re.compile(r"failed for '\[?([0-9a-fA-F:.]+?)\]?(?::\d+)?'.*Not match Endpoint ACL")


def acl_rejections(now: float | None = None, window: int = 3600) -> dict[str, int]:
    """Source address -> how many requests an upstream endpoint's ACL refused in the last hour (from Asterisk's own log
    lines: "Request 'BYE' from '...' failed for '203.0.113.7:5060' (callid: ...) - Not match Endpoint ACL")."""
    floor = (time.time() if now is None else now) - window
    out: dict[str, int] = {}
    for ln in buffer.query("asterisk", q="Not match Endpoint ACL", limit=5000):
        m = _ACL_REJECT.search(ln.text) if ln.ts >= floor else None
        if m:
            out[m[1]] = out.get(m[1], 0) + 1
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))


def _check(id: str, level: str, title: str, detail: str, fix: str = "") -> dict:
    return {"id": id, "level": level, "title": title, "detail": detail, "fix": fix}


@router.get("/checks")
async def checks(request: Request, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    out: list[dict] = []

    # Asterisk
    if not config.ASTERISK_ENABLED:
        out.append(
            _check(
                "asterisk",
                "warn",
                "Phone server disabled",
                "ASTERISK_ENABLED=false: calls can't work.",
                "Remove ASTERISK_ENABLED=false.",
            )
        )
    else:
        state = (await asterisk.status())["asterisk"]
        if state == "up":
            out.append(_check("asterisk", "ok", "Phone server (Asterisk) is running", ""))
        else:
            out.append(
                _check(
                    "asterisk", "error", "Phone server (Asterisk) is not running", f"Current state: {state}.",
                    "Check the container logs (LOG_LEVEL=DEBUG shows Asterisk output).",
                )
            )  # fmt: skip

    profiles = (await db.scalars(select(SipProfile))).all()
    enabled = [p for p in profiles if p.is_enabled]

    # Media / NAT
    if config.EXTERNAL_IP:
        out.append(
            _check(
                "external_ip", "ok", "EXTERNAL_IP is set", f"Browsers and the PBX are told to use {config.EXTERNAL_IP}."
            )
        )
    else:
        out.append(
            _check(
                "external_ip", "warn", "EXTERNAL_IP is not set",
                "Behind Docker or NAT the PBX is told to send audio and incoming calls to the container's internal "
                "address. Incoming calls and audio then often fail, and browsers outside the host may get no audio.",
                "Set EXTERNAL_IP to the address of this host as seen by your PBX and browsers, and publish the RTP UDP range.",
            )
        )  # fmt: skip
    n_ports = config.RTP_END - config.RTP_START + 1
    if n_ports < 4 * max(len(enabled), 1):
        out.append(
            _check(
                "rtp_range", "warn", "RTP port range is small",
                f"{n_ports} UDP ports for {len(enabled)} enabled account(s). A call uses 2 ports per leg.",
                "Widen RTP_START/RTP_END (and the published port range) to at least 4 ports per account.",
            )
        )  # fmt: skip
    else:
        out.append(
            _check("rtp_range", "ok", "RTP port range", f"{config.RTP_START}-{config.RTP_END} ({n_ports} ports).")
        )
    if config.STUN_URL or config.TURN_URL:
        out.append(_check("ice", "ok", "STUN/TURN configured", ""))
    else:
        out.append(
            _check(
                "ice", "info", "No STUN/TURN server configured",
                "Fine on a LAN or with EXTERNAL_IP and open UDP ports. Remote users behind strict NATs may get no audio.",
                "Set STUN_URL (and TURN_URL/TURN_USERNAME/TURN_PASSWORD) if remote browsers have one-way or no audio.",
            )
        )  # fmt: skip

    # Requests the upstream ACL refused (a provider's BYE/re-INVITE from an address we do not know)
    refused = acl_rejections()
    if refused:
        top = ", ".join(f"{ip} ({n}x)" for ip, n in list(refused.items())[:5])
        out.append(
            _check(
                "upstream_acl",
                "warn",
                "Requests from your SIP provider were refused by the upstream ACL",
                f"In the last hour: {top}. A refused BYE or re-INVITE can leave calls hanging or one-way.",
                "If these addresses belong to your provider, add their network under Settings > Network & NAT > "
                "Trusted upstream networks (UPSTREAM_TRUSTED_NETS).",
            )
        )

    # Cookies / HTTPS
    https = request.url.scheme == "https"
    if https:
        out.append(_check("https", "ok", "Served over HTTPS", "The session cookie is marked Secure automatically."))
    elif config.COOKIE_SECURE:
        out.append(
            _check(
                "https", "warn", "COOKIE_SECURE is on but this request is plain HTTP",
                "Browsers drop Secure cookies over HTTP, so sign-in may not stick.",
                "Use HTTPS (and X-Forwarded-Proto from a trusted proxy), or unset COOKIE_SECURE.",
            )
        )  # fmt: skip
    else:
        out.append(
            _check(
                "https", "warn", "Not using HTTPS",
                "Browsers only allow the microphone and push notifications on https:// (or localhost), and the "
                "session cookie travels unencrypted.",
                "Put a TLS reverse proxy in front (see docs/deployment.md).",
            )
        )  # fmt: skip

    # Secret key
    if os.getenv("SECRET_KEY", "").strip():
        out.append(_check("secret_key", "ok", "SECRET_KEY comes from the environment", ""))
    else:
        out.append(
            _check(
                "secret_key", "warn", "SECRET_KEY was generated and is stored in /data",
                "It sits next to the database. Lose it and saved SIP passwords must be re-entered.",
                "Back up /data/secret.key, or set SECRET_KEY in the environment.",
            )
        )  # fmt: skip

    # Accounts that can't be decrypted
    broken = [p.label for p in profiles if p.secret_ciphertext and not _decryptable(p)]
    if broken:
        out.append(
            _check(
                "needs_password", "warn", "Accounts need their password re-entered",
                "Can't decrypt the saved password for: " + ", ".join(broken[:10]) + ". SECRET_KEY probably changed.",
                "Edit each account and enter its SIP password again.",
            )
        )  # fmt: skip

    # Push
    try:
        push.public_key_b64()
        out.append(_check("vapid", "ok", "Push notification key present", ""))
    except Exception as exc:  # noqa: BLE001
        out.append(
            _check(
                "vapid", "warn", "Push notification key unavailable", str(exc) or type(exc).__name__,
                "Make sure /data is writable; the key is created at /data/vapid_private.pem.",
            )
        )  # fmt: skip

    # Header auth / OIDC
    if config.AUTH_PROXY_HEADER:
        problem = sso.proxy_auth_problem()
        if problem:
            out.append(
                _check(
                    "proxy_auth", "error", "Header sign-in is disabled",
                    f"AUTH_PROXY_TRUSTED_IPS is unusable: {problem}.",
                    "List your reverse proxy's IPs/CIDRs explicitly (never '*').",
                )
            )  # fmt: skip
        else:
            out.append(
                _check("proxy_auth", "ok", "Header sign-in is configured", f"Trusting {config.AUTH_PROXY_HEADER}.")
            )
    if config.OIDC_ISSUER or config.OIDC_CLIENT_ID:
        if not config.OIDC_ENABLED:
            out.append(
                _check(
                    "oidc", "error", "OIDC is half-configured", "Both OIDC_ISSUER and OIDC_CLIENT_ID are required.",
                    "Set both, or clear them.",
                )
            )  # fmt: skip
        elif not config.OIDC_REDIRECT_URL:
            out.append(
                _check(
                    "oidc", "warn", "OIDC_REDIRECT_URL is not set",
                    "The callback URL is derived from the request's Host header.",
                    "Set it to https://<your host>/api/auth/oidc/callback.",
                )
            )  # fmt: skip
        elif not config.OIDC_REDIRECT_URL.startswith("https://"):
            out.append(
                _check(
                    "oidc",
                    "warn",
                    "OIDC redirect URL is not HTTPS",
                    config.OIDC_REDIRECT_URL,
                    "Use an https:// callback URL.",
                )
            )
        else:
            out.append(_check("oidc", "ok", "OIDC is configured", f"Issuer {config.OIDC_ISSUER}."))
    return out
