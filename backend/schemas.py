"""Request/response models. Anything that ends up in an Asterisk config file is validated strictly here."""

import ipaddress
import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

HOST_RE = re.compile(
    r"^(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)*[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$"
)
SIP_USER_RE = re.compile(r"^[A-Za-z0-9._~+\-!$%*]{1,64}$")
DISPLAY_RE = re.compile(r"^[\w .,'()\-]{0,64}$")
USERNAME_RE = re.compile(r"^[a-z0-9._-]{2,32}$")
CODECS = ("ulaw", "alaw", "g722", "opus")


def _host(v: str) -> str:
    v = v.strip().strip("[]")
    if ":" in v:  # only a bare IPv6 literal may contain colons (put ports in the Port field)
        try:
            return str(ipaddress.IPv6Address(v))
        except ValueError:
            raise ValueError("hostname or IP only; put the port in the Port field") from None
    if len(v) > 253 or not HOST_RE.match(v):
        raise ValueError("must be a hostname or IP address")
    return v


def _literal_ip(v: str):
    """The IP address `v` spells in any form the system resolver accepts (decimal, hex, short), or None."""
    try:
        return ipaddress.ip_address(v)
    except ValueError:
        pass
    if re.fullmatch(r"[0-9a-fA-FxX.]+", v):
        try:
            import socket

            return ipaddress.ip_address(socket.inet_ntoa(socket.inet_aton(v)))
        except (OSError, ValueError):
            pass
    return None


def refused_server_address(ip) -> bool:
    """Loopback, link-local and unspecified addresses are never a SIP server (private LAN ranges are fine)."""
    if getattr(ip, "ipv4_mapped", None):
        ip = ip.ipv4_mapped
    return ip.is_loopback or ip.is_link_local or ip.is_unspecified or ip.is_multicast


def _server_host(v: str) -> str:
    v = _host(v)
    ip = _literal_ip(v)
    if (ip is not None and refused_server_address(ip)) or v.lower() == "localhost" or v.lower().endswith(".localhost"):
        raise ValueError("loopback, link-local and unspecified addresses cannot be used as the server")
    return v


def validate_cidr_list(v: str) -> str:
    """UPSTREAM_TRUSTED_NETS: comma/space separated IPv4/IPv6 addresses or CIDRs, normalised, at most 64."""
    items = [i for i in re.split(r"[,\s]+", v.strip()) if i]
    if len(items) > 64:
        raise ValueError("at most 64 networks")
    out: list[str] = []
    for i in items:
        try:
            net = ipaddress.ip_network(i, strict=False)
        except ValueError:
            raise ValueError(f"not an address or CIDR network: {i[:40]}") from None
        if net.prefixlen > 0 and (net.network_address.is_loopback or net.network_address.is_link_local):
            raise ValueError("loopback and link-local networks are not allowed")
        if str(net) not in out:
            out.append(str(net))
    return ", ".join(out)


def _secret(v: str) -> str:
    if any(ord(c) < 32 or ord(c) == 127 for c in v):
        raise ValueError("control characters are not allowed")
    if v != v.strip():
        raise ValueError("leading/trailing spaces are not allowed")
    return v


# ---- auth / users -------------------------------------------------------------------


class LoginIn(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=256)


