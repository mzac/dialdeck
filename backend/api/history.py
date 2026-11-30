"""Server-side call history, written from dialplan UserEvents and read per user."""

import csv
import io
import json
import logging
import re
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from urllib.parse import unquote

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import Integer, delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .. import answered, database
from ..database import get_db
from ..deps import current_user
from ..models import CallRecord, HistoryPrefs, SipProfile, User, now
from ..models_shares import ProfileShare
from ..profiles import accessible_ids, accessible_profile, audience

log = logging.getLogger("dialdeck.history")
router = APIRouter(prefix="/api/history", tags=["history"])
prefs_router = APIRouter(prefix="/api/me", tags=["history"])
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
    await db.execute(delete(CallRecord).where(CallRecord.id.in_(old), CallRecord.pinned.is_(False)))  # pinned stay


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
    """Write the call event for everyone who has the line: the owner and, for a shared line, each member. Every
    person gets their own row (own tags, notes, pin, delete)."""
    async with database.SessionLocal() as db:
        profile = await db.get(SipProfile, pid)
        if profile is None:
            return
        for owner in await audience(db, profile):
            await _record_for(db, owner, kind, pid, uid, direction, ev)
        await db.commit()
    if kind == "DialDeckCallEnd":
        answered.forget(uid)


async def _record_for(
    db: AsyncSession, owner: int, kind: str, pid: int, uid: str, direction: str, ev: dict[str, str]
) -> None:
    rec = await db.scalar(select(CallRecord).where(CallRecord.uniqueid == uid, CallRecord.owner_id == owner).limit(1))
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
        if rec.disposition == "answered" and direction == "in":
            # Shared line: the call rang everyone's browser but one person's device answered. Everyone else's row says
            # so. Unknown (nothing seen by the proxy) keeps the plain "answered".
            who = answered.who(uid)
            if who is not None and who != owner:
                rec.disposition = "answered_elsewhere"
        if rec.disposition == "answered":
            rec.answered_at = ended - timedelta(seconds=secs)
        if number and not rec.remote_number:
            rec.remote_number = number
        if name and not rec.remote_name:
            rec.remote_name = name
        _apply_pending(rec)
    await db.flush()
    await _prune(db, owner)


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


# ---- annotations: matching and the pending store ---------------------------------------------


MATCH_WINDOW_MS = 15_000
PENDING_TTL = 600  # seconds
PENDING_MAX_PER_USER = 20
MAX_TAGS, MAX_TAG_LEN = 5, 24
TAG_RE = re.compile(r"^[\w -]+$")


def number_matches(a: str, b: str) -> bool:
    """Same number allowing for formatting and prefixes: compare the last min(len, 7) digits."""
    da, db_ = re.sub(r"\D", "", a), re.sub(r"\D", "", b)
    if not da or not db_:
        return bool(a) and a == b  # e.g. "anonymous"
    k = min(len(da), len(db_), 7)
    return da[-k:] == db_[-k:]


@dataclass
class Pending:
    owner_id: int
    profile_id: int
    direction: str
    number: str
    started_ms: int
    note: str | None
    rating: int | None
    quality: dict | None
    expires: float


_pending: list[Pending] = []


def _purge_pending() -> None:
    t = time.monotonic()
    _pending[:] = [p for p in _pending if p.expires > t]


def _apply_annotation(rec: CallRecord, note: str | None, rating: int | None, quality: dict | None) -> None:
    if note is not None:
        rec.note = note
    if rating is not None:
        rec.rating = rating
    if quality:
        if quality.get("mos") is not None:
            rec.mos = quality["mos"]
        rest = {k: v for k, v in quality.items() if k != "mos" and v is not None}
        if rest:
            rec.quality_json = json.dumps(rest, separators=(",", ":"))[:200]


def _apply_pending(rec: CallRecord) -> None:
    """Called when a row closes: merge a waiting annotation that matches it."""
    _purge_pending()
    rec_ms = _ms(rec.started_at) or 0
    for p in list(_pending):
        if (
            p.owner_id == rec.owner_id and p.profile_id == rec.profile_id and p.direction == rec.direction  # owner-only: annotations are per person, not per line
            and abs(p.started_ms - rec_ms) <= MATCH_WINDOW_MS and number_matches(p.number, rec.remote_number)
        ):  # fmt: skip
            _apply_annotation(rec, p.note, p.rating, p.quality)
            _pending.remove(p)


