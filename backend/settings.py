"""Admin-editable settings: environment variable > database (app_settings) > default.

`config.py` forwards attribute reads of every key in SPECS here (PEP 562), so existing `config.TURN_URL` style readers
become live without changes. A value set in the environment always wins and shows up locked in the GUI.

Apply classes: "live" (next read), "rtp_reload" (Asterisk reloads RTP config, new calls only), "asterisk_restart"
(Asterisk has to restart; never done behind the admin's back). Secrets are encrypted at rest and never returned.
"""

import json
import logging
import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from . import crypto, netguard, schemas
from .netguard import PUSH_ALLOWED_DEFAULT

log = logging.getLogger("dialdeck.settings")
audit = logging.getLogger("dialdeck.audit")

GROUPS: list[tuple[str, str]] = [
    ("network", "Network & NAT"),
    ("media", "Media (RTP)"),
    ("ice", "ICE (STUN / TURN)"),
    ("signin", "Sign-in & sessions"),
    ("oidc", "Single sign-on (OIDC)"),
    ("proxy", "Reverse-proxy sign-in"),
    ("push", "Notifications (push)"),
    ("backup", "Backups"),
    ("defaults", "Defaults"),
    ("logging", "Logging"),
]
RING_REGIONS = ("na", "uk", "eu", "au", "jp")
LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR")


class SettingsError(Exception):
    def __init__(self, errors: dict[str, str]):
        super().__init__("invalid settings")
        self.errors = errors


class LockedError(Exception):
    def __init__(self, keys: list[str]):
        super().__init__("locked by environment")
        self.keys = keys


@dataclass(frozen=True)
class Spec:
    key: str
    type: str  # bool | int | str | secret | enum
    default: Any
    group: str
    label: str
    help: str
    apply: str = "live"  # live | rtp_reload | asterisk_restart
    sensitive: bool = False
    validate: Callable[[Any], Any] | None = None
    options: tuple[str, ...] = ()
    min: int | None = None
    max: int | None = None
    placeholder: str = ""

    @property
    def env_name(self) -> str:
        return self.key


def _int_range(lo: int, hi: int) -> Callable[[int], int]:
    def check(v: int) -> int:
        if not lo <= v <= hi:
            raise ValueError(f"must be between {lo} and {hi}")
        return v

    return check


def _trusted_ips(v: str) -> str:
    from . import sso

    v = v.strip()
    if not v:
        return ""
    problem = sso._parse_trusted(v)[1]
    if problem:
        raise ValueError(f"unusable: {problem}. List your reverse proxy's IPs or CIDRs, e.g. 172.18.0.0/16")
    return v


def _oidc_issuer(v: str) -> str:
    return schemas.validate_http_url(v).rstrip("/")


def _public_url(v: str) -> str:
    """PUBLIC_URL: https://host[:port][/base], no query, fragment or credentials."""
    from urllib.parse import urlparse

    v = schemas.validate_http_url(v).rstrip("/")
    if not v:
        return ""
    u = urlparse(v)
    if u.query or u.fragment or u.params or u.username or u.password or "?" in v or "#" in v:
        raise ValueError("must not contain a query, fragment or credentials")
    if u.path and (
        not re.fullmatch(r"(/[A-Za-z0-9._-]+)+", u.path) or ".." in u.path.split("/") or "." in u.path.split("/")
    ):
        raise ValueError("the path may only contain letters, digits, . _ - (e.g. /dialdeck)")
    return v


def _ringtone(v: str) -> str:
    """DEFAULT_RINGTONE: empty, or builtin:<id> with a known built-in id."""
    from .api.ringtones import builtin_ids

    v = v.strip()
    if not v:
        return ""
    if not v.startswith("builtin:") or v[len("builtin:") :] not in builtin_ids():
        raise ValueError("pick one of the built-in ringtones (builtin:<id>)")
    return v


def _label128(v: str) -> str:
    return schemas.validate_label(v, max_len=128)


def _label256(v: str) -> str:
    return schemas.validate_label(v, max_len=256)


def _secret(v: str) -> str:
    return schemas._secret(v)