class ChangePasswordIn(BaseModel):
    current_password: str = Field(max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


class UserOut(BaseModel):
    id: int
    username: str
    role: str
    is_disabled: bool
    must_change_password: bool
    last_login_at: datetime | None = None
    lines_total: int | None = None  # only set by GET /api/users
    lines_registered: int | None = None
    totp_enabled: bool = False  # only set by GET /api/users
    passkey_count: int = 0  # only set by GET /api/users
    # only set by GET /api/auth/me: signs in through the identity provider (the UI offers an SSO re-confirm)
    sso_linked: bool = False

    model_config = {"from_attributes": True}


class UserCreate(BaseModel):
    username: str
    password: str = Field(min_length=1, max_length=256)
    role: Literal["admin", "user"] = "user"
    must_change_password: bool = False  # ask the user to pick their own password at first sign-in
    admin_password: str | None = Field(default=None, max_length=256)  # the acting admin's own, to re-authenticate
    admin_totp: str | None = Field(default=None, max_length=16)

    @field_validator("username")
    @classmethod
    def _u(cls, v: str) -> str:
        v = v.strip().lower()
        if not USERNAME_RE.match(v):
            raise ValueError("2-32 characters: a-z, 0-9, dot, dash, underscore")
        return v


class UserUpdate(BaseModel):
    role: Literal["admin", "user"] | None = None
    is_disabled: bool | None = None
    password: str | None = Field(default=None, min_length=1, max_length=256)
    must_change_password: bool | None = None
    admin_password: str | None = Field(default=None, max_length=256)  # re-authentication for role / password changes
    admin_totp: str | None = Field(default=None, max_length=16)


# ---- SIP profiles -------------------------------------------------------------------


class ProfileBase(BaseModel):
    label: str = Field(min_length=1, max_length=64)
    is_default: bool = False
    is_enabled: bool = True
    server_host: str
    server_port: int | None = Field(default=None, ge=1, le=65535)  # None = automatic (5060, or DNS SRV for a domain)
    transport: Literal["udp", "tcp"] = "udp"
    username: str
    auth_username: str = ""
    domain: str = ""
    display_name: str = ""
    codecs: list[Literal["ulaw", "alaw", "g722", "opus"]] = Field(default_factory=lambda: ["ulaw", "alaw"])
    expiry: int = Field(default=3600, ge=60, le=86400)

    @field_validator("server_host")
    @classmethod
    def _sh(cls, v: str) -> str:
        return _server_host(v)

    @field_validator("domain")
    @classmethod
    def _d(cls, v: str) -> str:
        return _host(v) if v.strip() else ""

    @field_validator("username")
    @classmethod
    def _user(cls, v: str) -> str:
        if not SIP_USER_RE.match(v):
            raise ValueError("letters, digits and . _ ~ + - ! $ % * only")
        return v

    @field_validator("auth_username")
    @classmethod
    def _auser(cls, v: str) -> str:
        if v and not SIP_USER_RE.match(v):
            raise ValueError("letters, digits and . _ ~ + - ! $ % * only")
        return v

    @field_validator("display_name")
    @classmethod
    def _dn(cls, v: str) -> str:
        if not DISPLAY_RE.match(v):
            raise ValueError("letters, digits, spaces and . , ' ( ) - only")
        return v.strip()

    @field_validator("codecs")
    @classmethod
    def _codecs(cls, v: list[str]) -> list[str]:
        if not v:
            raise ValueError("pick at least one codec")
        return list(dict.fromkeys(v))


class ProfileCreate(ProfileBase):
    password: str = Field(min_length=1, max_length=128)

    @field_validator("password")
    @classmethod
    def _pw(cls, v: str) -> str:
        return _secret(v)


class ProfileUpdate(ProfileBase):
    password: str | None = Field(default=None, max_length=128)  # None/"" = keep the saved one

    @field_validator("password")
    @classmethod
    def _pw(cls, v: str | None) -> str | None:
        return _secret(v) if v else None


# Line colours: mid-tones that read as a dot or stripe on both the light and dark theme.
PROFILE_COLORS = ["#3b82f6", "#22c55e", "#f97316", "#a855f7", "#ec4899", "#14b8a6", "#ef4444", "#eab308"]


class ProfileOut(BaseModel):
    """Never includes the SIP password, only whether one is set."""

    id: int
    owner_id: int
    label: str
    is_default: bool
    is_enabled: bool
    server_host: str
    server_port: int
    server_port_explicit: bool = True  # False: port left empty, so DNS SRV may choose it for a domain server
    transport: str
    username: str
    auth_username: str
    domain: str
    display_name: str
    codecs: list[str]
    expiry: int
    has_password: bool
    needs_password: bool = False  # saved password can't be decrypted (SECRET_KEY changed): re-enter it
    color: str = ""  # one of PROFILE_COLORS (stored choice, else a distinct auto-assigned default)


# ---- admin settings (values that reach Asterisk config or other trust decisions) -------------------------------------


def validate_external_ip(v: str) -> str:
    """EXTERNAL_IP: an IPv4/IPv6 literal (what browsers and the PBX use to reach RTP), or empty."""
    v = v.strip()
    if not v:
        return ""
    try:
        return str(ipaddress.ip_address(v))
    except ValueError:
        raise ValueError("must be an IPv4 or IPv6 address (e.g. 203.0.113.10)") from None


_STUN_RE = re.compile(r"^stun:(?P<host>[A-Za-z0-9.-]{1,253})(?::(?P<port>\d{1,5}))?$")


def validate_stun_url(v: str) -> str:
    """STUN_URL: stun:host[:port] (hostname charset only: the host is written into rtp.conf)."""
    v = v.strip()
    if not v:
        return ""
    m = _STUN_RE.match(v)
    if not m or not HOST_RE.match(m["host"]):
        raise ValueError("must look like stun:stun.example.com:3478")
    if m["port"] is not None and not 1 <= int(m["port"]) <= 65535:
        raise ValueError("port must be 1-65535")
    return v


_TURN_RE = re.compile(r"^turns?:[A-Za-z0-9.\[\]:-]{1,253}(\?transport=(udp|tcp))?$")


def validate_turn_url(v: str) -> str:
    v = v.strip()
    if not v:
        return ""
    if not _TURN_RE.match(v):
        raise ValueError("must look like turn:turn.example.com:3478 or turns:turn.example.com:5349?transport=tcp")
    return v


def validate_port(v: int) -> int:
    if not 1024 <= v <= 65535:
        raise ValueError("must be between 1024 and 65535")
    return v


def validate_rtp_range(start: int, end: int, sip_port: int) -> str | None:
    """Cross-field check for the media port range. Returns an error message or None."""
    if start >= end:
        return "RTP start must be lower than RTP end"
    if end - start + 1 > 10000:
        return "RTP range may cover at most 10000 ports"
    if start <= sip_port <= end:
        return "RTP range must not include the SIP port"
    return None


def validate_http_url(v: str, *, schemes: tuple[str, ...] = ("https", "http")) -> str:
    from urllib.parse import urlparse

    v = v.strip()
    if not v:
        return ""
    if any(ord(c) < 33 or ord(c) == 127 for c in v) or len(v) > 512:
        raise ValueError("must be a URL without spaces")
    u = urlparse(v)
    if u.scheme not in schemes or not u.hostname:
        raise ValueError("must be a full URL starting with " + " or ".join(s + "://" for s in schemes))
    return v


EMAIL_RE = re.compile(r"^[^\s@:]{1,64}@[A-Za-z0-9.-]{1,253}$")


def validate_vapid_subject(v: str) -> str:
    """Contact for push services: a mailto: address or an https: URL."""
    v = v.strip()
    if v.startswith("mailto:"):
        if not EMAIL_RE.match(v[7:]):
            raise ValueError("mailto: needs a valid email address, e.g. mailto:admin@example.com")
        return v
    if v.startswith("https://"):
        return validate_http_url(v, schemes=("https",))
    raise ValueError("must start with mailto: or https://")


HEADER_RE = re.compile(r"^[A-Za-z0-9-]{1,64}$")


def validate_header_name(v: str) -> str:
    v = v.strip()
    if v and not HEADER_RE.match(v):
        raise ValueError("must be an HTTP header name such as Remote-User")
    return v


def validate_label(v: str, *, max_len: int = 64) -> str:
    v = v.strip()
    if len(v) > max_len or any(ord(c) < 32 or ord(c) == 127 for c in v):
        raise ValueError(f"at most {max_len} characters, no control characters")
    return v


# ---- call screening (batch C3): everything here reaches the dialplan, so it is strict ------------------------------

_BLOCK_RE = re.compile(r"[0-9]{3,30}\*?")
_HHMM_RE = re.compile(r"([01][0-9]|2[0-3]):[0-5][0-9]")
_TZ_RE = re.compile(r"[A-Za-z0-9_+\-]+(/[A-Za-z0-9_+\-]+){0,2}")


def validate_block_entry(v: str) -> str:
    """A number to block: digits (3 to 30), with an optional trailing * meaning "any number starting with this"."""
    v = re.sub(r"[\s().\-]", "", v.strip())
    if v.startswith("+"):
        v = v[1:]
    if not _BLOCK_RE.fullmatch(v):
        raise ValueError("enter 3 to 30 digits, optionally ending in * for a prefix")
    return v


def validate_hhmm(v: str) -> str:
    if not isinstance(v, str) or not _HHMM_RE.fullmatch(v):
        raise ValueError("time must be HH:MM")
    return v


def validate_timezone(v: str) -> str:
    """IANA name (empty = the server's own zone). Checked against the tz database when it is installed."""
    import zoneinfo

    if v == "":
        return v
    if not isinstance(v, str) or len(v) > 64 or not _TZ_RE.fullmatch(v):
        raise ValueError("unknown time zone")
    known = zoneinfo.available_timezones()
    if known and v not in known:
        raise ValueError("unknown time zone")
    return v


class QuietWindow(BaseModel):
    """Days are 0 (Monday) to 6 (Sunday). An end before the start means the window runs past midnight."""

    days: list[int] = Field(min_length=1, max_length=7)
    start: str
    end: str

    @field_validator("days")
    @classmethod
    def _days(cls, v: list[int]) -> list[int]:
        if any(isinstance(d, bool) or not 0 <= d <= 6 for d in v):
            raise ValueError("days are 0 (Monday) to 6 (Sunday)")
        return sorted(set(v))

    @field_validator("start", "end")
    @classmethod
    def _t(cls, v: str) -> str:
        return validate_hhmm(v)

    @field_validator("end")
    @classmethod
    def _differs(cls, v: str, info) -> str:
        if v == info.data.get("start"):
            raise ValueError("start and end must differ")
        return v


class BlockIn(BaseModel):
    number: str = Field(min_length=1, max_length=64)
    label: str = Field(default="", max_length=64)

    @field_validator("number")
    @classmethod
    def _n(cls, v: str) -> str:
        return validate_block_entry(v)

    @field_validator("label")
    @classmethod
    def _l(cls, v: str) -> str:
        v = v.strip()
        if any(ord(c) < 32 for c in v):
            raise ValueError("label has control characters")
        return v


class ScreeningPrefsIn(BaseModel):
    anonymous: Literal["allow", "silence", "reject"] = "allow"
    quiet_enabled: bool = False
    quiet: list[QuietWindow] = Field(default_factory=list, max_length=7)
    timezone: str = Field(default="", max_length=64)
    bypass_favorites: bool = True
    bypass_contacts: list[int] = Field(default_factory=list, max_length=50)

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str) -> str:
        return validate_timezone(v)


