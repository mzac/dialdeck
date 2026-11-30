"""Render Asterisk configuration.

Base files are static apart from a few runtime values. Per-profile objects are
rendered into pjsip_profiles.conf and extensions_profiles.conf.

Every value written here has been validated by `backend.schemas` (no newlines,
no config delimiters). `esc()` is a second line of defence.

Isolation: each profile gets its own pair of dialplan contexts. The browser
endpoint `pN-web` lands in `pN-out`, which can only Dial through `pN-up`.
Calls arriving on `pN-up` land in `pN-in`, which can only ring `pN-web`.
"""

import ipaddress
import re
from dataclasses import dataclass, field
from pathlib import Path

BROWSER_DOMAIN = "dialdeck"
WAKE_SECONDS = 30  # how long an incoming call waits for a pushed phone to come online
TEMPLATES = Path(__file__).parent / "templates"
# Built-in audio loopback in every profile's outbound context: answers locally and runs Echo(), no upstream call.
# Unlikely to collide with PBX feature codes (many PBXs use *43 for their own echo test, so *43 is NOT used here).
ECHO_TEST_EXTEN = "*7979"
MAILBOX_CONTEXT = "dialdeck"  # MWI mailboxes are "pN@dialdeck"


def mailbox_name(pid: int) -> str:
    return f"p{pid}@{MAILBOX_CONTEXT}"


@dataclass(frozen=True)
class DialRules:
    """Per-account number rewriting, applied in the profile's own outbound dialplan context."""

    plus_replacement: str = ""  # "+" becomes this, e.g. "011" or "00"
    strip_country_code: str = ""  # "+1555..." becomes "555..." (national dialing)
    outside_line_prefix: str = ""  # e.g. "9", prepended to numbers of at least min_length_for_prefix digits
    min_length_for_prefix: int = 7


_RULE_LIMITS = {"plus_replacement": 6, "strip_country_code": 4, "outside_line_prefix": 4}


def validate_rules(raw: object) -> DialRules:
    """Strict validation: digits only, short, known keys only. Raises ValueError."""
    if raw in (None, ""):
        return DialRules()
    if not isinstance(raw, dict):
        raise ValueError("dial rules must be an object")
    unknown = set(raw) - set(_RULE_LIMITS) - {"min_length_for_prefix"}
    if unknown:
        raise ValueError(f"unknown dial rule: {sorted(unknown)[0]}")
    vals: dict[str, object] = {}
    for key, limit in _RULE_LIMITS.items():
        v = raw.get(key, "")
        if not isinstance(v, str) or not re.fullmatch(r"[0-9]*", v) or len(v) > limit:
            raise ValueError(f"{key} must be at most {limit} digits")
        vals[key] = v
    n = raw.get("min_length_for_prefix", 7)
    if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= 30:
        raise ValueError("min_length_for_prefix must be a number from 1 to 30")
    vals["min_length_for_prefix"] = n
    return DialRules(**vals)  # type: ignore[arg-type]


_DOW = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
MAX_SCREEN_ENTRIES = 1000
_NUM_RE = re.compile(r"[0-9]{1,32}\*?")
_TIME_RE = re.compile(r"[0-2][0-9]:[0-5][0-9]")
_TZ_OK = re.compile(r"[A-Za-z0-9_+\-]+(/[A-Za-z0-9_+\-]+){0,2}")


@dataclass(frozen=True)
class Screening:
    """One user's call screening, rendered into each of their profiles' own `pN-in` context."""

    blocked: tuple[str, ...] = ()  # digits, trailing "*" = prefix
    anonymous: str = "allow"  # allow | silence (486) | reject (603)
    quiet: tuple[tuple[int, str, str], ...] = ()  # (weekday 0=Mon, "HH:MM", "HH:MM"), overnight already split
    timezone: str = ""
    bypass: tuple[str, ...] = ()  # digits that ring through quiet hours

    @property
    def active(self) -> bool:
        return bool(self.blocked or self.anonymous != "allow" or self.quiet)


def _minute_before(hhmm: str) -> str:
    h, m = int(hhmm[:2]), int(hhmm[3:])
    t = (h * 60 + m - 1) % 1440
    return f"{t // 60:02d}:{t % 60:02d}"


def validate_screening(raw: dict) -> Screening:
    """Strict validation of untrusted screening data (schemas.py validators). Raises ValueError."""
    from ..schemas import QuietWindow, validate_block_entry, validate_timezone

    blocked = tuple(dict.fromkeys(validate_block_entry(str(b)) for b in raw.get("blocked", [])))
    bypass = tuple(dict.fromkeys(str(b) for b in raw.get("bypass", [])))
    if any(not re.fullmatch(r"[0-9]{3,32}", b) for b in bypass):
        raise ValueError("invalid bypass number")
    anonymous = raw.get("anonymous", "allow")
    if anonymous not in ("allow", "silence", "reject"):
        raise ValueError("invalid anonymous policy")
    tz = validate_timezone(raw.get("timezone", "") or "")
    windows: list[tuple[int, str, str]] = []
    if raw.get("quiet_enabled"):
        items = raw.get("quiet", [])
        if len(items) > 7:
            raise ValueError("too many quiet-hours windows")
        for item in items:
            w = QuietWindow(**item)
            for d in w.days:
                # GotoIfTime's end minute is inclusive, so the window ends one minute before `end`.
                if w.start < w.end:
                    windows.append((d, w.start, _minute_before(w.end)))
                else:  # overnight: the late part today, the early part on the next day
                    windows.append((d, w.start, "23:59"))
                    if w.end != "00:00":
                        windows.append(((d + 1) % 7, "00:00", _minute_before(w.end)))
    if len(blocked) + len(bypass) > MAX_SCREEN_ENTRIES:
        raise ValueError("too many screening entries")
    return Screening(blocked, anonymous, tuple(windows), tz, bypass)