_S = Spec
SPECS: dict[str, Spec] = {
    s.key: s
    for s in [
        _S("EXTERNAL_IP", "str", "", "network", "Public / LAN IP for media",
           "The IP address browsers and your PBX use to reach this server's audio. Set it when calls connect but "
           "there is no sound, or when running behind NAT. Leave empty to detect automatically.",
           apply="asterisk_restart", validate=schemas.validate_external_ip, placeholder="203.0.113.10"),
        _S("PUBLIC_URL", "str", "", "network", "Public URL",
           "The address users type to reach DialDeck, including any sub-path (https://phone.example.com or "
           "https://example.com/dialdeck). Passkeys use its host as the relying-party ID and its origin "
           "(HTTPS and a host name, not an IP address); set it when DialDeck sits behind a proxy that rewrites the "
           "Host header. Unset, passkeys fall back to the host the browser used.",
           validate=_public_url, placeholder="https://phone.example.com/dialdeck"),
        _S("UPSTREAM_TRUSTED_NETS", "str", "", "network", "Trusted upstream networks",
           "Incoming calls on an account are only accepted from the address(es) its server name resolves to. Add "
           "the networks your PBX or provider also sends calls from (clusters, provider ranges, a Docker gateway): "
           "CIDR or addresses, separated by commas. Applies to every account; picked up within 30 seconds.",
           validate=schemas.validate_cidr_list, placeholder="203.0.113.0/24, 198.51.100.7"),
        _S("SIP_PORT", "int", 5060, "network", "SIP port (to the PBX)",
           "Local UDP/TCP port the phone server uses toward your PBX or provider. Restarts the phone server.",
           apply="asterisk_restart", validate=schemas.validate_port, min=1024, max=65535),
        _S("RTP_START", "int", 10000, "media", "RTP port range start",
           "First UDP port used for audio. The range must match the UDP ports you publish (Docker/Kubernetes port "
           "maps do not change by themselves).",
           apply="rtp_reload", validate=schemas.validate_port, min=1024, max=65535),
        _S("RTP_END", "int", 10099, "media", "RTP port range end",
           "Last UDP port used for audio. About 2 ports per simultaneous call; at most 10000 ports.",
           apply="rtp_reload", validate=schemas.validate_port, min=1024, max=65535),
        _S("STUN_URL", "str", "", "ice", "STUN server",
           "Helps browsers and the phone server find their public address. Format stun:host:port. Applies to new "
           "calls after a media reload.",
           apply="rtp_reload", validate=schemas.validate_stun_url, placeholder="stun:stun.l.google.com:19302"),
        _S("TURN_URL", "str", "", "ice", "TURN server",
           "Relay for browsers behind strict firewalls. Format turn:host:port or turns:host:port?transport=tcp. "
           "Used by the next call.",
           validate=schemas.validate_turn_url, placeholder="turn:turn.example.com:3478"),
        _S("TURN_USERNAME", "str", "", "ice", "TURN username", "Username for the TURN server.", validate=_label128),
        _S("TURN_PASSWORD", "secret", "", "ice", "TURN password",
           "Password for the TURN server. Stored encrypted and never shown again.", validate=_secret),
        _S("SESSION_HOURS", "int", 168, "signin", "Session length (hours)",
           "How long a sign-in lasts before asking for the password again. 168 = one week.",
           validate=_int_range(1, 8760), min=1, max=8760),
        _S("REMEMBER_ME_ENABLED", "bool", True, "signin", "\"Keep me signed in\" option",
           "Show a \"Keep me signed in\" checkbox on the sign-in page. Off = every sign-in lasts the session length "
           "above, and sessions already remembered fall back to it. The choice only ever lengthens a session "
           "(never shorter than the session length)."),
        _S("REMEMBER_ME_DAYS", "int", 30, "signin", "Keep me signed in (days)",
           "How long a sign-in lasts when the person ticks \"Keep me signed in\" (1 to 365 days). Also applies to "
           "passkey and SSO sign-ins. Lowering it, or turning the option off, also shortens sessions that are "
           "already remembered, at once. Revoking a device still ends it too.",
           validate=_int_range(1, 365), min=1, max=365),
        _S("COOKIE_SECURE", "bool", False, "signin", "Always mark cookies Secure",
           "Off = automatic (Secure whenever the request is HTTPS). Turn on to force it; sign-in then needs HTTPS."),
        _S("PASSKEYS_ENABLED", "bool", True, "signin", "Passkeys",
           "Let people sign in with passkeys (fingerprint, face or device lock). A passkey counts as two-step "
           "sign-in. Needs HTTPS (or localhost) and a host name, not an IP address."),
        _S("OIDC_ISSUER", "str", "", "oidc", "Issuer URL",
           "The OpenID Connect provider (Authentik, Keycloak, Google...). SSO turns on when issuer and client ID "
           "are both set.", validate=_oidc_issuer, placeholder="https://auth.example.com/application/o/dialdeck/", sensitive=True),
        _S("OIDC_CLIENT_ID", "str", "", "oidc", "Client ID", "The client ID registered at your provider.",
           validate=_label256, sensitive=True),
        _S("OIDC_CLIENT_SECRET", "secret", "", "oidc", "Client secret",
           "Leave empty for public (PKCE-only) clients. Stored encrypted and never shown again.", validate=_secret, sensitive=True),
        _S("OIDC_REDIRECT_URL", "str", "", "oidc", "Redirect URL",
           "Register this at your provider. Empty = derived from the request, which is fragile behind a proxy.",
           validate=schemas.validate_http_url, placeholder="https://phone.example.com/api/auth/oidc/callback", sensitive=True),
        _S("OIDC_LABEL", "str", "SSO", "oidc", "Button label", 'Text on the sign-in button, e.g. "Authentik".',
           validate=schemas.validate_label),
        _S("OIDC_GROUPS_CLAIM", "str", "groups", "oidc", "Groups claim",
           "Name of the token claim that lists a user's groups.", validate=schemas.validate_label, sensitive=True),
        _S("OIDC_AUTOCREATE", "bool", False, "oidc", "Create accounts on first sign-in",
           "Automatically create a DialDeck user the first time someone signs in through SSO."),
        _S("OIDC_SESSION_HOURS", "int", 24, "oidc", "SSO session length (hours)",
           "Lifetime of sessions created by an SSO sign-in.", validate=_int_range(1, 8760), min=1, max=8760),
        _S("OIDC_ADMIN_GROUP", "str", "", "oidc", "SSO admin group",
           "Members of this group become admins (and lose it when removed). Needs your password to change.",
           sensitive=True, validate=schemas.validate_label),
        _S("OIDC_LINK_BY_USERNAME", "bool", False, "oidc", "Link existing accounts by username",
           "Let the first SSO identity that claims a local username take over that account (never admins). "
           "Account-takeover risk: only with a provider you fully control. Needs your password to change.",
           sensitive=True),
        _S("AUTH_PROXY_HEADER", "str", "", "proxy", "Username header",
           "Trust this header (e.g. Remote-User) set by Authelia, Authentik or oauth2-proxy as the signed-in user. "
           "Only requests from the trusted IPs below are believed. Needs your password to change.",
           sensitive=True, validate=schemas.validate_header_name, placeholder="Remote-User"),
        _S("AUTH_PROXY_TRUSTED_IPS", "str", "", "proxy", "Trusted proxy IPs",
           'Comma-separated IPs or CIDRs of your reverse proxy. Required with a username header; "*" and '
           "0.0.0.0/0 are refused. Needs your password to change.",
           sensitive=True, validate=_trusted_ips, placeholder="172.18.0.0/16"),
        _S("AUTH_PROXY_AUTOCREATE", "bool", False, "proxy", "Create accounts for new proxy users",
           "Create a DialDeck user the first time the proxy vouches for an unknown name.", sensitive=True),
        _S("AUTH_PROXY_GROUPS_HEADER", "str", "", "proxy", "Groups header",
           "Header listing the user's groups, e.g. Remote-Groups.",
           sensitive=True, validate=schemas.validate_header_name),
        _S("AUTH_PROXY_ADMIN_GROUP", "str", "", "proxy", "Proxy admin group", "Members of this group become admins.",
           sensitive=True, validate=schemas.validate_label),
        _S("VAPID_SUBJECT", "str", "https://github.com/mzac/dialdeck", "push", "Push contact",
           "Contact address push services can use to reach you: mailto:you@example.com or an https:// URL.",
           validate=schemas.validate_vapid_subject, placeholder="mailto:admin@example.com"),
        _S("PUSH_ALLOWED_HOSTS", "str", PUSH_ALLOWED_DEFAULT, "push", "Allowed push services",
           "Web Push endpoints DialDeck will contact (names, *.suffix, name:port). Independent of the outbound hosts "
           "list; private and loopback addresses are always refused. Change only for a self-hosted push service.",
           validate=netguard.validate_hosts, sensitive=True),
        _S("ADMIN_BACKUP_HTTP", "bool", False, "backup", "Allow backup download in the browser",
           "Lets admins download an encrypted backup (it contains the master secret) from More. Off = use the CLI. "
           "Needs your password to change.", sensitive=True),
        _S("DEFAULT_RING_REGION", "enum", "", "defaults", "Default ring region",
           "Ringback style for users who have not chosen their own. Empty = guess from the browser.",
           options=RING_REGIONS),
        _S("DEFAULT_RINGTONE", "str", "", "defaults", "Default ringtone",
           "Ringtone id for users who have not picked one. Empty = built-in.", validate=_ringtone),
        _S("LOG_LEVEL", "enum", "INFO", "logging", "Log level",
           "How chatty the server log is. Takes effect now; Asterisk's own verbosity changes at its next restart.",
           options=LOG_LEVELS),
        _S("LOG_BUFFER_LINES", "int", 5000, "logging", "Log viewer buffer (lines)",
           "How many recent Asterisk and DialDeck log lines the admin log viewer keeps in memory (secrets removed).",
           validate=_int_range(500, 50000), min=500, max=50000),
    ]
}  # fmt: skip

