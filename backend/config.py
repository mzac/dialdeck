"""Runtime configuration, read once from the environment."""

import logging
import os
import secrets
from pathlib import Path

log = logging.getLogger("dialdeck")


def _bool(name: str, default: bool) -> bool:
    v = os.getenv(name)
    if v is None or v == "":
        return default
    return v.strip().lower() in ("1", "true", "yes", "on")


def _int(name: str, default: int) -> int:
    v = os.getenv(name)
    return int(v) if v not in (None, "") else default


VERSION = os.getenv("DIALDECK_VERSION", "dev")
DATA_DIR = Path(os.getenv("DATA_DIR", "/data"))
STATIC_DIR = Path(os.getenv("STATIC_DIR", Path(__file__).resolve().parent.parent / "static"))

ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin").strip().lower() or "admin"
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")  # empty → "admin", shown on login page until changed

# true forces the Secure flag; false means "auto": Secure whenever the request is HTTPS
# (X-Forwarded-Proto from a trusted proxy counts), so it just works behind an HTTPS proxy.
COOKIE_SECURE = _bool("COOKIE_SECURE", False)
SESSION_HOURS = _int("SESSION_HOURS", 168)

# Asterisk / media
ASTERISK_ENABLED = _bool("ASTERISK_ENABLED", True)
ASTERISK_RUN_DIR = Path(os.getenv("ASTERISK_RUN_DIR", "/tmp/dialdeck-asterisk"))
EXTERNAL_IP = os.getenv("EXTERNAL_IP", "").strip()  # public/LAN IP browsers use to reach RTP
RTP_START = _int("RTP_START", 10000)
RTP_END = _int("RTP_END", 10099)
SIP_PORT = _int("SIP_PORT", 5060)  # local port Asterisk uses toward PBXs/providers
# Asterisk-internal ports on 127.0.0.1 (change only if they clash, e.g. with Kubernetes hostNetwork)
ASTERISK_HTTP_PORT = _int("ASTERISK_HTTP_PORT", 8088)
ASTERISK_AMI_PORT = _int("ASTERISK_AMI_PORT", 5038)

# ICE servers handed to the browser (optional)
STUN_URL = os.getenv("STUN_URL", "").strip()
TURN_URL = os.getenv("TURN_URL", "").strip()
TURN_USERNAME = os.getenv("TURN_USERNAME", "")
TURN_PASSWORD = os.getenv("TURN_PASSWORD", "")

# Contact for push services (VAPID "sub" claim): a mailto: or https: URL
VAPID_SUBJECT = os.getenv("VAPID_SUBJECT", "https://github.com/mzac/dialdeck")

# Reverse-proxy (forward-auth) sign-in: trust a username header set by Authelia, Authentik, oauth2-proxy...
AUTH_PROXY_HEADER = os.getenv("AUTH_PROXY_HEADER", "").strip()  # e.g. Remote-User
AUTH_PROXY_AUTOCREATE = _bool("AUTH_PROXY_AUTOCREATE", False)
AUTH_PROXY_GROUPS_HEADER = os.getenv("AUTH_PROXY_GROUPS_HEADER", "").strip()  # e.g. Remote-Groups
AUTH_PROXY_ADMIN_GROUP = os.getenv("AUTH_PROXY_ADMIN_GROUP", "").strip()
# Direct peers allowed to set the header: comma-separated IPs/CIDRs. Required when AUTH_PROXY_HEADER is set, never
# inherited from FORWARDED_ALLOW_IPS, and "*" / 0.0.0.0/0 / ::/0 are refused (header auth stays off, see sso.py).
AUTH_PROXY_TRUSTED_IPS = os.getenv("AUTH_PROXY_TRUSTED_IPS", "").strip()

# OpenID Connect login (authorization code + PKCE)
OIDC_ISSUER = os.getenv("OIDC_ISSUER", "").strip().rstrip("/")
OIDC_CLIENT_ID = os.getenv("OIDC_CLIENT_ID", "").strip()
OIDC_CLIENT_SECRET = os.getenv("OIDC_CLIENT_SECRET", "").strip()
OIDC_REDIRECT_URL = os.getenv("OIDC_REDIRECT_URL", "").strip()  # default: <request origin>/api/auth/oidc/callback
OIDC_LABEL = os.getenv("OIDC_LABEL", "SSO").strip() or "SSO"
OIDC_ADMIN_GROUP = os.getenv("OIDC_ADMIN_GROUP", "").strip()
OIDC_GROUPS_CLAIM = os.getenv("OIDC_GROUPS_CLAIM", "groups").strip() or "groups"
OIDC_AUTOCREATE = _bool("OIDC_AUTOCREATE", False)
# Link a *pre-existing* local account to the first OIDC subject that claims its username. Off by default (account
# takeover risk). Even when on: never admin accounts; an email fallback needs email_verified=true.
OIDC_LINK_BY_USERNAME = _bool("OIDC_LINK_BY_USERNAME", False)
OIDC_SESSION_HOURS = _int("OIDC_SESSION_HOURS", 24)  # lifetime of sessions created by an OIDC sign-in
OIDC_ENABLED = bool(OIDC_ISSUER and OIDC_CLIENT_ID)

# GET/POST /api/admin/backup hands out a copy of the master secret: off unless explicitly enabled (use the CLI)
ADMIN_BACKUP_HTTP = _bool("ADMIN_BACKUP_HTTP", False)

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()


def secret_key() -> bytes:
    """Master secret for session signing and SIP password encryption.

    SECRET_KEY from the environment wins. Otherwise one is generated and kept in
    /data/secret.key (convenient, but then the key sits next to the database).
    """
    env = os.getenv("SECRET_KEY", "").strip()
    if env:
        return env.encode()
    path = DATA_DIR / "secret.key"
    if path.exists():
        return path.read_text().strip().encode()
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    key = secrets.token_urlsafe(48)
    path.write_text(key)
    path.chmod(0o600)
    log.warning("SECRET_KEY not set; generated one in %s. Back it up: without it saved SIP passwords are lost.", path)
    return key.encode()
