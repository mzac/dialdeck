"""Server-side call history, written from dialplan UserEvents and read per user."""

import logging
from datetime import datetime, timedelta, timezone
from urllib.parse import unquote

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .. import database
from ..database import get_db
from ..deps import current_user
from ..models import CallRecord, SipProfile, User, now

log = logging.getLogger("dialdeck.history")
router = APIRouter(prefix="/api/history", tags=["history"])
MAX_PER_USER = 1000


def disposition_for(direction: str, status: str, answered_secs: int, cause: int | None) -> str:
    status = status.upper()
    if status == "ANSWER" or answered_secs > 0:
        return "answered"
    if status == "BUSY":
        # inbound BUSY is the browser declining (486 for DND/busy), which is a missed call for the user
        return "missed" if direction == "in" else "busy"
    if status in ("CHANUNAVAIL", "CONGESTION"):
        return "failed"
    if direction == "in":
        # CANCEL with cause 26: another device/extension picked up
        if cause == 26:
            return "answered_elsewhere"
        return "missed"  # NOANSWER, CANCEL, or hung up while waiting for the phone to come online
    if status in ("NOANSWER", "CANCEL"):
        return "cancelled"
    return "failed"  # no dial status: bad number, early hangup


def _int(v: str | None) -> int | None:
    try:
        return int(v) if v not in (None, "") else None
    except ValueError:
        return None


def _text(v: str | None, limit: int = 128) -> str:
    # the dialplan URI-encodes free text so commas/newlines can't break the UserEvent
    return "".join(c for c in unquote(v or "") if ord(c) >= 32)[:limit]


async def _prune(db: AsyncSession, owner_id: int) -> None:
    old = (
        select(CallRecord.id)
        .where(CallRecord.owner_id == owner_id)
        .order_by(CallRecord.started_at.desc(), CallRecord.id.desc())
        .offset(MAX_PER_USER)
    )
    await db.execute(delete(CallRecord).where(CallRecord.id.in_(old)))


async def handle_event(ev: dict[str, str]) -> None:
    """Handle a DialDeckCallStart / DialDeckCallEnd AMI UserEvent. Other events are ignored."""
    kind = ev.get("UserEvent")
    if kind == "DialDeckScreen":
        await _record_screened(ev)
        return
    if kind not in ("DialDeckCallStart", "DialDeckCallEnd"):
        return
    pid = _int(ev.get("Profile"))
    uid = _text(ev.get("Uniqueid"), 64)
    direction = ev.get("Direction", "")
    if pid is None or not uid or direction not in ("in", "out"):
        return
    if kind == "DialDeckCallStart" and direction == "out" and not _text(ev.get("Number")):
        return  # no dialled number = nothing to log (the built-in echo test shows up this way); it would never get an End
    for attempt in (1, 2):
        try:
            await _record(kind, pid, uid, direction, ev)
            return
        except IntegrityError:
            # A concurrent writer inserted the row for this uniqueid first: retry as an update.
            if attempt == 2:
                log.exception("could not record call event")
        except Exception:  # noqa: BLE001  (never let a bad row kill the AMI listener)
            log.exception("could not record call event")
            return


# DialDeckScreen Reason -> disposition. Neither counts as missed (/unseen) and neither rings or pushes.
SCREEN_DISPOSITIONS = {"blocked": "blocked", "anonymous": "screened", "quiet": "quiet"}


async def _record_screened(ev: dict[str, str]) -> None:
    """A call rejected by the user's screening rules (block list, anonymous policy, quiet hours): one closed row."""
    pid = _int(ev.get("Profile"))
    uid = _text(ev.get("Uniqueid"), 64)
    disposition = SCREEN_DISPOSITIONS.get(ev.get("Reason", ""))
    if pid is None or not uid or disposition is None:
        return
    try:
        async with database.SessionLocal() as db:
            owner = await db.scalar(select(SipProfile.owner_id).where(SipProfile.id == pid))
            if owner is None:
                return
            if await db.scalar(
                select(CallRecord.id).where(CallRecord.uniqueid == uid, CallRecord.owner_id == owner).limit(1)
            ):
                return  # the same event delivered twice: one closed row is enough
            t = now()
            db.add(
                CallRecord(
                    owner_id=owner, profile_id=pid, uniqueid=uid, direction="in", remote_number=_text(ev.get("Number")),
                    remote_name=_text(ev.get("Name")), started_at=t, ended_at=t, disposition=disposition,
                )
            )  # fmt: skip
            await db.flush()
            await _prune(db, owner)
            await db.commit()
    except Exception:  # noqa: BLE001
        log.exception("could not record screened call")


