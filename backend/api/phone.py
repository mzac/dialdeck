"""WebSocket bridge: browser (SIP over WSS) → app (checks login) → Asterisk on localhost."""

import asyncio
import logging
import re
import secrets
import time
from collections import OrderedDict
from collections.abc import Callable
from urllib.parse import unquote

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

from .. import answered, config, database
from .. import sso
from ..profiles import accessible_ids
from ..auth import COOKIE_NAME, SocketHandle, register_socket, token_sid, token_via, unregister_socket
from ..csrf import origin_matches, origin_mismatch_detail
from .. import modes
from ..deps import user_from_cookie

router = APIRouter()
log = logging.getLogger("dialdeck.ws")


# ---- Replaces guard -------------------------------------------------------------------------------------------
# A SIP "Replaces" (RFC 3891: INVITE header, or the Replaces= param of a Refer-To URI) makes Asterisk take over an
# existing dialog. Asterisk would honour a Call-ID it knows from any user, so the proxy only lets a browser name
# dialogs it has itself seen on THIS websocket (one websocket == one user and one line).

_COMPACT = {"i": "call-id", "r": "refer-to", "v": "via", "f": "from", "t": "to", "m": "contact"}
_MAX_DIALOGS = 500
RETRACT_WINDOW = 3.0  # seconds: a BYE this soon after the ACK means the leg lost the race
_FRAME_LIMIT = 65536
_REPLACES_RE = re.compile(r"replaces\s*=\s*([^&>\s]+)", re.I)
_TAG_RE = re.compile(r";\s*tag\s*=\s*([^;>\s,]+)", re.I)


_HEAD_END = re.compile(r"\r?\n\r?\n")
_BLANKISH = re.compile(r"(?:^|\n)[ \t]+\r?(?:\n|$)")  # a line of only whitespace
_BARE_CR = re.compile(r"\r(?!\n)")
# Headers that may legitimately contain the word "replaces" (option tags); anywhere else it is refused.
_REPLACES_OK = ("replaces", "refer-to", "r", "k", "supported", "require", "allow", "proxy-require", "unsupported")


def split_message(raw: str) -> tuple[str, str]:
    """(header block, rest). The header block ends at the first empty line, exactly as pjsip finds it (CRLF or bare LF):
    a whitespace-only line does NOT end it, which is why the proxy must not treat it as the end either."""
    raw = raw.lstrip("\r\n")
    m = _HEAD_END.search(raw)
    return (raw[: m.start()], raw[m.end() :]) if m else (raw, "")


def malformed(raw: str) -> bool:
    """A header block no honest SIP stack sends: a whitespace-only line or a bare CR before the real end of headers
    (parsers disagree on where the headers stop, so the proxy and Asterisk could see different headers)."""
    head, _ = split_message(raw)
    return bool(_BLANKISH.search(head) or _BARE_CR.search(head))


def stray_replaces(raw: str) -> bool:
    """Backstop: the word "replaces" (also percent-encoded, one or two layers) outside the headers that may carry it (a body, e.g. SDP, is not a header)."""
    for layer in (raw, unquote(raw), unquote(unquote(raw))):
        if "replaces" not in layer.lower():
            continue
        h, _b = split_message(layer)
        name = ""
        for ln in re.split(r"\r?\n", h)[1:]:
            if ln[:1] not in (" ", "\t"):  # a folded line belongs to the header before it
                name = ln.partition(":")[0].strip().lower()
            if "replaces" in ln.lower() and name not in _REPLACES_OK:
                return True
    return False


def parse_sip(raw: str) -> tuple[str, dict[str, list[str]]] | None:
    """(start line, headers) of a SIP message, or None when it is not one (e.g. a keep-alive).

    Header names are lower-cased with compact forms expanded; folded lines are joined; the body is ignored.
    """
    head, _ = split_message(raw)
    lines = re.split(r"\r?\n", head)
    if not lines or not lines[0].strip():
        return None
    start = lines[0].strip()
    if not (start.upper().startswith("SIP/2.0 ") or re.fullmatch(r"[A-Za-z]+ \S+ SIP/2\.0", start)):
        return None
    unfolded: list[str] = []
    for ln in lines[1:]:
        if ln[:1] in (" ", "\t") and unfolded:
            unfolded[-1] += " " + ln.strip()
        else:
            unfolded.append(ln)
    headers: dict[str, list[str]] = {}
    for ln in unfolded:
        name, sep, value = ln.partition(":")
        if not sep:
            continue
        name = name.strip().lower()
        headers.setdefault(_COMPACT.get(name, name), []).append(value.strip())
    return start, headers


