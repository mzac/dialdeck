"""In-memory ring buffer of recent Asterisk + DialDeck log lines for the admin log viewer.

Secrets are scrubbed *before* a line is stored, so nothing downstream (API, SSE, download) can leak them. Generated
Asterisk config files are never read here; only what Asterisk prints and what the app logs. Lines can still contain
phone numbers and caller names, which is why every endpoint is admin-only.
"""

import logging
import re
import threading
import time
from collections import deque
from dataclasses import dataclass

MAX_LINE = 2000
RANK = {"DEBUG": 0, "VERBOSE": 1, "INFO": 1, "NOTICE": 2, "WARNING": 3, "ERROR": 4}
LEVELS = tuple(RANK)
SOURCES = ("asterisk", "app")

_HEADERS = re.compile(
    r"(?i)\b(proxy-authorization|authorization|www-authenticate|proxy-authenticate|set-cookie|cookie)\s*:[^\r\n]*"
)
_KV = re.compile(r"""(?ix)
    ([\w-]*(?:password|passwd|secret|pwd|token|api[_-]?key))   # password=, secret:, ami_secret=, access_token=
    (\s*[=:]\s*)
    ("[^"]*"|'[^']*'|[^\s,;&]+)
    """)
_DIGEST = re.compile(r"(?i)\b(nonce|cnonce|response|opaque)(\s*=\s*)(\"[^\"]*\"|[^\s,]+)")
_BEARER = re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{6,}")
_JWT = re.compile(r"\beyJ[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]*")
_ASTERISK = re.compile(r"^\[[^\]]*\]\s+(DEBUG|VERBOSE|NOTICE|WARNING|ERROR|DTMF|EVENT)\b")
_REDACTED = "[scrubbed]"


def scrub(text: str, limit: int | None = MAX_LINE) -> str:
    """Remove credentials from one log line (SIP auth headers, cookies, bearer tokens, digest fields, secrets)."""
    if limit:
        text = text[:limit]
    text = _HEADERS.sub(lambda m: f"{m.group(1)}: {_REDACTED}", text)
    text = _KV.sub(lambda m: f"{m.group(1)}{m.group(2)}{_REDACTED}", text)
    text = _DIGEST.sub(lambda m: f"{m.group(1)}{m.group(2)}{_REDACTED}", text)
    text = _BEARER.sub(lambda m: f"{m.group(1)} {_REDACTED}", text)
    return _JWT.sub(_REDACTED, text)


def asterisk_level(line: str) -> str | None:
    """Level of an Asterisk console line ("[2026-..] NOTICE[12] file.c: ..."), None for continuation lines."""
    m = _ASTERISK.match(line)
    if not m:
        return None
    lvl = m.group(1)
    return lvl if lvl in RANK else "VERBOSE" if lvl == "EVENT" else "DEBUG"


@dataclass(frozen=True)
class Line:
    id: int
    ts: float
    source: str
    level: str
    text: str

    def as_dict(self) -> dict:
        return {"id": self.id, "ts": self.ts, "source": self.source, "level": self.level, "text": self.text}


class LogBuffer:
    def __init__(self, capacity: int = 5000, follow_setting: bool = False) -> None:
        self._follow = follow_setting
        self._lock = threading.Lock()
        self._lines: deque[Line] = deque(maxlen=capacity)
        self._next = 1
        self._last_ast_level = "VERBOSE"
        self._adds = 0

    def _fit(self) -> None:
        from . import config

        try:
            cap = int(config.LOG_BUFFER_LINES)
        except Exception:  # noqa: BLE001
            return
        if cap != self._lines.maxlen and 100 <= cap <= 100000:
            self._lines = deque(self._lines, maxlen=cap)

    def add(self, source: str, level: str, text: str, ts: float | None = None) -> None:
        text = scrub(text.rstrip())
        with self._lock:
            if self._follow and self._adds % 200 == 0:
                self._fit()
            self._adds += 1
            self._lines.append(Line(self._next, ts or time.time(), source, level, text))
            self._next += 1

    def add_asterisk(self, raw: str) -> None:
        """One stdout line from Asterisk. Un-prefixed lines (SIP traces, CLI output) inherit the previous level."""
        lvl = asterisk_level(raw)
        if lvl:
            self._last_ast_level = lvl
        self.add("asterisk", lvl or self._last_ast_level, raw)

    def last_id(self) -> int:
        return self._next - 1

    def query(self, source: str = "", level: str = "", q: str = "", after_id: int = 0, limit: int = 500) -> list[Line]:
        """Lines with id > after_id (oldest first). With after_id=0 the *newest* `limit` matches are returned."""
        floor = RANK.get(level.upper(), 0) if level else 0
        needle = q.lower()
        with self._lock:
            snapshot = list(self._lines)
        out = [
            ln
            for ln in snapshot
            if ln.id > after_id
            and (not source or ln.source == source)
            and RANK.get(ln.level, 0) >= floor
            and (not needle or needle in ln.text.lower())
        ]
        return out[:limit] if after_id else out[-limit:]

    def clear(self) -> None:
        with self._lock:
            self._lines.clear()


buffer = LogBuffer(follow_setting=True)


class BufferHandler(logging.Handler):
    """Feeds DialDeck's own log records (not Asterisk's relayed stdout, not access logs) into the buffer."""

    def emit(self, record: logging.LogRecord) -> None:
        if getattr(record, "asterisk_line", False) or record.name == "uvicorn.access":
            return
        try:
            level = "ERROR" if record.levelno >= logging.ERROR else record.levelname
            if level not in RANK:
                level = "INFO"
            buffer.add("app", level, f"{record.name}: {self.format(record)}", record.created)
        except Exception:  # noqa: BLE001
            pass


class ScrubFilter(logging.Filter):
    """Scrubs every record on the way to a handler, so credentials never reach stdout (`docker logs`) either.

    Attached to the *handlers* (a logger-level filter would not see records from child loggers). Covers the relayed
    Asterisk output, app messages with their arguments, and tracebacks.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            if record.name == "uvicorn.access" and isinstance(record.args, tuple):
                # uvicorn's formatter unpacks the args tuple itself: keep its shape, scrub the strings (query tokens)
                record.args = tuple(scrub(a, None) if isinstance(a, str) else a for a in record.args)
            else:
                record.msg = scrub(record.getMessage(), None)
                record.args = None
            if record.exc_info and not record.exc_text:
                record.exc_text = logging.Formatter().formatException(record.exc_info)
            if record.exc_text:
                record.exc_text = scrub(record.exc_text, None)
            if record.stack_info:
                record.stack_info = scrub(record.stack_info, None)
        except Exception:  # noqa: BLE001
            record.msg, record.args = "[log line withheld: scrub failed]", None
            record.exc_info = record.exc_text = None
        return True


_SCRUB = ScrubFilter()


def _scrub_handlers() -> None:
    for name in ("", "uvicorn", "uvicorn.error", "uvicorn.access"):
        for h in logging.getLogger(name).handlers:
            if _SCRUB not in h.filters:
                h.addFilter(_SCRUB)


def install() -> None:
    _scrub_handlers()
    root = logging.getLogger()
    if not any(isinstance(h, BufferHandler) for h in root.handlers):
        h = BufferHandler()
        h.setFormatter(logging.Formatter("%(message)s"))
        root.addHandler(h)
    _scrub_handlers()