DEFAULT_EMERGENCY = ("911", "112", "999", "000")
_POLICY_ENTRY = re.compile(r"[0-9+*#xX]{1,20}")  # x = any digit
POLICY_MODES = ("open", "allowlist", "blocklist")


@dataclass(frozen=True)
class OutboundPolicy:
    """Per-USER outbound restrictions (set by an admin), rendered into each of that user's pN-out contexts.

    Enforcement (see render_profile_dialplan): emergency numbers always pass and skip dial rules; allowlist mode
    requires the number AS DIALLED to match an allow entry (whole number, `x` = any digit); blocklist mode refuses a
    number whose original OR final (after dial rules) form starts with a blocked prefix (`x` = any digit).
    """

    mode: str = "open"
    allow_numbers: tuple[str, ...] = ()
    blocked_prefixes: tuple[str, ...] = ()
    emergency_numbers: tuple[str, ...] = DEFAULT_EMERGENCY

    @property
    def enforcing(self) -> bool:
        return self.mode in ("allowlist", "blocklist")


def validate_policy(raw: object) -> OutboundPolicy:
    """Strict validation of a stored/posted policy. Raises ValueError."""
    if raw in (None, ""):
        return OutboundPolicy()
    if not isinstance(raw, dict):
        raise ValueError("policy must be an object")
    mode = raw.get("mode", "open")
    if mode not in POLICY_MODES:
        raise ValueError("mode must be open, allowlist or blocklist")

    def lst(key: str, pat: re.Pattern[str], limit: int) -> tuple[str, ...]:
        v = raw.get(key, [])
        if not isinstance(v, list) or len(v) > limit:
            raise ValueError(f"{key} must be a list of at most {limit} entries")
        out: list[str] = []
        for item in v:
            if not isinstance(item, str) or not pat.fullmatch(item):
                raise ValueError(f"invalid entry in {key}")
            if item.lower() not in out:
                out.append(item.lower())
        return tuple(out)

    emerg = lst("emergency_numbers", re.compile(r"[0-9]{2,6}"), 10) if "emergency_numbers" in raw else DEFAULT_EMERGENCY
    if not emerg:
        raise ValueError("keep at least one emergency number")
    return OutboundPolicy(
        mode, lst("allow_numbers", _POLICY_ENTRY, 100), lst("blocked_prefixes", _POLICY_ENTRY, 100), emerg
    )


def _pol_alt(entries: tuple[str, ...], end: str) -> str:
    """POSIX regex alternation for policy entries. No backslashes (the dialplan parser would eat them)."""
    parts = []
    for e in entries:
        if not _POLICY_ENTRY.fullmatch(e):
            raise ValueError("invalid policy entry")
        parts.append("".join({"+": "[+]", "*": "[*]", "x": "[0-9]", "X": "[0-9]"}.get(c, c) for c in e))
    return esc("^(" + "|".join(parts) + ")" + end)


def _policy_checks(pol: OutboundPolicy, var: str, final: bool, pv_prefix: str = "") -> str:
    """Dialplan lines that jump to `deny` when ${var} breaks the policy. `final` = checking the number that will really
    be dialled (after dial rules AND the caller-ID privacy prefix). In allowlist mode the final number must match an
    allow entry, or be unchanged from the number as dialled (already allowed), or be that number behind the owner's
    `*` privacy feature code. Anything else a user setting made of it is refused."""
    if pol.mode == "allowlist" and final:
        if not pol.allow_numbers:
            return " same => n,Goto(deny)\n"
        lines = ' same => n,GotoIf($["${NUMBER}"="${DIALNUM}"]?fok)\n'
        if pv_prefix.startswith("*"):
            lines += f' same => n,GotoIf($["{pv_prefix}${{NUMBER}}"="${{DIALNUM}}"]?fok)\n'
        return (
            lines
            + f' same => n,GotoIf($[${{REGEX("{_pol_alt(pol.allow_numbers, "$")}" ${{{var}}})}}]?fok:deny)\n'
            + " same => n(fok),NoOp()\n"
        )
    if pol.mode == "allowlist" and not final:
        if not pol.allow_numbers:
            return " same => n,Goto(deny)\n"
        return f' same => n,GotoIf($[${{REGEX("{_pol_alt(pol.allow_numbers, "$")}" ${{{var}}})}}]?okpol:deny)\n'
    if pol.mode == "blocklist" and pol.blocked_prefixes:
        return f' same => n,GotoIf($[${{REGEX("{_pol_alt(pol.blocked_prefixes, "")}" ${{{var}}})}}]?deny)\n'
    return ""


@dataclass(frozen=True)
class SrvTarget:
    """Where DNS SRV says the account's server is (resolved by DialDeck: Asterisk on musl cannot do SRV).

    `ip` and `port` become the outbound proxy; `target` (the SRV target name) is for display only.
    """

    ip: str
    port: int
    target: str = ""
    # Every SRV target's addresses (failover pool), not only the chosen one: the provider may send a BYE/re-INVITE from
    # any of them. Only the inbound ACL uses it, so it does not take part in equality (no re-register when it changes).
    pool: tuple[str, ...] = field(default=(), compare=False)