def _tag(headers: dict[str, list[str]], name: str) -> str:
    for v in headers.get(name, []):
        m = _TAG_RE.search(v)
        if m:
            return m.group(1).lower()
    return ""


def _status(start: str) -> int:
    try:
        return int(start.split()[1])
    except (IndexError, ValueError):
        return 0


def _method(start: str, headers: dict[str, list[str]]) -> str:
    cseq = (headers.get("cseq") or [""])[0].split()
    return cseq[1].upper() if len(cseq) > 1 else ""


def _content_lengths(headers: dict[str, list[str]]) -> list[int] | None:
    out = []
    for v in headers.get("content-length", []) + headers.get("l", []):
        if not v.strip().isdigit():
            return None
        out.append(int(v.strip()))
    return out


def single_message(raw: str) -> bool:
    """True when the frame holds exactly one SIP message: after the headers there must be Content-Length bytes (a
    missing header counts as 0, as it does for Asterisk's stream transports), nothing more. Otherwise a second
    message could ride along unchecked."""
    parts = split_message(raw)
    msg = parse_sip(raw)
    if msg is None:
        return True
    lengths = _content_lengths(msg[1])
    if lengths is None or len(set(lengths)) > 1:
        return False
    want = lengths[0] if lengths else 0
    body = parts[1].encode("utf-8", "replace")
    if len(body) == want:
        return True
    return len(body) > want and not body[want:].strip(b"\r\n")  # tolerate trailing CRLF keep-alive


def _replaces_values(refer_to: str) -> list[str]:
    """Every Replaces= value in a Refer-To header, as written and with one and two layers of URL-decoding."""
    seen, out, cur = set(), [], refer_to
    for _ in range(3):
        for m in _REPLACES_RE.finditer(cur):
            v = m.group(1)
            if v not in seen:
                seen.add(v)
                out.append(v)
        nxt = unquote(cur)
        if nxt == cur:
            break
        cur = nxt
    return out


def _split_replaces(value: str) -> tuple[str, set[str]]:
    """'callid;to-tag=x;from-tag=y' -> (callid, {x, y}); percent-encoding in the value is decoded."""
    for _ in range(2):
        if "%" not in value:
            break
        value = unquote(value)
    parts = [p.strip() for p in value.split(";")]
    tags = {
        p.split("=", 1)[1].strip().lower()
        for p in parts[1:]
        if p.lower().startswith(("to-tag=", "from-tag=")) and "=" in p
    }
    return parts[0], tags


class _LineRevoked(Exception):
    """A shared line this socket could use was unshared."""


class _SessionEnded(Exception):
    pass


