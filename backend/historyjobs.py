"""History background work: daily retention sweep and the missed-call digest push (batch J3).

Lifespan: `historyjobs.start()` on startup, `await historyjobs.stop()` on shutdown.
"""

import asyncio
import logging
import time
from dataclasses import dataclass, field
from datetime import timedelta

from sqlalchemy import delete, select

from . import database
from .models import CallRecord, HistoryPrefs, now

log = logging.getLogger("dialdeck.history")

RETENTION_INTERVAL = 24 * 3600
DIGEST_QUIET = 15 * 60  # seconds without a new missed call before the digest goes out
DIGEST_NAMES = 3


# ---- retention -------------------------------------------------------------------------------


async def run_retention() -> int:
    """Delete each user's OWN rows older than their retention_days (0 = keep). Pinned rows stay. Returns rows removed."""
    removed = 0
    async with database.SessionLocal() as db:
        prefs = (
            await db.execute(
                select(HistoryPrefs.user_id, HistoryPrefs.retention_days).where(HistoryPrefs.retention_days > 0)
            )
        ).all()
        for uid, days in prefs:
            cutoff = now() - timedelta(days=days)
            res = await db.execute(
                delete(CallRecord).where(
                    CallRecord.owner_id == uid, CallRecord.started_at < cutoff, CallRecord.pinned.is_(False)
                )
            )
            removed += res.rowcount or 0
        await db.commit()
    if removed:
        log.info("history retention removed %d row(s)", removed)
    return removed


async def _retention_loop() -> None:
    await asyncio.sleep(60)  # let startup settle
    while True:
        try:
            await run_retention()
        except Exception:  # noqa: BLE001
            log.exception("history retention failed")
        await asyncio.sleep(RETENTION_INTERVAL)


# ---- missed-call digest ----------------------------------------------------------------------


@dataclass
class _Digest:
    profile_id: int
    label: str
    callers: list[str] = field(default_factory=list)
    count: int = 0
    task: asyncio.Task | None = None


_digests: dict[int, _Digest] = {}  # user id -> buffered missed calls


async def wants_digest(user_id: int) -> bool:
    async with database.SessionLocal() as db:
        p = await db.get(HistoryPrefs, user_id)
        return bool(p and p.digest)


def summary(count: int, callers: list[str]) -> str:
    return f"{count} missed calls{_names(callers)}"


def _names(callers: list[str]) -> str:
    seen: list[str] = []
    for c in callers:
        if c and c not in seen:
            seen.append(c)
    shown = seen[:DIGEST_NAMES]
    more = "…" if len(seen) > len(shown) else ""
    return f" ({', '.join(shown)}{more})" if shown else ""


def add_missed(user_id: int, profile_id: int, label: str, caller: str, name: str) -> None:
    """Buffer a missed call; the push goes out after DIGEST_QUIET seconds without another one."""
    d = _digests.get(user_id)
    if d is None:
        d = _digests[user_id] = _Digest(profile_id, label)
    elif d.profile_id != profile_id:
        d.label = ""  # calls on several lines: no single label
    d.count += 1
    d.callers.append(name or caller)
    if d.task is not None:
        d.task.cancel()
    d.task = asyncio.create_task(_flush_later(user_id))


async def _flush_later(user_id: int) -> None:
    await asyncio.sleep(DIGEST_QUIET)
    await flush(user_id)


async def flush(user_id: int) -> int:
    """Send the buffered digest now (one push; a lone missed call goes out as the usual single notification)."""
    from . import push

    d = _digests.pop(user_id, None)
    if d is None:
        return 0
    if d.task is not None and d.task is not asyncio.current_task():
        d.task.cancel()
    if d.count == 1:
        who = d.callers[0] if d.callers else ""
        msg = {"type": "missed", "profile": d.profile_id, "label": d.label, "caller": who, "name": ""}
    else:
        msg = {
            "type": "missed", "profile": d.profile_id, "label": d.label, "caller": "", "name": "", "count": d.count,
            "summary": summary(d.count, d.callers),
            "tk": "push.missed.digest", "tn": d.count, "tp": {"names": _names(d.callers)},
        }  # fmt: skip
    msg["ts"] = int(time.time() * 1000)
    try:
        return await push.send_to_user(user_id, msg, ttl=3600)
    except Exception:  # noqa: BLE001
        log.exception("missed-call digest push failed")
        return 0


# ---- lifecycle -------------------------------------------------------------------------------

_tasks: list[asyncio.Task] = []


def start() -> None:
    if not _tasks:
        _tasks.append(asyncio.create_task(_retention_loop()))


async def stop() -> None:
    for t in _tasks + [d.task for d in _digests.values() if d.task]:
        t.cancel()
    _tasks.clear()
    _digests.clear()