async def _record(kind: str, pid: int, uid: str, direction: str, ev: dict[str, str]) -> None:
    async with database.SessionLocal() as db:
        owner = await db.scalar(select(SipProfile.owner_id).where(SipProfile.id == pid))
        if owner is None:
            return
        rec = await db.scalar(
            select(CallRecord).where(CallRecord.uniqueid == uid, CallRecord.owner_id == owner).limit(1)
        )
        number = _text(ev.get("Number"))
        name = _text(ev.get("Name"))
        if rec is None:
            rec = CallRecord(
                owner_id=owner, profile_id=pid, uniqueid=uid, direction=direction, remote_number=number,
                remote_name=name, started_at=now(),
            )  # fmt: skip
            db.add(rec)
        if kind == "DialDeckCallEnd":
            ended = now()
            secs = max(_int(ev.get("Answered")) or 0, 0)
            cause = _int(ev.get("Cause"))
            rec.ended_at = ended
            rec.hangup_cause = cause
            rec.disposition = disposition_for(direction, ev.get("Status", ""), secs, cause)
            if rec.disposition == "answered":
                rec.answered_at = ended - timedelta(seconds=secs)
            if number and not rec.remote_number:
                rec.remote_number = number
            if name and not rec.remote_name:
                rec.remote_name = name
        await db.flush()
        await _prune(db, owner)
        await db.commit()


STALE_AFTER = timedelta(hours=3)


async def close_stale() -> int:
    """Startup housekeeping: a lost End event (crash/restart mid-call) leaves a row "in progress" forever.

    Close rows still open after STALE_AFTER: unanswered inbound -> missed, everything else -> failed
    (an answered call that lost its End event has no reliable duration, so it is not claimed as answered).
    """
    cutoff = now() - STALE_AFTER
    async with database.SessionLocal() as db:
        rows = await db.scalars(
            select(CallRecord).where(
                CallRecord.ended_at.is_(None), CallRecord.disposition.is_(None), CallRecord.started_at < cutoff
            )
        )
        n = 0
        for r in rows:
            r.ended_at = r.started_at
            r.disposition = "missed" if r.direction == "in" else "failed"
            n += 1
        await db.commit()
    return n


# ---- API -------------------------------------------------------------------------------


class CallOut(BaseModel):
    id: int
    profile_id: int | None
    profile_label: str
    direction: str
    remote_number: str
    remote_name: str
    started_at: int  # epoch ms
    answered_at: int | None
    ended_at: int | None
    seconds: int
    disposition: str | None


def _ms(d: datetime | None) -> int | None:
    if d is None:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return int(d.timestamp() * 1000)


@router.get("", response_model=list[CallOut])
async def list_history(
    limit: int = Query(100, ge=1, le=MAX_PER_USER),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    rows = await db.execute(
        select(CallRecord, SipProfile.label)
        .outerjoin(
            SipProfile,
            (SipProfile.id == CallRecord.profile_id) & (SipProfile.owner_id == CallRecord.owner_id),
        )
        .where(CallRecord.owner_id == user.id)
        .order_by(CallRecord.started_at.desc(), CallRecord.id.desc())
        .limit(limit)
    )
    out = []
    for r, label in rows:
        answered, ended = _ms(r.answered_at), _ms(r.ended_at)
        out.append(
            CallOut(
                id=r.id, profile_id=r.profile_id, profile_label=label or "Deleted account", direction=r.direction,
                remote_number=r.remote_number, remote_name=r.remote_name, started_at=_ms(r.started_at) or 0,
                answered_at=answered, ended_at=ended,
                seconds=max((ended - answered) // 1000, 0) if answered and ended else 0,
                disposition=r.disposition,
            )
        )  # fmt: skip
    return out


@router.get("/unseen")
async def unseen(since: int = Query(0, ge=0), user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Missed inbound calls newer than `since` (epoch ms), for the tab badge."""
    t = datetime.fromtimestamp(since / 1000, tz=timezone.utc)
    n = await db.scalar(
        select(func.count()).where(
            CallRecord.owner_id == user.id,
            CallRecord.direction == "in",
            CallRecord.disposition == "missed",
            CallRecord.started_at > t,
        )
    )
    return {"missed": n or 0}


@router.delete("", status_code=204)
async def clear_history(
    before: int | None = Query(None, ge=0, description="epoch ms: only delete calls started at or before this"),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    q = delete(CallRecord).where(CallRecord.owner_id == user.id)
    if before is not None:
        q = q.where(CallRecord.started_at < datetime.fromtimestamp((before + 1) / 1000, tz=timezone.utc))
    await db.execute(q)
    await db.commit()


@router.delete("/{rid}", status_code=204)
async def delete_record(rid: int, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    r = await db.get(CallRecord, rid)
    if not r or r.owner_id != user.id:
        raise HTTPException(404, "Call not found")
    await db.delete(r)
    await db.commit()