class ReplacesGuard:
    """Per-websocket record of *established* dialogs, and the check on browser requests that name one via Replaces.

    A dialog is (Call-ID, {tag, tag}) and is recorded only once Asterisk has confirmed it: its To tag in a 1xx/2xx
    to a browser INVITE, or the browser's own To tag in a 1xx/2xx to an INVITE from Asterisk. A browser cannot make
    up Call-IDs or tags, and Replaces must match a recorded pair exactly (either orientation).
    """

    def __init__(
        self, on_answer: Callable[[str], None] | None = None, on_retract: Callable[[str], None] | None = None
    ) -> None:
        # on_answer(uid): this socket's 2xx to an incoming call was ACKed by Asterisk, i.e. its leg won the Dial().
        # on_retract(uid): Asterisk hung that leg up right after the ACK (a second device answered a moment earlier).
        self.on_answer = on_answer
        self.on_retract = on_retract
        self._answered: OrderedDict[str, str] = OrderedDict()  # Call-ID -> uid, our 2xx sent, ACK not seen yet
        self._acked: OrderedDict[str, tuple[str, float]] = OrderedDict()  # Call-ID -> (uid, time of the ACK)
        self._uid: OrderedDict[str, str] = OrderedDict()  # Call-ID of an Asterisk INVITE -> its X-DialDeck-Uid
        self.dialogs: OrderedDict[str, set[frozenset[str]]] = OrderedDict()
        self._out: OrderedDict[str, str] = OrderedDict()  # Call-ID -> from tag of a browser INVITE, unconfirmed
        self._in: OrderedDict[str, str] = OrderedDict()  # Call-ID -> from tag of an Asterisk INVITE, unanswered
        self.reject = 403

    @staticmethod
    def _cap(d: OrderedDict) -> None:
        while len(d) > _MAX_DIALOGS:
            d.popitem(last=False)

    def _confirm(self, call_id: str, a: str, b: str) -> None:
        if not (a and b and call_id):
            return
        self.dialogs.setdefault(call_id, set()).add(frozenset((a, b)))
        self.dialogs.move_to_end(call_id)
        self._cap(self.dialogs)

    def from_asterisk(self, raw: str) -> None:
        msg = parse_sip(raw)
        if not msg or not msg[1].get("call-id"):
            return
        start, h = msg
        cid = h["call-id"][0].strip()
        verb = start.split(" ", 1)[0].upper()
        if verb == "ACK" and cid in self._answered:
            uid = self._answered.pop(cid)
            self._acked[cid] = (uid, time.monotonic())
            self._cap(self._acked)
            if self.on_answer:
                self.on_answer(uid)
        elif verb in ("BYE", "CANCEL"):
            self._answered.pop(cid, None)  # hung up before it was ever confirmed
            hit = self._acked.pop(cid, None)
            if hit and time.monotonic() - hit[1] < RETRACT_WINDOW and self.on_retract:
                self.on_retract(hit[0])  # torn down right after the ACK: Asterisk bridged another leg, not this one
        if start.upper().startswith("SIP/2.0"):
            if cid in self._out and 100 < _status(start) < 300 and _method(start, h) == "INVITE":
                if _tag(h, "from") == self._out[cid] and _tag(h, "to"):
                    self._confirm(cid, self._out[cid], _tag(h, "to"))
        elif start.upper().startswith("INVITE ") and not _tag(h, "to") and _tag(h, "from"):
            self._in[cid] = _tag(h, "from")
            self._cap(self._in)
            uid = (h.get("x-dialdeck-uid") or [""])[0].strip()
            if uid:
                self._uid[cid] = uid
                self._cap(self._uid)

    def from_browser(self, raw: str) -> tuple[bool, dict[str, list[str]] | None, str]:
        """Check a browser frame. Returns (allowed, headers, start line); headers is None for non-SIP frames."""
        self.reject = 403
        msg = parse_sip(raw)
        if msg is None:
            # Not parseable as SIP (keep-alive, junk). Anything mentioning replaces is not worth the risk.
            blob = raw.lower() + unquote(raw).lower()
            return ("replaces" not in blob, None, "")
        start, headers = msg
        if malformed(raw) or stray_replaces(raw):
            self.reject = 400
            return False, headers, start
        if not single_message(raw):
            self.reject = 400  # pipelined or truncated: only the first message would have been checked
            return False, headers, start
        if start.upper().startswith("SIP/2.0"):
            cid = (headers.get("call-id") or [""])[0].strip()
            if cid in self._in and 100 < _status(start) < 300 and _method(start, headers) == "INVITE":
                if _tag(headers, "from") == self._in[cid]:
                    self._confirm(cid, self._in[cid], _tag(headers, "to"))
                    if 200 <= _status(start) < 300 and cid in self._uid:
                        self._answered[cid] = self._uid.pop(cid)  # only counts once Asterisk ACKs it
                        self._cap(self._answered)
            return True, headers, start
        refs: list[str] = list(headers.get("replaces", []))
        for v in headers.get("refer-to", []):
            found = _replaces_values(v)
            if not found and "replaces" in (v + unquote(v)).lower():
                return False, headers, start  # mentions Replaces but we cannot read it: refuse
            refs.extend(found)
        for ref in refs:
            call_id, tags = _split_replaces(ref)
            if len(tags) != 2 or frozenset(tags) not in self.dialogs.get(call_id, ()):
                return False, headers, start
            self.dialogs.move_to_end(call_id)
        if start.upper().startswith("INVITE ") and headers.get("call-id") and not _tag(headers, "to"):
            self._out[headers["call-id"][0].strip()] = _tag(headers, "from")
            self._cap(self._out)
        return True, headers, start


# ---- REGISTER guard ------------------------------------------------------------------------------------------------
# Every socket on a shared line registers as the same pN-web AOR, so one member's REGISTER could otherwise hurt the
# others: `Contact: *` with `Expires: 0` removes every contact (the owner's too), and many distinct Contact URIs would
# push the owner's out through remove_existing/max_contacts. SIP.js sends one Contact URI per UA (and, on a plain
# unregister, the same one with Expires: 0), so a socket may use at most MAX_CONTACTS_PER_SOCKET distinct ones.

MAX_CONTACTS_PER_SOCKET = 2
_CONTACT_URI = re.compile(r"<([^>]*)>|([^\s<>;,]+)")


def contact_uris(values: list[str]) -> list[str] | None:
    """Distinct (lower-cased) Contact URIs of a REGISTER, or None when any Contact is the wildcard `*`."""
    out: list[str] = []
    for v in values:
        if v.strip() == "*":
            return None
        for part in _split_contacts(v):
            m = _CONTACT_URI.search(part)
            uri = (m.group(1) or m.group(2) or "").strip().lower() if m else ""
            if uri == "*":
                return None
            if uri and uri not in out:
                out.append(uri)
    return out