@dataclass
class ProfileConf:
    id: int
    server_host: str
    server_port: int
    transport: str
    username: str
    auth_username: str
    password: str  # decrypted upstream secret
    domain: str
    display_name: str
    codecs: list[str]
    expiry: int
    web_password: str  # current browser-leg credential
    dial_rules: DialRules = field(default_factory=DialRules)
    policy: OutboundPolicy = field(default_factory=OutboundPolicy)  # the owner's outbound policy
    video: bool = False  # per-profile opt-in; passes VP8/H.264 through Asterisk (it cannot transcode video)
    screening: Screening = field(default_factory=Screening)
    alert_info: str = "off"  # off | ring | intercom: pass the caller's Alert-Info / Call-Info on to the browser leg
    cid_privacy: str = "none"  # none | header | prefix: how "hide my number" is done on outbound calls
    cid_prefix: str = ""  # e.g. "*67", dialled in front of the number in `prefix` mode
    port_explicit: bool = True  # False: the user left the port empty (DNS SRV may decide it)
    upstream_nets: tuple[str, ...] | None = None  # ACL for inbound requests (CIDRs); None = unrestricted, () = nobody
    srv: SrvTarget | None = None  # set only when SRV was found for a domain server without an explicit port


@dataclass
class Runtime:
    run_dir: Path
    sip_port: int
    rtp_start: int
    rtp_end: int
    ami_secret: str
    external_ip: str = ""
    local_ips: tuple[str, ...] = ()
    local_nets: tuple[str, ...] = ()  # container subnets, e.g. "172.18.0.0/16"
    stun_host: str = ""
    http_port: int = 8088
    ami_port: int = 5038
    debug: bool = False
    verbose_level: int = 0  # temporary console verbosity from the admin log viewer (0 = off)


# Survive a brief network gap (an ICE restart takes a few seconds) yet still reap dead calls on the browser leg.
WEB_RTP_TIMEOUT = 60
WEB_RTP_TIMEOUT_HOLD = 600
WEB_RTP_TIMEOUTS = f"""; Survive a brief network gap (ICE restart takes a few seconds) yet still reap dead calls:
; no RTP for {WEB_RTP_TIMEOUT} s ({WEB_RTP_TIMEOUT_HOLD} s on hold) hangs the channel up.
rtp_timeout={WEB_RTP_TIMEOUT}
rtp_timeout_hold={WEB_RTP_TIMEOUT_HOLD}
"""
# Video profiles: Asterisk applies rtp_timeout to EVERY stream, and its bundled video stream never sees its own
# packets counted (they arrive on the audio transport), so every video call was hung up after 60 s ("lack of video RTP
# activity") even with pictures flowing both ways. A video stream is also legitimately silent (camera off, answered
# audio only). So no Asterisk timer here: AsteriskManager's reaper hangs up a bridged browser leg whose AUDIO stopped.
WEB_RTP_TIMEOUTS_VIDEO = """; No rtp_timeout: it would hang up every bundled video call after 60 s. DialDeck reaps dead
; calls itself from the audio packet count (AsteriskManager._reap_silent).
"""

# Same order on both legs: Asterisk relays video frames untouched, so the legs must agree on the codec.
VIDEO_CODECS = ("vp8", "h264")


ALERT_INFO_MODES = ("off", "ring", "intercom")
CID_PRIVACY_MODES = ("none", "header", "prefix")
CID_PREFIX_RE = re.compile(r"[*#0-9]{1,6}")
# Alert-Info / Call-Info values from the caller reach the dialplan only through FILTER() with this whitelist (no `,`,
# `$`, `{`, `}`, `[`, `]`, backslash, quotes or whitespace) and are cut to HEADER_MAX characters. The `-` comes first
# so FILTER() reads it literally (a trailing or middle `-` can be parsed as a range).
HEADER_FILTER = "-A-Za-z0-9<>:;=._/@"
HEADER_MAX = 128


# The caller's number and name come straight from the From header of a request that anyone with the line token can
# send (pjsip percent-decodes the user part, so a CR/LF could be smuggled in). Asterisk writes them unescaped into AMI
# event headers, so they are cut down before anything else in `pN-in` runs: number to a dial-string alphabet, name to
# printable ASCII plus the bytes 0x80-0xFF (UTF-8 text such as accents or other scripts), i.e. no control characters.
CID_NUM_FILTER = "0-9A-Za-z+*#._-"
CID_NAME_FILTER = r"\x20-\x7e\x80-\xff"


def esc(value: str) -> str:
    """Escape a value for an Asterisk .conf line. Rejects anything that could start a new line/section."""
    if any(c in value for c in "\r\n\0"):
        raise ValueError("control characters are not allowed")
    return value.replace(";", r"\;")


def endpoint_names(pid: int) -> dict[str, str]:
    return {"up": f"p{pid}-up", "web": f"p{pid}-web", "out": f"p{pid}-out", "in": f"p{pid}-in"}


def uri_host(host: str) -> str:
    """A host for a SIP URI: IPv6 literals need brackets."""
    return f"[{host}]" if ":" in host and not host.startswith("[") else host


def _host_port(host: str, port: int) -> str:
    return f"{uri_host(host)}:{port}"


