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