# Environment-only values, listed read-only on the page for reference: (name, help, secret).
ENV_ONLY: list[tuple[str, str, bool]] = [
    ("DATA_DIR", "Where the database and uploads live.", False),
    ("STATIC_DIR", "Folder the web app is served from.", False),
    ("SECRET_KEY", "Master secret for sessions and stored SIP passwords.", True),
    ("DIALDECK_VERSION", "Build version.", False),
    ("ASTERISK_ENABLED", "Run the phone server (Asterisk).", False),
    ("ASTERISK_RUN_DIR", "Where generated phone-server config lives (never /data).", False),
    ("ASTERISK_HTTP_PORT", "Asterisk-internal HTTP port on 127.0.0.1.", False),
    ("ASTERISK_AMI_PORT", "Asterisk-internal management port on 127.0.0.1.", False),
    ("FORWARDED_ALLOW_IPS", "Proxies whose X-Forwarded-* headers are believed.", False),
    ("ADMIN_USERNAME", "Bootstrap admin name (first start only).", False),
    ("ADMIN_PASSWORD", "Bootstrap admin password (first start only).", True),
    ("BASE_PATH", "Serve the app under a sub-path such as /dialdeck (reverse proxy at https://host/dialdeck).", False),
    ("DIALDECK_SETTINGS_LOCKED", "true freezes this page (settings only from the environment).", False),
]