def acl_lines(nets: tuple[str, ...], prefix: str = "") -> str:
    """Endpoint ACL: deny everything, permit `nets` (CIDR or address). Values are re-validated: they come from DNS or
    admin settings."""
    out = f"{prefix}deny=0.0.0.0/0.0.0.0\n{prefix}deny=::/0\n"
    for net in nets:
        n = ipaddress.ip_network(net, strict=False)
        out += f"{prefix}permit={n.with_prefixlen if n.version == 6 else f'{n.network_address}/{n.netmask}'}\n"
    return out


def _srv_proxy(srv: SrvTarget, transport: str) -> str:
    """`sip:<ip>:<port>;lr[;transport=tcp]`, re-validated: the values came from DNS."""
    ip = ipaddress.ip_address(srv.ip)  # ValueError for anything but a literal address
    if not 1 <= int(srv.port) <= 65535 or transport not in ("udp", "tcp"):
        raise ValueError("invalid SRV target")
    # added after escaping: these ';' are real URI parameters
    return "sip:" + esc(_host_port(str(ip), int(srv.port))) + (";transport=tcp" if transport == "tcp" else "") + ";lr"


def render_profile_pjsip(p: ProfileConf) -> str:
    n = endpoint_names(p.id)
    domain = uri_host(p.domain or p.server_host)
    auth_user = p.auth_username or p.username
    if p.srv:
        # SRV found: the URIs keep the bare domain (no port, so a proxy that does SRV itself stays happy) and every
        # request is sent to the SRV target through the outbound proxy.
        server = esc(uri_host(p.server_host))
        proxy = f"outbound_proxy={_srv_proxy(p.srv, p.transport)}\n"
    else:
        server = esc(_host_port(p.server_host, p.server_port))
        proxy = ""
    if p.transport == "tcp":
        server += ";transport=tcp"  # added after escaping: this ';' is a real URI parameter
    transport = f"transport-{p.transport}"
    if p.cid_privacy not in CID_PRIVACY_MODES:
        raise ValueError("invalid caller ID privacy mode")
    # "Privacy: id" is only sent next to a P-Asserted-Identity (RPID alone carries privacy=full in its own header)
    trust_id = "trust_id_outbound=yes\nsend_pai=yes\n" if p.cid_privacy == "header" else ""
    acl_up = acl_lines(tuple(p.upstream_nets)) if p.upstream_nets is not None else ""
    codecs = ",".join(p.codecs + (list(VIDEO_CODECS) if p.video else []))
    web_codecs = "opus,ulaw,alaw" + ("," + ",".join(VIDEO_CODECS) if p.video else "")
    video_opt = "max_video_streams=1\n" if p.video else ""
    web_video_opt = video_opt + ("bundle=yes\n" if p.video else "")
    rtp_timeouts = WEB_RTP_TIMEOUTS if not p.video else WEB_RTP_TIMEOUTS_VIDEO
    callerid = f'"{esc(p.display_name)}" <{esc(p.username)}>' if p.display_name else f"<{esc(p.username)}>"
    return f"""
; ---- profile {p.id}: upstream leg (plain SIP to the PBX/provider) ----
[{n['up']}]
type=auth
auth_type=userpass
username={esc(auth_user)}
password={esc(p.password)}

[{n['up']}]
type=aor
contact=sip:{server}
qualify_frequency=60

[{n['up']}]
type=endpoint
; Inbound requests reach this endpoint only via the registration's line= parameter,
; never by From-user, so nobody can pose as this user's PBX.
identify_by=ip
transport={transport}
context={n['in']}
disallow=all
allow={codecs}
{video_opt}outbound_auth={n['up']}
aors={n['up']}
from_user={esc(p.username)}
from_domain={esc(domain)}
{proxy}direct_media=no
send_diversion=no
{acl_up}rtp_symmetric=yes
force_rport=yes
rewrite_contact=yes
dtmf_mode=rfc4733
send_rpid=yes
{trust_id}; res_pjsip_refer is loaded for the browser leg; without this the PBX could REFER this
; endpoint too, and the transferred call would land in {n['in']}.
allow_transfer=no
; Unsolicited MWI NOTIFYs from the PBX update this mailbox; the app reads it from AMI MessageWaiting events.
incoming_mwi_mailbox={mailbox_name(p.id)}

[{n['up']}]
type=registration
transport={transport}
outbound_auth={n['up']}
{proxy}server_uri=sip:{server}
client_uri=sip:{esc(p.username)}@{esc(domain)}
contact_user={n['up']}
expiration={p.expiry}
retry_interval=30
forbidden_retry_interval=300
max_retries=10000
line=yes
endpoint={n['up']}

; ---- profile {p.id}: browser leg (WebRTC over the app's WebSocket) ----
[{n['web']}]
type=auth
auth_type=userpass
username={n['web']}
password={esc(p.web_password)}

[{n['web']}]
type=aor
; a shared line (P2) adds one device per member, so the limit is above the single-user five
max_contacts=10
remove_existing=yes
qualify_frequency=0

[{n['web']}]
type=endpoint
transport=transport-ws
webrtc=yes
dtls_auto_generate_cert=yes
; Registration and calls for this endpoint are only accepted from the local app proxy (127.0.0.1). transport=
; only constrains outgoing requests, so without this ACL anyone could REGISTER over the public UDP/TCP transport.
{acl_lines(("127.0.0.1/32",))}{acl_lines(("127.0.0.1/32",), "contact_")}allow_subscribe=no
direct_media=no
context={n['out']}
disallow=all
allow={web_codecs}
{web_video_opt}auth={n['web']}
aors={n['web']}
callerid={callerid}
dtmf_mode=rfc4733
{rtp_timeouts}; Asterisk would otherwise use its hostname (a container ID like "200b1afb66f9"), which
; isn't a valid SIP host when it starts with a digit, and SIP.js drops the INVITE.
from_domain={BROWSER_DOMAIN}
; Blind transfer (REFER from the browser): the target is looked up in this profile's own
; outbound context, which can only Dial through {n['up']}. Pinned so it can never be another context.
allow_transfer=yes
set_var=TRANSFER_CONTEXT={n['out']}
"""


