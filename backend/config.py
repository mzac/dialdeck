"""Runtime configuration, read once from the environment."""

import logging
import os
import re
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


def _base_path() -> str:
    """BASE_PATH: serve the whole app under a sub-path (reverse proxy at https://host/dialdeck). "/" = the root."""
    v = os.getenv("BASE_PATH", "").strip().rstrip("/")
    if not v:
        return "/"
    if not re.fullmatch(r"(/[A-Za-z0-9._-]+)+", v) or any(seg in (".", "..") for seg in v.split("/")):
        raise SystemExit(f"BASE_PATH={v!r} is not valid: use a path like /dialdeck (letters, digits, . _ - only)")
    return v


BASE_PATH = _base_path()


def under_base(path: str = "/") -> str:
    """Prefix an absolute app path ("/api/x", "/?a=1") with BASE_PATH ("/" leaves it unchanged)."""
    return path if BASE_PATH == "/" else BASE_PATH + path


ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin").strip().lower() or "admin"
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")  # empty → "admin", shown on login page until changed

# Everything below is environment-only (read once). GUI-editable values (SESSION_HOURS, COOKIE_SECURE, EXTERNAL_IP,
# RTP_START/RTP_END, SIP_PORT, STUN_URL, TURN_*, VAPID_SUBJECT, AUTH_PROXY_*, OIDC_*, ADMIN_BACKUP_HTTP, LOG_LEVEL,
# DEFAULT_RING_REGION, DEFAULT_RINGTONE) are resolved live by backend/settings.py (env var > database > default):
# `config.NAME` still works for them through the module-level __getattr__ at the bottom of this file.
ASTERISK_ENABLED = _bool("ASTERISK_ENABLED", True)
ASTERISK_RUN_DIR = Path(os.getenv("ASTERISK_RUN_DIR", "/tmp/dialdeck-asterisk"))
# Asterisk-internal ports on 127.0.0.1 (change only if they clash, e.g. with Kubernetes hostNetwork)
ASTERISK_HTTP_PORT = _int("ASTERISK_HTTP_PORT", 8088)
ASTERISK_AMI_PORT = _int("ASTERISK_AMI_PORT", 5038)

# true freezes the Admin Settings page (GitOps / Kubernetes: configuration only through the environment)
SETTINGS_LOCKED = _bool("DIALDECK_SETTINGS_LOCKED", False)


def __getattr__(name: str):
    """PEP 562: live, GUI-editable settings. Only called for names not defined above."""
    from . import settings

    if name == "OIDC_ENABLED":
        return bool(settings.get("OIDC_ISSUER") and settings.get("OIDC_CLIENT_ID"))
    if name in settings.SPECS:
        return settings.get(name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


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