def _split_contacts(v: str) -> list[str]:
    parts, depth, cur = [], False, ""
    for ch in v:
        if ch == "<":
            depth = True
        elif ch == ">":
            depth = False
        if ch == "," and not depth:
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    return [*parts, cur]


class RegisterGuard:
    """Per-socket: refuses wildcard REGISTERs and more than MAX_CONTACTS_PER_SOCKET distinct Contact URIs."""

    def __init__(self) -> None:
        self.seen: set[str] = set()

    def allows(self, start: str, headers: dict[str, list[str]]) -> bool:
        if start.split(" ", 1)[0].upper() != "REGISTER":
            return True
        uris = contact_uris(headers.get("contact", []))
        if uris is None:
            return False
        if len(self.seen | set(uris)) > MAX_CONTACTS_PER_SOCKET:
            return False
        self.seen.update(uris)
        return True


def forbidden_response(start: str, headers: dict[str, list[str]], status: int = 403) -> str | None:
    """A 403 (or `status`) for the rejected request (None for ACK/non-requests or when it lacks the headers a response needs)."""
    method = start.split(" ", 1)[0].upper()
    if method == "ACK" or start.upper().startswith("SIP/2.0"):
        return None
    if not all(headers.get(h) for h in ("via", "from", "to", "call-id", "cseq")):
        return None
    to = headers["to"][0]
    if not _TAG_RE.search(to):
        to += ";tag=" + secrets.token_hex(6)
    lines = [f"SIP/2.0 {status} " + ("Bad Request" if status == 400 else "Forbidden")]
    lines += [f"Via: {v}" for v in headers["via"]]
    lines += [
        f"From: {headers['from'][0]}",
        f"To: {to}",
        f"Call-ID: {headers['call-id'][0]}",
        f"CSeq: {headers['cseq'][0]}",
    ]
    lines += ["Content-Length: 0", "", ""]
    return "\r\n".join(lines)


# ---- Endpoint binding ----------------------------------------------------------------------------------------
# The browser legs are Asterisk endpoints pN-web (N = profile id). A socket may only talk as the endpoints of profiles
# its own user owns or that an admin shared with them (a shared line is the SAME pN-web; nothing else opens up): any frame naming another profile's endpoint (From/To/Contact/Authorization username/request URI,
# percent-encoded or not) is refused, so a signed-in user can't REGISTER as, or call through, someone else's line even
# if they somehow learned that line's browser password.

_ENDPOINT_RE = re.compile(r"(?<![a-z0-9])p(\d{1,12})-(?:web|up|out|in)(?![a-z0-9-])")
RECHECK_SECONDS = 10  # how often an open socket re-validates its login session


def foreign_endpoints(raw: str, own: set[int]) -> set[int]:
    """Profile ids named by pN-(web|up|out|in) tokens in the frame that are not in `own`."""
    head = split_message(raw)[
        0
    ]  # only the SIP header block names endpoints; an SDP/body line that looks like one is data
    blob = head.lower() + "\n" + unquote(head).lower()
    return {int(n) for n in _ENDPOINT_RE.findall(blob)} - own


async def _own_profile_ids(user_id: int) -> set[int]:
    """Lines this user may speak as: their own plus the ones shared with them."""
    async with database.SessionLocal() as db:
        return await accessible_ids(db, user_id)


def _same_origin(ws: WebSocket) -> bool:
    if not ws.headers.get("origin"):
        return True  # non-browser client; still needs the cookie
    ok = origin_matches(ws.headers, ws.scope)
    if not ok:
        log.warning("phone WebSocket refused: %s", origin_mismatch_detail(ws.headers, ws.scope))
    return ok


async def _ws_user(ws: WebSocket, token: str | None, verify_exp: bool = True):
    """The signed-in user of this socket, by the same rules as deps.current_user_any: a trusted proxy's header wins,
    and a session minted from the proxy header dies when the proxy stops vouching for it. A call in progress is not cut
    at the cookie's absolute expiry: `verify_exp=False` re-checks revocation only (the expiry gates the open)."""
    async with database.SessionLocal() as db:
        if sso.proxy_header_active(ws):
            user = await sso.proxy_user(ws, db)
            if user and await modes.expire_if_due(db, user):  # same guest-expiry rule as the cookie path (deps.py)
                return None
            return user
        if sso.request_from_trusted_proxy(ws) and token_via(token, verify_exp) == "proxy":
            return None
        return await user_from_cookie(token, db, verify_exp)