def _rules_block(r: DialRules) -> str:
    """Dialplan lines that rewrite ${DIALNUM}. Every value is digits-only (validate_rules) and goes through esc()."""
    plus, cc, prefix = esc(r.plus_replacement), esc(r.strip_country_code), esc(r.outside_line_prefix)
    if not (plus or cc or prefix):
        return ""
    if not all(re.fullmatch(r"[0-9]*", v) for v in (plus, cc, prefix)) or not 1 <= int(r.min_length_for_prefix) <= 30:
        raise ValueError("invalid dial rules")  # never render anything validate_rules would refuse
    lines = []
    if cc:
        k = len(cc) + 1
        lines += [
            f' same => n,GotoIf($["${{DIALNUM:0:{k}}}"!="+{cc}"]?drplus)',
            f" same => n,Set(DIALNUM=${{DIALNUM:{k}}})",
            " same => n,Goto(drpre)",
        ]
    lines.append(" same => n(drplus),NoOp()")
    if plus:
        lines += [
            ' same => n,GotoIf($["${DIALNUM:0:1}"!="+"]?drpre)',
            f" same => n,Set(DIALNUM={plus}${{DIALNUM:1}})",
        ]
    lines.append(" same => n(drpre),NoOp()")
    if prefix:
        lines += [
            f' same => n,GotoIf($["${{FILTER(0-9,${{DIALNUM}})}}"="${{DIALNUM}}" & ${{LEN(${{DIALNUM}})}} >= '
            f"{int(r.min_length_for_prefix)}]?drpfx:drend)",
            f" same => n(drpfx),Set(DIALNUM={prefix}${{DIALNUM}})",
        ]
    lines.append(" same => n(drend),NoOp()")
    return "\n".join(lines) + "\n"


def _screen_event(pid: int, reason: str) -> str:
    # URI-encoded like DD_NUM/DD_NAME: a "," in a caller name must not inject extra UserEvent headers.
    return (
        f" same => n,UserEvent(DialDeckScreen,Profile: {pid},Uniqueid: ${{UNIQUEID}},Direction: in,"
        f"Number: ${{URIENCODE(${{CALLERID(num)}})}},Name: ${{URIENCODE(${{CALLERID(name)}})}},Reason: {reason})"
    )


def _match_lines(d: str, label: str, n: int) -> list[str]:
    """`GotoIf` lines that jump to `label` when ${SCID} (the caller's digits) matches the entry `d`.

    "123*" is a prefix. Otherwise exact, and national and international forms of one number also match: when the
    lengths differ, the shorter number must be at least 10 digits (a national number) and be the tail of the longer
    one, so "+1 555 123 4567" and "5551234567" match while a short entry never blocks every number ending in it.
    """
    if d.endswith("*"):
        return [f' same => n,GotoIf($["${{SCID:0:{len(d) - 1}}}"="{d[:-1]}"]?{label})']
    if len(d) < 10:
        return [f' same => n,GotoIf($["${{SCID}}"="{d}"]?{label})']
    lines = [f' same => n,GotoIf($["${{SCID:-{len(d)}}}"="{d}"]?{label})']  # same number, or caller has a longer form
    if len(d) > 10:  # the caller dialled a shorter (national) form of the stored number
        lines.append(f" same => n,Set(SCD{n}={d})")
        lines.append(
            f' same => n,GotoIf($[${{LEN(${{SCID}})}}>=10 & "${{SCD{n}:-${{LEN(${{SCID}})}}}}"="${{SCID}}"]?{label})'
        )
    return lines