_cache: dict[str, Any] = {}  # key -> decoded DB value (secrets decrypted)
_pending: set[str] = set()


def register(group: tuple[str, str], specs: dict[str, Spec]) -> None:
    """Add a settings group (id, label) and its specs. Feature modules call this once at import/startup; a duplicate
    key raises, so two features can never silently share a setting."""
    dup = [k for k in specs if k in SPECS]
    if dup:
        raise ValueError(f"duplicate settings key(s): {', '.join(sorted(dup))}")
    for k, s in specs.items():
        if s.key != k:
            raise ValueError(f"settings key mismatch: {k!r} vs {s.key!r}")
        if s.group != group[0]:
            raise ValueError(f"setting {k} belongs to group {s.group!r}, not {group[0]!r}")
    if group[0] not in dict(GROUPS):
        GROUPS.append(group)
    SPECS.update(specs)


# ---- reading -----------------------------------------------------------------------------------------------------


def env_value(key: str) -> str | None:
    v = os.getenv(SPECS[key].env_name)
    return v if v not in (None, "") else None


def _parse_env(spec: Spec, raw: str) -> Any:
    raw = raw.strip()
    try:
        if spec.type == "bool":
            return raw.lower() in ("1", "true", "yes", "on")
        if spec.type == "int":
            return int(raw)
        if spec.type == "enum":
            v = raw.upper() if spec.key == "LOG_LEVEL" else raw.lower()
            return v if v in spec.options else spec.default
        v = raw.rstrip("/") if spec.key == "OIDC_ISSUER" else raw
        if spec.validate and spec.type in ("str", "secret"):
            v = spec.validate(v)
        return v
    except ValueError:
        log.warning("%s in the environment is not a valid %s; using the default", spec.env_name, spec.type)
        return spec.default