@router.websocket("/ws-sip")
async def ws_sip(ws: WebSocket):
    if not _same_origin(ws):
        await ws.close(code=4403)
        return
    token = ws.cookies.get(COOKIE_NAME)
    user = await _ws_user(ws, token)
    if not user or user.must_change_password:
        await ws.close(code=4401)
        return
    own = await _own_profile_ids(user.id)
    own_checked = time.monotonic()

    try:
        upstream = await connect(
            f"ws://127.0.0.1:{config.ASTERISK_HTTP_PORT}/ws", subprotocols=["sip"], open_timeout=5, ping_interval=None
        )
    except (OSError, TimeoutError) as exc:
        log.warning("cannot reach Asterisk websocket: %s", exc)
        await ws.close(code=1013)
        return

    await ws.accept(subprotocol="sip")

    guard = ReplacesGuard(
        on_answer=lambda uid: answered.note(uid, user.id), on_retract=lambda uid: answered.retract(uid, user.id)
    )
    reg_guard = RegisterGuard()

    async def browser_to_asterisk():
        while True:
            msg = await ws.receive()
            if msg["type"] == "websocket.disconnect":
                return
            data = msg.get("text") if msg.get("text") is not None else msg.get("bytes")
            if data is None:
                continue
            raw = data if isinstance(data, str) else data.decode("utf-8", "replace")
            if len(raw) > _FRAME_LIMIT:
                continue  # Asterisk's own limit is far lower; nothing legitimate is this big
            nonlocal own, own_checked
            foreign = foreign_endpoints(raw, own)
            if foreign and time.monotonic() - own_checked > 2:  # a line added since this socket opened?
                own, own_checked = await _own_profile_ids(user.id), time.monotonic()
                foreign = foreign_endpoints(raw, own)
            if foreign:
                log.warning(
                    "user %s: blocked SIP frame naming another account's endpoint (%s)", user.id, sorted(foreign)
                )
                parsed = parse_sip(raw)
                resp = forbidden_response(parsed[0], parsed[1]) if parsed else None
                if resp:
                    await ws.send_text(resp)
                continue
            parsed_reg = parse_sip(raw) if raw.lstrip("\r\n")[:9].upper() == "REGISTER " else None
            if parsed_reg and not reg_guard.allows(*parsed_reg):
                log.warning("user %s: blocked a REGISTER with a wildcard or too many Contact URIs", user.id)
                resp = forbidden_response(parsed_reg[0], parsed_reg[1])
                if resp:
                    await ws.send_text(resp)
                continue
            ok, headers, start = guard.from_browser(raw)
            if not ok:
                log.warning(
                    "user %s: blocked SIP request referencing a dialog from another connection (%s)",
                    user.id,
                    start[:60],
                )
                resp = forbidden_response(start, headers, guard.reject) if headers else None
                if resp:
                    await ws.send_text(resp)
                continue
            await upstream.send(data)

    async def asterisk_to_browser():
        async for data in upstream:
            guard.from_asterisk(data if isinstance(data, str) else data.decode("utf-8", "replace"))
            if isinstance(data, bytes):
                await ws.send_bytes(data)
            else:
                await ws.send_text(data)

    close_code = 1000

    async def revalidate():
        """A logged-out, revoked, disabled or password-changed session must not keep a phone line open."""
        while True:
            await asyncio.sleep(RECHECK_SECONDS)
            current = await _ws_user(ws, token, verify_exp=False)
            if not current or current.id != user.id or current.must_change_password:
                raise _SessionEnded
            held = await _own_profile_ids(user.id)
            if own - held:  # a line was unshared (or deleted): drop this socket; it reconnects with what is left
                raise _LineRevoked

    tasks = [
        asyncio.create_task(browser_to_asterisk()),
        asyncio.create_task(asterisk_to_browser()),
        asyncio.create_task(revalidate()),
    ]

    def kill() -> None:  # revoke_sessions() / logout: close this socket right now
        for t in tasks:
            t.cancel()

    handle = SocketHandle(user.id, token_sid(token), kill)
    register_socket(handle)
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        if all(t.cancelled() for t in done) or any(
            not t.cancelled() and isinstance(t.exception(), _SessionEnded) for t in done
        ):
            close_code = 4401
        elif any(not t.cancelled() and isinstance(t.exception(), _LineRevoked) for t in done):
            close_code = 1008
    except (WebSocketDisconnect, ConnectionClosed):
        pass
    finally:
        unregister_socket(handle)
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await upstream.close()
        try:
            await ws.close(code=close_code)
        except Exception:  # noqa: BLE001  browser already gone
            pass