def _screening_block(p: ProfileConf) -> str:
    """Screening lines for the top of `pN-in`. They run before DD_REC is set, so `h` never logs a screened call as
    missed (the DialDeckScreen event writes its own history row). Empty when the user has no rules, so the output
    is unchanged. Values were validated by validate_screening and are re-checked here; labels are local to this
    context and there is no cross-context jump."""
    s = p.screening
    if not s.active:
        return ""
    if any(not _NUM_RE.fullmatch(d) for d in (*s.blocked, *s.bypass)):
        raise ValueError("invalid screening number")
    if s.anonymous not in ("allow", "silence", "reject") or len(s.blocked) + len(s.bypass) > MAX_SCREEN_ENTRIES:
        raise ValueError("invalid screening rules")
    tz = esc(s.timezone)
    if tz and not _TZ_OK.fullmatch(tz):
        raise ValueError("invalid time zone")
    lines = [" same => n,Set(SCID=${FILTER(0-9,${CALLERID(num)})})"]
    for i, d in enumerate(s.blocked):
        lines += _match_lines(d, "scblk", i)
    if s.anonymous != "allow":
        # name reduced to a-z first: nothing from the caller reaches an expression unfiltered
        lines.append(" same => n,Set(SCNAME=${FILTER(a-z,${TOLOWER(${CALLERID(name)})})})")
        lines.append(' same => n,GotoIf($["${SCID}"=""]?scanon)')
        lines += [
            f' same => n,GotoIf($["${{SCNAME}}"="{w}"]?scanon)' for w in ("anonymous", "restricted", "unavailable")
        ]
    if s.quiet:
        for i, d in enumerate(s.bypass):
            lines += _match_lines(d, "scok", 10000 + i)
        for day, start, end in s.quiet:
            if not (0 <= day <= 6 and _TIME_RE.fullmatch(start) and _TIME_RE.fullmatch(end)):
                raise ValueError("invalid quiet hours")
            lines.append(f" same => n,GotoIfTime({start}-{end},{_DOW[day]},*,*{',' + tz if tz else ''}?scquiet)")
    lines.append(" same => n,Goto(scok)")
    lines += [" same => n(scblk),NoOp(blocked)", _screen_event(p.id, "blocked"), " same => n,PJSIPHangup(603)"]
    if s.anonymous != "allow":
        lines += [" same => n(scanon),NoOp(anonymous)", _screen_event(p.id, "anonymous")]
        lines.append(" same => n,PJSIPHangup(603)" if s.anonymous == "reject" else " same => n,Busy()")
    if s.quiet:
        # 486 Busy: the PBX's own voicemail can still answer
        lines += [" same => n(scquiet),NoOp(quiet hours)", _screen_event(p.id, "quiet"), " same => n,Busy()"]
    lines.append(" same => n(scok),NoOp()")
    return "\n".join(lines) + "\n"


def _privacy_block(p: ProfileConf, web: str) -> str:
    """Per-call "hide my number" in `pN-out`, driven by the browser's `X-DialDeck-Privacy: 1` header. Empty when off.
    It sits after the dial rules and before `go`. It has its own emergency check (the owner's list, as dialled and as
    finally dialled), independent of the policy guard, so emergency numbers never hide the caller even with the open
    policy and no dial rules. It only runs on the browser leg: an upstream caller that re-enters `pN-out` after a
    transfer cannot trigger it with a header. The prefix is validated (schemas.validate_cid_prefix) and esc()'d."""
    mode = p.cid_privacy
    if mode not in CID_PRIVACY_MODES:
        raise ValueError("invalid caller ID privacy mode")
    if mode == "none":
        return ""
    if mode == "header":
        act = " same => n,Set(CALLERID(pres)=prohib)\n"
    else:
        if not p.cid_prefix:
            return ""
        if not CID_PREFIX_RE.fullmatch(p.cid_prefix):
            raise ValueError("invalid caller ID prefix")
        act = f" same => n,Set(DIALNUM={esc(p.cid_prefix)}${{DIALNUM}})\n"
    emerg = _pol_alt(p.policy.emergency_numbers, "$")
    return (
        f' same => n,GotoIf($[${{REGEX("{emerg}" ${{NUMBER}})}} | ${{REGEX("{emerg}" ${{DIALNUM}})}}]?pvend)\n'
        f' same => n,GotoIf($[${{REGEX("^PJSIP/{web}-" ${{CHANNEL(name)}})}}=0]?pvend)\n'
        " same => n,Set(PVH=${FILTER(01,${PJSIP_HEADER(read,X-DialDeck-Privacy)})})\n"
        ' same => n,GotoIf($["${PVH}"!="1"]?pvend)\n' + act + " same => n(pvend),NoOp()\n"
    )


def _alert_info_blocks(p: ProfileConf) -> tuple[str, str, str]:
    """(variables for `pN-in`, the pre-dial handler extension, the extra Dial() option). All empty when off.

    The caller's Alert-Info and Call-Info are filtered to HEADER_FILTER and cut to HEADER_MAX, stored in DD_AI / DD_CI
    and copied onto the browser leg's INVITE as X-DialDeck-Alert-Info / X-DialDeck-Call-Info by `ddpre`. `ddpre` is an
    exact-match extension in this profile's own `pN-in`, and it hangs up unless it runs on this profile's browser
    channel, so a call that dials the name `ddpre` straight into the context does nothing."""
    if p.alert_info not in ALERT_INFO_MODES:
        raise ValueError("invalid alert-info mode")
    n = endpoint_names(p.id)
    flt = esc(HEADER_FILTER)
    # DD_UID is this inbound channel's Uniqueid. The handler copies it onto the browser leg's INVITE as X-DialDeck-Uid so
    # the websocket proxy can tell which user's socket answered which call (shared lines: "answered elsewhere").
    sets = " same => n,Set(DD_UID=${UNIQUEID})\n"
    name = "dduid" if p.alert_info == "off" else "ddpre"
    pre = (
        f" ; Pre-dial handler (Dial b option): runs on the {n['web']} channel before it dials.\n"
        f'exten => {name},1,GotoIf($[${{REGEX("^PJSIP/{n['web']}-" ${{CHANNEL(name)}})}}]?ok)\n'
        " same => n,Hangup()\n"
        " same => n(ok),Set(UID=${MASTER_CHANNEL(DD_UID)})\n"
        ' same => n,GotoIf($["${UID}"=""]?ai)\n'
        " same => n,Set(PJSIP_HEADER(add,X-DialDeck-Uid)=${UID})\n"
    )
    if p.alert_info == "off":
        return sets, pre + " same => n(ai),Return()\n", f"b({n['in']}^dduid^1)"
    pre += " same => n(ai),NoOp()\n"
    for var, hdr in (("DD_AI", "Alert-Info"), ("DD_CI", "Call-Info")):
        sets += f" same => n,Set({var}=${{FILTER({flt},${{PJSIP_HEADER(read,{hdr})}})}})\n"
        sets += f" same => n,Set({var}=${{{var}:0:{HEADER_MAX}}})\n"
    pre += (
        " same => n,Set(AI=${MASTER_CHANNEL(DD_AI)})\n"
        ' same => n,GotoIf($["${AI}"=""]?ci)\n'
        " same => n,Set(PJSIP_HEADER(add,X-DialDeck-Alert-Info)=${AI})\n"
        " same => n(ci),Set(CI=${MASTER_CHANNEL(DD_CI)})\n"
        ' same => n,GotoIf($["${CI}"=""]?done)\n'
        " same => n,Set(PJSIP_HEADER(add,X-DialDeck-Call-Info)=${CI})\n"
        " same => n(done),Return()\n"
    )
    return sets, pre, f"b({n['in']}^ddpre^1)"