def clean_tags(tags: list[str]) -> str:
    out: list[str] = []
    for raw in tags:
        tag = " ".join(raw.split())
        if not tag:
            continue
        if len(tag) > MAX_TAG_LEN or not TAG_RE.match(tag):
            raise HTTPException(422, f"Tags are up to {MAX_TAG_LEN} letters, digits, spaces, - or _")
        if tag.lower() not in (x.lower() for x in out):
            out.append(tag)
    if len(out) > MAX_TAGS:
        raise HTTPException(422, f"At most {MAX_TAGS} tags per call")
    return ",".join(out)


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
    note: str = ""
    rating: int | None = None
    mos: float | None = None
    quality: dict | None = None
    tags: list[str] = []
    follow_up: bool = False
    pinned: bool = False


def _ms(d: datetime | None) -> int | None:
    if d is None:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return int(d.timestamp() * 1000)


def _out(r: CallRecord, label: str | None) -> CallOut:
    answered, ended = _ms(r.answered_at), _ms(r.ended_at)
    try:
        quality = json.loads(r.quality_json) if r.quality_json else None
    except ValueError:
        quality = None
    if r.mos is not None:
        quality = {**(quality or {}), "mos": r.mos}
    return CallOut(
        id=r.id, profile_id=r.profile_id, profile_label=label or "Deleted account", direction=r.direction,
        remote_number=r.remote_number, remote_name=r.remote_name, started_at=_ms(r.started_at) or 0,
        answered_at=answered, ended_at=ended,
        seconds=max((ended - answered) // 1000, 0) if answered and ended else 0,
        disposition=r.disposition, note=r.note or "", rating=r.rating, mos=r.mos, quality=quality,
        tags=[x for x in (r.tags or "").split(",") if x], follow_up=bool(r.follow_up), pinned=bool(r.pinned),
    )  # fmt: skip


def _with_label():
    member = select(ProfileShare.id).where(
        ProfileShare.profile_id == SipProfile.id, ProfileShare.user_id == CallRecord.owner_id
    )
    return select(CallRecord, SipProfile.label).outerjoin(
        SipProfile,
        (SipProfile.id == CallRecord.profile_id)
        & ((SipProfile.owner_id == CallRecord.owner_id) | member.exists()),  # owner-only: or a member's own row
    )


def _like_escape(v: str) -> str:
    return v.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@router.get("", response_model=list[CallOut])
async def list_history(
    limit: int = Query(100, ge=1, le=MAX_PER_USER),
    number: str | None = Query(None, max_length=128, description="only calls with this number (suffix match)"),
    tag: str | None = Query(None, max_length=MAX_TAG_LEN),
    follow_up: bool | None = None,
    pinned: bool | None = None,
    before: int | None = Query(None, ge=0, description="cursor: epoch ms; only calls started before this"),
    before_id: int | None = Query(None, ge=0, description="with `before`: ties on the same ms continue below this id"),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    q = _with_label().where(CallRecord.owner_id == user.id)
    if number:
        digits = re.sub(r"\D", "", number)
        if digits:
            plain = CallRecord.remote_number
            for ch in " -().":  # strip common formatting before comparing the tail
                plain = func.replace(plain, ch, "")
            q = q.where(plain.like("%" + digits[-9:], escape="\\") | (CallRecord.remote_number == number))
        else:
            q = q.where(CallRecord.remote_number == number)
    if tag:
        wrapped = "," + func.lower(func.coalesce(CallRecord.tags, "")) + ","
        q = q.where(wrapped.like(f"%,{_like_escape(tag.lower())},%", escape="\\"))
    if follow_up is not None:
        q = q.where(CallRecord.follow_up == follow_up)
    if pinned is not None:
        q = q.where(CallRecord.pinned == pinned)
    if before is not None:
        t = datetime.fromtimestamp(before / 1000, tz=timezone.utc)
        if before_id is not None:
            q = q.where(or_(CallRecord.started_at < t, (CallRecord.started_at == t) & (CallRecord.id < before_id)))
        else:
            q = q.where(CallRecord.started_at < t)
    rows = await db.execute(q.order_by(CallRecord.started_at.desc(), CallRecord.id.desc()).limit(limit))
    return [_out(r, label) for r, label in rows]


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
    q = delete(CallRecord).where(CallRecord.owner_id == user.id, CallRecord.pinned.is_(False))  # pinned calls stay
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


class QualityIn(BaseModel):
    mos: float | None = Field(None, ge=1, le=5)
    rtt_ms: float | None = Field(None, ge=0, le=60_000)
    jitter_ms: float | None = Field(None, ge=0, le=60_000)
    loss_pct: float | None = Field(None, ge=0, le=100)


class AnnotateIn(BaseModel):
    profile_id: int
    direction: str = Field(pattern="^(in|out)$")
    number: str = Field(max_length=128)
    started_at_ms: int = Field(ge=0)
    note: str | None = Field(None, max_length=1000)
    rating: int | None = Field(None, ge=1, le=5)
    quality: QualityIn | None = None


@router.post("/annotate")
async def annotate(body: AnnotateIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Attach a note/rating/quality to the caller's own row for a call the browser just made or took.

    Matches profile + direction + number suffix with a start within +-15 s (closest wins). If the row isn't there
    yet (the End event hasn't arrived) the annotation waits 10 min and is applied when the row closes.
    Returns `{id, pending}`: `id` is null while pending.
    """
    try:
        await accessible_profile(db, user, body.profile_id)  # your own line or one shared with you
    except HTTPException:
        raise HTTPException(404, "Account not found") from None
    quality = body.quality.model_dump(exclude_none=True) if body.quality else None
    t = datetime.fromtimestamp(body.started_at_ms / 1000, tz=timezone.utc)
    w = timedelta(milliseconds=MATCH_WINDOW_MS)
    rows = await db.scalars(
        select(CallRecord).where(
            CallRecord.owner_id == user.id, CallRecord.profile_id == body.profile_id,
            CallRecord.direction == body.direction, CallRecord.started_at >= t - w, CallRecord.started_at <= t + w,
        )
    )  # fmt: skip
    cands = [r for r in rows if number_matches(body.number, r.remote_number)]
    if cands:
        rec = min(cands, key=lambda r: abs((_ms(r.started_at) or 0) - body.started_at_ms))
        _apply_annotation(rec, body.note, body.rating, quality)
        await db.commit()
        return {"id": rec.id, "pending": False}
    _purge_pending()
    mine = [p for p in _pending if p.owner_id == user.id]  # owner-only: annotations are per person, not per line
    if len(mine) >= PENDING_MAX_PER_USER:
        _pending.remove(mine[0])
    if len(_pending) >= 1000:
        del _pending[0]
    _pending.append(
        Pending(
            user.id,
            body.profile_id,
            body.direction,
            body.number,
            body.started_at_ms,
            body.note,
            body.rating,
            quality,
            time.monotonic() + PENDING_TTL,
        )
    )
    return {"id": None, "pending": True}


class PatchIn(BaseModel):
    note: str | None = Field(None, max_length=1000)
    rating: int | None = Field(None, ge=1, le=5)
    tags: list[str] | None = None
    follow_up: bool | None = None
    pinned: bool | None = None


async def _own(db: AsyncSession, user: User, rid: int) -> CallRecord:
    r = await db.get(CallRecord, rid)
    if not r or r.owner_id != user.id:
        raise HTTPException(404, "Call not found")
    return r


@router.patch("/{rid}", response_model=CallOut)
async def patch_record(rid: int, body: PatchIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    r = await _own(db, user, rid)
    sent = body.model_fields_set
    if "note" in sent:
        r.note = body.note or ""
    if "rating" in sent:
        r.rating = body.rating  # null clears it
    if "tags" in sent:
        r.tags = clean_tags(body.tags or [])
    if "follow_up" in sent and body.follow_up is not None:
        r.follow_up = body.follow_up
    if "pinned" in sent and body.pinned is not None:
        r.pinned = body.pinned
    await db.commit()
    label = None
    if r.profile_id is not None and r.profile_id in await accessible_ids(db, user.id):
        label = await db.scalar(select(SipProfile.label).where(SipProfile.id == r.profile_id))
    return _out(r, label)


class BulkIn(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=500)
    action: str = Field(pattern="^(delete|seen|tag|untag)$")
    tag: str | None = Field(None, max_length=MAX_TAG_LEN)


@router.post("/bulk")
async def bulk(body: BulkIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Act on several of the caller's own rows; ids that aren't theirs are ignored.

    `seen` has no server state (the badge counts from a client timestamp): it returns `seen_until`, the newest start
    (epoch ms) among the matched rows, for the client to move its marker to. `tag` skips rows already at the 5-tag
    cap and returns how many as `skipped`.
    """
    tag = ""
    if body.action in ("tag", "untag"):
        if not body.tag or not body.tag.strip():
            raise HTTPException(422, "tag is required")
        tag = clean_tags([body.tag])
    rows = list(await db.scalars(select(CallRecord).where(CallRecord.owner_id == user.id, CallRecord.id.in_(body.ids))))
    out: dict = {"count": len(rows)}
    if body.action == "delete":
        if rows:
            await db.execute(
                delete(CallRecord).where(CallRecord.owner_id == user.id, CallRecord.id.in_([r.id for r in rows]))
            )
    elif body.action == "seen":
        out["seen_until"] = max((_ms(r.started_at) or 0 for r in rows), default=None)
    else:
        skipped = 0
        for r in rows:
            cur = [x for x in (r.tags or "").split(",") if x]
            if body.action == "tag":
                if tag.lower() not in (x.lower() for x in cur):
                    if len(cur) >= MAX_TAGS:
                        skipped += 1  # at the cap: leave the row alone rather than failing the whole batch
                    else:
                        r.tags = clean_tags(cur + [tag])
            else:
                r.tags = ",".join(x for x in cur if x.lower() != tag.lower())
        if body.action == "tag":
            out["skipped"] = skipped  # rows already at the tag cap
    await db.commit()
    return out


# ---- CSV export ------------------------------------------------------------------------------


def csv_cell(v: object) -> object:
    """Neutralise spreadsheet formulas: text starting with = + - @ tab or CR gets a leading apostrophe."""
    if isinstance(v, str) and v and v[0] in "=+-@\t\r":
        return "'" + v
    return v


CSV_HEADER = [
    "started_at", "direction", "number", "name", "line", "disposition", "seconds", "note", "rating", "mos", "tags",
    "follow_up",
]  # fmt: skip


@router.get("/export.csv")
async def export_csv(
    from_: int | None = Query(None, alias="from", ge=0, description="epoch ms, inclusive"),
    to: int | None = Query(None, ge=0, description="epoch ms, inclusive"),
    user: User = Depends(current_user),
):
    q = _with_label().where(CallRecord.owner_id == user.id)
    if from_ is not None:
        q = q.where(CallRecord.started_at >= datetime.fromtimestamp(from_ / 1000, tz=timezone.utc))
    if to is not None:
        q = q.where(CallRecord.started_at <= datetime.fromtimestamp(to / 1000, tz=timezone.utc))
    q = q.order_by(CallRecord.started_at.desc(), CallRecord.id.desc()).execution_options(yield_per=500)

    async def gen():
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\r\n")
        w.writerow(CSV_HEADER)
        # own session: the request's one may be closed before a streamed body finishes
        async with database.SessionLocal() as db:
            result = await db.stream(q)
            n = 0
            async for r, label in result:
                o = _out(r, label)
                iso = datetime.fromtimestamp(o.started_at / 1000, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                cells = (
                    iso, o.direction, o.remote_number, o.remote_name, o.profile_label, o.disposition or "", o.seconds,
                    o.note, o.rating if o.rating is not None else "", o.mos if o.mos is not None else "",
                    ",".join(o.tags), "yes" if o.follow_up else "",
                )  # fmt: skip
                w.writerow([csv_cell(c) for c in cells])
                n += 1
                if n % 200 == 0:
                    yield buf.getvalue()
                    buf.seek(0)
                    buf.truncate()
        yield buf.getvalue()

    return StreamingResponse(
        gen(), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="dialdeck-history.csv"', "Cache-Control": "no-store"},
    )  # fmt: skip


# ---- stats -----------------------------------------------------------------------------------

WEEK_S = 7 * 86400


def week_start_utc(d: datetime) -> datetime:
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    d = d.astimezone(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    return d - timedelta(days=d.weekday())  # Monday


@router.get("/stats")
async def stats(
    weeks: int = Query(8, ge=1, le=52), user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    """Calls, answered minutes and missed calls per week (Monday start, UTC) per line, oldest week first."""
    first = week_start_utc(now()) - timedelta(weeks=weeks - 1)
    base = int(first.timestamp())
    epoch = func.cast(func.strftime("%s", CallRecord.started_at), Integer)
    bucket = ((epoch - base) / WEEK_S).label("w")  # integer division in SQLite
    secs = func.cast(func.strftime("%s", CallRecord.ended_at), Integer) - func.cast(
        func.strftime("%s", CallRecord.answered_at), Integer
    )
    answered = CallRecord.answered_at.is_not(None) & CallRecord.ended_at.is_not(None)
    q = (
        select(
            CallRecord.profile_id, bucket, func.count().label("calls"),
            func.coalesce(func.sum(func.iif(answered, secs, 0)), 0).label("secs"),
            func.coalesce(func.sum(func.iif(CallRecord.disposition == "missed", 1, 0)), 0).label("missed"),
        )
        .where(CallRecord.owner_id == user.id, CallRecord.started_at >= first)
        .group_by(CallRecord.profile_id, bucket)
    )  # fmt: skip
    mine = await accessible_ids(db, user.id)
    labels = dict((await db.execute(select(SipProfile.id, SipProfile.label).where(SipProfile.id.in_(mine)))).all())
    lines: dict[int | None, dict] = {}
    for pid, w, calls, s, missed in await db.execute(q):
        if w is None or not 0 <= int(w) < weeks:
            continue
        ln = lines.setdefault(
            pid,
            {
                "profile_id": pid, "label": labels.get(pid, "Deleted account"), "calls": [0] * weeks,
                "minutes": [0.0] * weeks, "missed": [0] * weeks,
            },
        )  # fmt: skip
        ln["calls"][int(w)] += calls
        ln["minutes"][int(w)] = round(ln["minutes"][int(w)] + (s or 0) / 60, 1)
        ln["missed"][int(w)] += missed
    week_list = [(first + timedelta(weeks=i)).strftime("%Y-%m-%d") for i in range(weeks)]
    out = sorted(lines.values(), key=lambda x: -sum(x["calls"]))
    return {
        "weeks": week_list,
        "lines": out,
        "totals": {
            "calls": [sum(x["calls"][i] for x in out) for i in range(weeks)],
            "minutes": [round(sum(x["minutes"][i] for x in out), 1) for i in range(weeks)],
            "missed": [sum(x["missed"][i] for x in out) for i in range(weeks)],
        },
    }


# ---- history prefs -----------------------------------------------------------------------------

RETENTION_CHOICES = (0, 30, 90, 180, 365)


class HistoryPrefsIn(BaseModel):
    retention_days: int
    digest: bool


async def _prefs_out(db: AsyncSession, uid: int) -> dict:
    p = await db.get(HistoryPrefs, uid)
    return {"retention_days": p.retention_days if p else 0, "digest": bool(p and p.digest)}


@prefs_router.get("/history-prefs")
async def get_prefs(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    return await _prefs_out(db, user.id)


@prefs_router.put("/history-prefs")
async def put_prefs(body: HistoryPrefsIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    if body.retention_days not in RETENTION_CHOICES:
        raise HTTPException(422, "retention_days must be one of " + ", ".join(map(str, RETENTION_CHOICES)))
    p = await db.get(HistoryPrefs, user.id)
    if p is None:
        p = HistoryPrefs(user_id=user.id)
        db.add(p)
    p.retention_days, p.digest = body.retention_days, body.digest
    await db.commit()
    return await _prefs_out(db, user.id)