def source(key: str) -> str:
    if env_value(key) is not None:
        return "env"
    return "db" if key in _cache else "default"


def get(key: str) -> Any:
    spec = SPECS[key]
    raw = env_value(key)
    if raw is not None:
        v = _parse_env(spec, raw)
    elif key in _cache:
        v = _cache[key]
    else:
        v = spec.default
    if key in ("OIDC_LABEL", "OIDC_GROUPS_CLAIM") and not v:
        v = spec.default
    return v


def locked_all() -> bool:
    from . import config

    return config.SETTINGS_LOCKED


def pending() -> str:
    return "asterisk_restart" if "asterisk_restart" in _pending else "rtp_reload" if _pending else "none"


def clear_pending() -> None:
    _pending.clear()


async def load(db: AsyncSession) -> None:
    """Fill the cache from the database (lifespan, right after create_all)."""
    from .models_settings import AppSetting

    _cache.clear()
    _pending.clear()
    for row in (await db.scalars(select(AppSetting))).all():
        spec = SPECS.get(row.key)
        if not spec:
            continue
        try:
            v = json.loads(row.value_json)
            v = crypto.decrypt(v, crypto.ctx_setting(row.key)) if spec.type == "secret" else v
            if spec.validate and spec.type != "secret" and v is not None:
                v = spec.validate(v)
            _cache[row.key] = v
        except Exception:  # noqa: BLE001
            log.warning("ignoring unreadable or invalid stored value for %s (SECRET_KEY changed?)", row.key)
    apply_live(set(SPECS))


# ---- describing (never includes secrets) ----------------------------------------------------------------------------


def describe(key: str) -> dict:
    s = SPECS[key]
    v = get(key)
    return {
        "key": key,
        "label": s.label,
        "help": s.help,
        "group": s.group,
        "type": s.type,
        "options": list(s.options),
        "min": s.min,
        "max": s.max,
        "placeholder": s.placeholder,
        "value": None if s.type == "secret" else v,
        "secret_set": bool(v) if s.type == "secret" else None,
        "default": None if s.type == "secret" else s.default,
        "source": source(key),
        "locked": locked_all() or env_value(key) is not None,
        "env_locked": env_value(key) is not None,
        "env_var": s.env_name,
        "apply": s.apply,
        "sensitive": s.sensitive,
    }


def env_only_items() -> list[dict]:
    out = []
    for name, help_, secret in ENV_ONLY:
        raw = os.getenv(name, "")
        out.append(
            {
                "env_var": name,
                "help": help_,
                "secret": secret,
                "set": bool(raw.strip()),
                "value": None if secret else raw,
            }
        )
    return out


# ---- validation -------------------------------------------------------------------------------------------------