def render_profile_dialplan(p: ProfileConf) -> str:
    n = endpoint_names(p.id)
    pattern = "_[0-9a-zA-Z+*#]!"
    # Exact matches beat the pattern, so the special h/i/t extensions never fall into Dial().
    # `h` reports the finished call to the app (history); it only fires for channels that sent DialDeckCallStart.
    specials = (
        'exten => h,1,GotoIf($["${DD_REC}"!="1"]?skip)\n'
        f" same => n,UserEvent(DialDeckCallEnd,Profile: {p.id},Uniqueid: ${{UNIQUEID}},Direction: ${{DD_DIR}},"
        "Number: ${DD_NUM},Name: ${DD_NAME},Status: ${DIALSTATUS},Answered: ${ANSWEREDTIME},Cause: ${HANGUPCAUSE})\n"
        " same => n(skip),Hangup()\n"  # must end here: a later priority would be answered by the catch-all pattern
        "exten => i,1,Hangup()\nexten => t,1,Hangup()\n"
    )
    pol = p.policy
    rules = _rules_block(p.dial_rules)
    guard = pre = post = deny = ""
    if pol.enforcing or rules:
        # Emergency numbers (exact match on the filtered number) skip both the policy and the dial rules.
        guard = (
            " same => n,Set(DD_EMERG=)\n"
            f' same => n,GotoIf($[${{REGEX("{_pol_alt(pol.emergency_numbers, "$")}" ${{NUMBER}})}}]?emerg)\n'
            + _policy_checks(pol, "NUMBER", False)
            + " same => n,Goto(okpol)\n same => n(emerg),Set(DD_EMERG=1)\n same => n(okpol),NoOp()\n"
        )
        pre = ' same => n,GotoIf($["${DD_EMERG}"="1"]?go)\n'
        post = _policy_checks(
            pol, "DIALNUM", True, esc(p.cid_prefix) if p.cid_privacy == "prefix" and p.cid_prefix else ""
        )
    if pol.enforcing:
        deny = (
            f" same => n(deny),NoOp(DialDeck profile {p.id}: outbound refused by policy: ${{NUMBER}})\n"
            " same => n,PJSIPHangup(403)\n"  # SIP 403: the policy (call screening uses 603 for blocked callers)
            " same => n,Hangup(21)\n"  # fallback if the app is missing
        )
    privacy = _privacy_block(p, n["web"])
    ai_set, ai_pre, ai_dial = _alert_info_blocks(p)
    return f"""
[{n['out']}]
{specials}; Built-in audio test: answered and echoed locally, never dialled upstream (exact match beats the pattern below).
exten => {ECHO_TEST_EXTEN},1,Answer()
 same => n,Echo()
 same => n,Hangup()
exten => {pattern},1,NoOp(DialDeck profile {p.id}: outbound to ${{EXTEN}})
 same => n,Set(NUMBER=${{FILTER(0-9A-Za-z+*#,${{EXTEN}})}})
 same => n,GotoIf($[${{LEN(${{NUMBER}})}}!=${{LEN(${{EXTEN}})}}]?bad)
{guard} ; Record only calls that start on the browser leg; a party transferred away re-enters this context.
 same => n,GotoIf($[${{REGEX("^PJSIP/{n['web']}-" ${{CHANNEL(name)}})}}]?rec:xfer)
 same => n(rec),Set(DD_REC=1)
 same => n,Set(DD_DIR=out)
 same => n,Set(DD_NUM=${{NUMBER}})
 same => n,UserEvent(DialDeckCallStart,Profile: {p.id},Uniqueid: ${{UNIQUEID}},Direction: out,Number: ${{NUMBER}})
 same => n,Goto(dial)
 ; A recorded inbound call (pN-up channel, DD_REC=1) that was blind-transferred re-enters here. It was already
 ; answered, so close its history row now (the transfer leg's DIALSTATUS would turn it into "missed")
 ; and clear DD_REC so `h` doesn't log it a second time.
 same => n(xfer),GotoIf($["${{DD_REC}}"!="1"]?dial)
 same => n,UserEvent(DialDeckCallEnd,Profile: {p.id},Uniqueid: ${{UNIQUEID}},Direction: ${{DD_DIR}},Number: ${{DD_NUM}},Name: ${{DD_NAME}},Status: ANSWER,Answered: ${{ANSWEREDTIME}},Cause: 16)
 same => n,Set(DD_REC=)
 same => n(dial),Set(DIALNUM=${{NUMBER}})
{pre}{rules}{privacy}{post} same => n(go),Dial(PJSIP/${{DIALNUM}}@{n['up']},120,i)
 same => n,Hangup()
{deny} same => n(bad),Hangup(28)

[{n['in']}]
{specials}exten => {pattern},1,Set(CALLERID(num)=${{FILTER({CID_NUM_FILTER},${{CALLERID(num)}})}})
 same => n,Set(CALLERID(name)=${{FILTER({CID_NAME_FILTER},${{CALLERID(name)}})}})
 same => n,NoOp(DialDeck profile {p.id}: inbound from ${{CALLERID(all)}})
{_screening_block(p)} same => n,Set(DD_REC=1)
 same => n,Set(DD_DIR=in)
 same => n,Set(DD_NUM=${{URIENCODE(${{CALLERID(num)}})}})
 same => n,Set(DD_NAME=${{URIENCODE(${{CALLERID(name)}})}})
{ai_set} same => n,UserEvent(DialDeckCallStart,Profile: {p.id},Uniqueid: ${{UNIQUEID}},Direction: in,Number: ${{DD_NUM}},Name: ${{DD_NAME}})
 same => n,Set(TARGETS=${{PJSIP_DIAL_CONTACTS({n['web']})}})
 same => n,GotoIf($["${{TARGETS}}"!=""]?dial)
 ; No browser online: tell the app (it pushes a notification), keep the caller ringing
 ; and wait up to {WAKE_SECONDS}s for a device to wake up and register.
 ; DD_NUM/DD_NAME are URI-encoded: a "," in a caller name must not inject extra UserEvent headers.
 same => n,UserEvent(DialDeckIncomingOffline,Profile: {p.id},Uniqueid: ${{UNIQUEID}},Channel: ${{CHANNEL}},CallerNum: ${{DD_NUM}},CallerName: ${{DD_NAME}})
 same => n,Ringing()
 same => n,Set(WAITED=0)
 same => n(wait),Wait(1)
 same => n,Set(TARGETS=${{PJSIP_DIAL_CONTACTS({n['web']})}})
 same => n,GotoIf($["${{TARGETS}}"!=""]?dial)
 same => n,Set(WAITED=$[${{WAITED}} + 1])
 same => n,GotoIf($[${{WAITED}} < {WAKE_SECONDS}]?wait)
 same => n,Hangup(20)
 same => n(dial),Dial(${{TARGETS}},45,i{ai_dial})
 same => n,Hangup()
{ai_pre}"""


