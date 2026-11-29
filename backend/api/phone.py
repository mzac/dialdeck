"""WebSocket bridge: browser (SIP over WSS) → app (checks login) → Asterisk on localhost."""

import asyncio
import logging
import re
import secrets
from collections import OrderedDict
from urllib.parse import unquote, urlparse

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

from .. import config, database
from ..auth import COOKIE_NAME
from ..deps import user_from_cookie

router = APIRouter()
log = logging.getLogger("dialdeck.ws")


# ---- Replaces guard -------------------------------------------------------------------------------------------
# A SIP "Replaces" (RFC 3891: INVITE header, or the Replaces= param of a Refer-To URI) makes Asterisk take over an
# existing dialog. Asterisk would honour a Call-ID it knows from any user, so the proxy only lets a browser name
# dialogs it has itself seen on THIS websocket (one websocket == one user and one line).

_COMPACT = {"i": "call-id", "r": "refer-to", "v": "via", "f": "from", "t": "to"}
_MAX_DIALOGS = 500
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


class ReplacesGuard:
    """Per-websocket record of *established* dialogs, and the check on browser requests that name one via Replaces.

    A dialog is (Call-ID, {tag, tag}) and is recorded only once Asterisk has confirmed it: its To tag in a 1xx/2xx
    to a browser INVITE, or the browser's own To tag in a 1xx/2xx to an INVITE from Asterisk. A browser cannot make
    up Call-IDs or tags, and Replaces must match a recorded pair exactly (either orientation).
    """

    def __init__(self) -> None:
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
        if start.upper().startswith("SIP/2.0"):
            if cid in self._out and 100 < _status(start) < 300 and _method(start, h) == "INVITE":
                if _tag(h, "from") == self._out[cid] and _tag(h, "to"):
                    self._confirm(cid, self._out[cid], _tag(h, "to"))
        elif start.upper().startswith("INVITE ") and not _tag(h, "to") and _tag(h, "from"):
            self._in[cid] = _tag(h, "from")
            self._cap(self._in)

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


def _same_origin(ws: WebSocket) -> bool:
    origin = ws.headers.get("origin")
    if not origin:
        return True  # non-browser client; still needs the cookie
    host = ws.headers.get("x-forwarded-host") or ws.headers.get("host", "")
    return urlparse(origin).netloc == host.split(",")[0].strip()


@router.websocket("/ws-sip")
async def ws_sip(ws: WebSocket):
    if not _same_origin(ws):
        await ws.close(code=4403)
        return
    async with database.SessionLocal() as db:
        user = await user_from_cookie(ws.cookies.get(COOKIE_NAME), db)
    if not user or user.must_change_password:
        await ws.close(code=4401)
        return

    try:
        upstream = await connect(
            f"ws://127.0.0.1:{config.ASTERISK_HTTP_PORT}/ws", subprotocols=["sip"], open_timeout=5, ping_interval=None
        )
    except (OSError, TimeoutError) as exc:
        log.warning("cannot reach Asterisk websocket: %s", exc)
        await ws.close(code=1013)
        return

    await ws.accept(subprotocol="sip")

    guard = ReplacesGuard()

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

    tasks = [asyncio.create_task(browser_to_asterisk()), asyncio.create_task(asterisk_to_browser())]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    except (WebSocketDisconnect, ConnectionClosed):
        pass
    finally:
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await upstream.close()
        try:
            await ws.close()
        except Exception:  # noqa: BLE001  browser already gone
            pass