POLICY_ENTRY_RE = re.compile(r"^[0-9+*#xX]{1,20}$")  # digits, + * #, and x = any digit
EMERGENCY_RE = re.compile(r"^[0-9]{2,6}$")


def _entries(v: list[str], pat: re.Pattern[str], what: str) -> list[str]:
    out: list[str] = []
    for item in v:
        item = item.strip().lower()
        if not pat.match(item):
            raise ValueError(f"{what}: '{item[:24]}' is not valid (digits, + * # and x for any digit; up to 20)")
        if item not in out:
            out.append(item)
    return out


class PolicyIn(BaseModel):
    """Admin-set outbound policy for one user. Every entry is validated here and again in render.validate_policy."""

    mode: Literal["open", "allowlist", "blocklist"] = "open"
    allow_numbers: list[str] = Field(default_factory=list, max_length=100)
    blocked_prefixes: list[str] = Field(default_factory=list, max_length=100)
    emergency_numbers: list[str] = Field(default_factory=lambda: ["911", "112", "999", "000"], max_length=10)

    @field_validator("allow_numbers")
    @classmethod
    def _allow(cls, v: list[str]) -> list[str]:
        return _entries(v, POLICY_ENTRY_RE, "Allowed numbers")

    @field_validator("blocked_prefixes")
    @classmethod
    def _blocked(cls, v: list[str]) -> list[str]:
        return _entries(v, POLICY_ENTRY_RE, "Blocked prefixes")

    @field_validator("emergency_numbers")
    @classmethod
    def _emerg(cls, v: list[str]) -> list[str]:
        out = _entries(v, EMERGENCY_RE, "Emergency numbers")
        if not out:
            raise ValueError("Keep at least one emergency number")
        return out


# ---- caller-ID privacy / Alert-Info (batch I3) -----------------------------------------------------------------------

ALERT_INFO_MODES = ("off", "ring", "intercom")
CID_PRIVACY_MODES = ("none", "header", "prefix")
CID_PREFIX_RE = re.compile(r"^[*#0-9]{1,6}$")


def validate_alert_info(v: str) -> str:
    if v not in ALERT_INFO_MODES:
        raise ValueError("alert_info must be off, ring or intercom")
    return v


def validate_cid_privacy(v: str) -> str:
    if v not in CID_PRIVACY_MODES:
        raise ValueError("cid_privacy must be none, header or prefix")
    return v


def validate_cid_prefix(v: str) -> str:
    """Star-code prefix that hides the number (e.g. *67): 1-6 of 0-9 * #, or empty."""
    v = v.strip(" ")
    if v and not CID_PREFIX_RE.fullmatch(v):
        raise ValueError("prefix may only contain 0-9, * and # (up to 6 characters)")
    return v