def render_profiles(profiles: list[ProfileConf]) -> dict[str, str]:
    header = "; Generated by DialDeck. Do not edit; changes are overwritten.\n"
    return {
        "pjsip_profiles.conf": header + "".join(render_profile_pjsip(p) for p in profiles),
        "extensions_profiles.conf": header + "".join(render_profile_dialplan(p) for p in profiles),
    }


def render_base(rt: Runtime) -> dict[str, str]:
    files: dict[str, str] = {}
    for tpl in sorted(TEMPLATES.glob("*.conf")):
        files[tpl.name] = tpl.read_text()

    files["asterisk.conf"] = (
        files["asterisk.conf"].replace("@RUN@", str(rt.run_dir)).replace("@VERBOSE@", "3" if rt.debug else "0")
    )
    files["logger.conf"] = files["logger.conf"].replace(
        "@CONSOLE_EXTRA@",
        ",verbose" if rt.debug else f",verbose({rt.verbose_level})" if rt.verbose_level else "",
    )
    files["manager.conf"] = (
        files["manager.conf"].replace("@AMI_SECRET@", rt.ami_secret).replace("@AMI_PORT@", str(rt.ami_port))
    )
    files["http.conf"] = files["http.conf"].replace("@HTTP_PORT@", str(rt.http_port))

    rtp = files["rtp.conf"].replace("@RTP_START@", str(rt.rtp_start)).replace("@RTP_END@", str(rt.rtp_end))
    if rt.stun_host:
        rtp = rtp.replace(";@STUN@", f"stunaddr={esc(rt.stun_host)}")
    if rt.external_ip:
        # Advertise the external IP to browsers in ICE, but keep the real one for LAN/same-host clients.
        rtp += "\n[ice_host_candidates]\n" + "".join(
            f"{esc(ip)} => {esc(rt.external_ip)},include_local_address\n" for ip in rt.local_ips
        )
    files["rtp.conf"] = rtp

    pjsip = files["pjsip.conf"].replace("@SIP_PORT@", str(rt.sip_port))
    if rt.external_ip:
        # Behind Docker/NAT: tell the PBX to send audio *and incoming calls* to the host's address
        # (published RTP range + SIP_PORT), not the container's internal IP, which the PBX can't
        # reach. Peers on the container network (local_net) stay direct.
        nat = (
            f"external_media_address = {esc(rt.external_ip)}\n"
            f"external_signaling_address = {esc(rt.external_ip)}\n"
            f"external_signaling_port = {rt.sip_port}\n"
        ) + "".join(f"local_net = {esc(net)}\n" for net in ("127.0.0.0/8", *rt.local_nets))
        pjsip = pjsip.replace(";@NAT@\n", nat)
    files["pjsip.conf"] = pjsip.replace(";@NAT@\n", "")
    return files
