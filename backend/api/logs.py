"""Admin log viewer API: scrubbed Asterisk + DialDeck log lines (poll, live stream, download, temporary verbose).

Lines can contain phone numbers and caller names of every user, so everything here is admin-only (403, like the
other admin endpoints). Secrets are removed before a line enters the buffer (see logbuffer.scrub).
"""

import asyncio
import json
import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse, StreamingResponse
from pydantic import BaseModel, Field

from .. import config, database
from ..asterisk.manager import asterisk
from ..auth import COOKIE_NAME
from ..deps import require_admin, user_from_cookie
from ..logbuffer import LEVELS, SOURCES, Line, buffer
from ..models import User

router = APIRouter(prefix="/api/admin/logs", tags=["logs"])

HEARTBEAT_SECONDS = 15
POLL_SECONDS = 1.0
RECHECK_SECONDS = 10.0  # how often a live stream re-validates the admin's session
BATCH = 200


class VerboseIn(BaseModel):
    minutes: int = Field(ge=1, le=30)
    sip: bool = False


def _filters(source: str, level: str) -> tuple[str, str]:
    if source and source not in SOURCES:
        raise HTTPException(422, "source must be asterisk or app")
    if level and level.upper() not in LEVELS:
        raise HTTPException(422, "unknown level")
    return source, level.upper()


@router.get("")
async def get_logs(
    source: str = "",
    level: str = "",
    q: str = Query("", max_length=200),
    after_id: int = Query(0, ge=0),
    limit: int = Query(500, ge=1, le=2000),
    _: User = Depends(require_admin),
):
    """With after_id=0: the newest `limit` matches. With after_id=N: matches newer than N, oldest first."""
    source, level = _filters(source, level)
    last_id = buffer.last_id()  # read first: a line added meanwhile is picked up by the next poll
    lines = [ln for ln in buffer.query(source, level, q, after_id, limit) if ln.id <= last_id]
    return {"lines": [ln.as_dict() for ln in lines], "last_id": last_id, "verbose": asterisk.verbose_status()}


def _fmt(ln: Line) -> str:
    ts = datetime.fromtimestamp(ln.ts, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    return f"{ts} {ln.source:<8} {ln.level:<7} {ln.text}"


@router.get("/download")
async def download(_: User = Depends(require_admin)):
    text = "\n".join(_fmt(ln) for ln in buffer.query(limit=100000)) + "\n"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return PlainTextResponse(
        text,
        headers={
            "Content-Disposition": f'attachment; filename="dialdeck-logs-{stamp}.txt"',
            "Cache-Control": "no-store",
        },
    )


async def _still_admin(token: str) -> bool:
    async with database.SessionLocal() as db:
        user = await user_from_cookie(token, db)
    return bool(user and user.role == "admin")


@router.get("/stream")
async def stream(
    request: Request,
    source: str = "",
    level: str = "",
    q: str = Query("", max_length=200),
    after_id: int | None = Query(None, ge=0),
    _: User = Depends(require_admin),
):
    """Server-Sent Events: `data: {line}` per new line, a comment heartbeat every 15 s. Ends when the session does."""
    source, level = _filters(source, level)
    token = request.cookies.get(COOKIE_NAME)
    last = buffer.last_id() if after_id is None else after_id

    async def events():
        nonlocal last
        beat = checked = time.monotonic()
        yield "retry: 3000\n\n"
        while not await request.is_disconnected():
            now = time.monotonic()
            if token and now - checked >= RECHECK_SECONDS:
                checked = now
                if not await _still_admin(token):  # logged out, revoked, disabled or demoted
                    yield "event: end\ndata: signed-out\n\n"
                    return
            snap = buffer.last_id()
            batch = [ln for ln in buffer.query(source, level, q, last, BATCH) if ln.id <= snap]
            if batch:
                last = batch[-1].id if len(batch) >= BATCH else snap
                for ln in batch:
                    yield f"id: {ln.id}\ndata: {json.dumps(ln.as_dict())}\n\n"
                beat = now
                continue
            last = max(last, snap)
            if now - beat >= HEARTBEAT_SECONDS:
                beat = now
                yield ": heartbeat\n\n"
            await asyncio.sleep(POLL_SECONDS)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


@router.get("/verbose")
async def verbose_status(_: User = Depends(require_admin)):
    return asterisk.verbose_status()


@router.post("/verbose")
async def start_verbose(body: VerboseIn, _: User = Depends(require_admin)):
    """Raise Asterisk's console verbosity (and optionally SIP tracing) for N minutes, then restore it."""
    if not config.ASTERISK_ENABLED:
        raise HTTPException(409, "The phone server is disabled")
    try:
        return await asterisk.start_verbose(body.minutes, body.sip)
    except (RuntimeError, TimeoutError) as exc:
        raise HTTPException(409, str(exc) or "Could not change the log level") from exc


@router.delete("/verbose")
async def stop_verbose(_: User = Depends(require_admin)):
    return await asterisk.stop_verbose()