def _coerce(spec: Spec, v: Any) -> Any:
    if spec.type == "bool":
        if not isinstance(v, bool):
            raise ValueError("must be true or false")
        return v
    if spec.type == "int":
        if isinstance(v, bool) or not isinstance(v, int):
            raise ValueError("must be a whole number")
        return spec.validate(v) if spec.validate else v
    if not isinstance(v, str):
        raise ValueError("must be text")
    if spec.type == "enum":
        v = v.strip()
        v = v.upper() if spec.key == "LOG_LEVEL" else v.lower()
        if v not in spec.options:
            raise ValueError("must be one of " + ", ".join(spec.options))
        return v
    if len(v) > 1024:
        raise ValueError("too long")
    return spec.validate(v) if spec.validate else v


def validate(changes: dict[str, Any]) -> tuple[dict[str, Any], set[str], dict[str, str]]:
    """-> (to_write, to_reset, errors). null / empty text resets a key to its default."""
    write: dict[str, Any] = {}
    reset: set[str] = set()
    errors: dict[str, str] = {}
    for key, v in changes.items():
        spec = SPECS.get(key)
        if not spec:
            errors[key] = "Unknown setting"
            continue
        if v is None or (isinstance(v, str) and v.strip() == ""):
            reset.add(key)
            continue
        try:
            write[key] = _coerce(spec, v)
        except ValueError as exc:
            errors[key] = str(exc)
    if errors:
        return write, reset, errors

    def eff(key: str) -> Any:
        if key in write:
            return write[key]
        return SPECS[key].default if key in reset else get(key)

    touched = set(write) | reset
    if touched & {"RTP_START", "RTP_END", "SIP_PORT"}:
        msg = schemas.validate_rtp_range(eff("RTP_START"), eff("RTP_END"), eff("SIP_PORT"))
        if msg:
            for k in ("RTP_START", "RTP_END", "SIP_PORT"):
                if k in touched:
                    errors[k] = msg
    if touched & {"AUTH_PROXY_HEADER", "AUTH_PROXY_TRUSTED_IPS"} and eff("AUTH_PROXY_HEADER"):
        from . import sso

        problem = sso._parse_trusted(eff("AUTH_PROXY_TRUSTED_IPS"))[1]
        if problem:
            errors["AUTH_PROXY_TRUSTED_IPS"] = f"A username header needs trusted proxy IPs ({problem})"
    return write, reset, errors


# ---- writing ----------------------------------------------------------------------------------------------------


def apply_live(keys: set[str]) -> None:
    if "LOG_LEVEL" in keys:
        logging.getLogger().setLevel(get("LOG_LEVEL"))
    if any(k.startswith("OIDC_") for k in keys):
        from . import sso

        sso._cache.clear()


async def put(db: AsyncSession, changes: dict[str, Any], actor: int | None) -> dict:
    """All-or-nothing. Raises LockedError (an env-set key) or SettingsError (validation). Returns what changed."""
    from .models import now
    from .models_settings import AppSetting

    locked = [k for k in changes if k in SPECS and env_value(k) is not None]
    if locked:
        raise LockedError(locked)
    write, reset, errors = validate(changes)
    if errors:
        raise SettingsError(errors)
    changed: list[str] = []
    for key, v in write.items():
        spec = SPECS[key]
        if spec.type != "secret" and (_cache[key] == v if key in _cache else v == spec.default):
            continue
        stored = crypto.encrypt(v, crypto.ctx_setting(key)) if spec.type == "secret" else v
        row = await db.get(AppSetting, key)
        if row:
            row.value_json, row.updated_by, row.updated_at = json.dumps(stored), actor, now()
        else:
            db.add(AppSetting(key=key, value_json=json.dumps(stored), updated_by=actor))
        changed.append(key)
    for key in reset:
        row = await db.get(AppSetting, key)
        if row:
            await db.delete(row)
            changed.append(key)
    await db.commit()
    for key in write:
        if key in changed:
            _cache[key] = write[key]
    for key in reset:
        _cache.pop(key, None)
    apply_live(set(changed))
    for key in changed:
        if SPECS[key].apply != "live":
            _pending.add(SPECS[key].apply)
    if changed:  # keys only: values (some are secrets) never go into logs
        audit.info("settings changed by user %s: %s", actor, ", ".join(sorted(changed)))
    return {"changed": sorted(changed)}
