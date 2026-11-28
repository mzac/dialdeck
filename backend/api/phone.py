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


def parse_sip(raw: str) -> tuple[str, dict[str, list[str]]] | None:
    """(start line, headers) of a SIP message, or None when it is not one (e.g. a keep-alive).

    Header names are lower-cased with compact forms expanded; folded lines are joined; the body is ignored.
    """
    head = re.split(r"\r?\n[ \t]*\r?\n|\r[ \t]*\r", raw, maxsplit=1)[0]
    lines = re.split(r"\r\n|\n|\r", head.lstrip("\r\n"))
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


def _tags(headers: dict[str, list[str]]) -> set[str]:
    out: set[str] = set()
    for h in ("from", "to"):
        for v in headers.get(h, []):
            out.update(m.group(1).lower() for m in _TAG_RE.finditer(v))
    return out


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
    """Per-websocket record of dialogs, and the check on browser requests that reference one via Replaces."""

    def __init__(self) -> None:
        self.dialogs: OrderedDict[str, set[str]] = OrderedDict()

    def _touch(self, call_id: str, tags: set[str]) -> None:
        known = self.dialogs.setdefault(call_id, set())
        known.update(tags)
        self.dialogs.move_to_end(call_id)
        while len(self.dialogs) > _MAX_DIALOGS:
            self.dialogs.popitem(last=False)

    def from_asterisk(self, raw: str) -> None:
        """Everything Asterisk sends us on this socket belongs to a dialog of this user."""
        msg = parse_sip(raw)
        if msg and msg[1].get("call-id"):
            self._touch(msg[1]["call-id"][0].strip(), _tags(msg[1]))

    def from_browser(self, raw: str) -> tuple[bool, dict[str, list[str]] | None, str]:
        """Check a browser frame. Returns (allowed, headers, start line); headers is None for non-SIP frames."""
        msg = parse_sip(raw)
        if msg is None:
            # Not parseable as SIP (keep-alive, junk). Anything mentioning replaces is not worth the risk.
            blob = raw.lower() + unquote(raw).lower()
            return ("replaces" not in blob, None, "")
        start, headers = msg
        if start.upper().startswith("SIP/2.0"):
            # Responses never take over a dialog. For a dialog Asterisk already opened on this socket (an incoming
            # call) our own UAS tag is learnt here; unknown Call-IDs are never added from a browser response.
            cid = (headers.get("call-id") or [""])[0].strip()
            if cid in self.dialogs:
                self._touch(cid, _tags(headers))
            return True, headers, start
        refs: list[str] = list(headers.get("replaces", []))
        for v in headers.get("refer-to", []):
            found = _replaces_values(v)
            if not found and "replaces" in (v + unquote(v)).lower():
                return False, headers, start  # mentions Replaces but we cannot read it: refuse
            refs.extend(found)
        for ref in refs:
            call_id, tags = _split_replaces(ref)
            known = self.dialogs.get(call_id)
            if known is None or not tags <= known:
                return False, headers, start
            self.dialogs.move_to_end(call_id)
        if start.upper().startswith("INVITE ") and headers.get("call-id"):
            # A dialog this browser starts. Only its own From tag: a forged Call-ID gains no one else's tags.
            own = {m.group(1).lower() for v in headers.get("from", []) for m in _TAG_RE.finditer(v)}
            self._touch(headers["call-id"][0].strip(), own)
        return True, headers, start


def forbidden_response(start: str, headers: dict[str, list[str]]) -> str | None:
    """A 403 for the rejected request (None for ACK/non-requests or when it lacks the headers a response needs)."""
    method = start.split(" ", 1)[0].upper()
    if method == "ACK" or start.upper().startswith("SIP/2.0"):
        return None
    if not all(headers.get(h) for h in ("via", "from", "to", "call-id", "cseq")):
        return None
    to = headers["to"][0]
    if not _TAG_RE.search(to):
        to += ";tag=" + secrets.token_hex(6)
    lines = ["SIP/2.0 403 Forbidden"]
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
                resp = forbidden_response(start, headers) if headers else None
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
