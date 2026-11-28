"""Call screening: block list, anonymous-caller policy, quiet hours (batch C3).

The rules are rendered into each of the user's own `pN-in` dialplan contexts (backend/asterisk/render.py), so every
device and the push wake obey them. Saving schedules a debounced re-render.
"""

import asyncio
import json
import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .. import config, database
from ..asterisk.manager import asterisk
from ..database import get_db
from ..deps import current_user
from ..models import User
from ..models_contacts import Contact
from ..models_screening import MAX_BLOCKED, BlockedNumber, ScreeningPrefs, loads_list
from ..schemas import BlockIn, ScreeningPrefsIn

log = logging.getLogger("dialdeck.screening")
router = APIRouter(prefix="/api/screening", tags=["screening"])

DEBOUNCE_SECONDS = 0.8
_pending: asyncio.Task | None = None


_apply_lock = asyncio.Lock()
_sleeping = False  # True while the pending task is only waiting out the debounce (safe to cancel)


async def _sync_now() -> None:
    from ..profiles import active_confs

    async with _apply_lock:  # applies never overlap
        try:
            async with database.SessionLocal() as db:
                await asterisk.apply_profiles(await active_confs(db))
        except Exception:  # noqa: BLE001
            log.exception("could not apply call screening to Asterisk")


async def _debounced() -> None:
    global _sleeping
    _sleeping = True
    await asyncio.sleep(DEBOUNCE_SECONDS)
    _sleeping = False
    # Once applying, a newer request must not cancel us mid-AMI; shield keeps the apply running regardless.
    await asyncio.shield(asyncio.ensure_future(_sync_now()))


def schedule_sync() -> None:
    """Re-render the dialplan soon (debounced). Also call it after contact/favorite changes: bypass numbers come
    from them. No-op when Asterisk is disabled."""
    global _pending
    if not config.ASTERISK_ENABLED:
        return
    if _pending and not _pending.done() and _sleeping:
        _pending.cancel()
    _pending = asyncio.create_task(_debounced())


def _prefs_out(p: ScreeningPrefs | None) -> dict:
    if p is None:
        return {
            "anonymous": "allow", "quiet_enabled": False, "quiet": [], "timezone": "", "bypass_favorites": True,
            "bypass_contacts": [],
        }  # fmt: skip
    return {
        "anonymous": p.anonymous, "quiet_enabled": p.quiet_enabled, "quiet": loads_list(p.quiet_json),
        "timezone": p.timezone, "bypass_favorites": p.bypass_favorites,
        "bypass_contacts": [i for i in loads_list(p.bypass_contacts_json) if isinstance(i, int)],
    }  # fmt: skip


def _blocked_out(b: BlockedNumber) -> dict:
    return {"id": b.id, "number": b.digits, "label": b.label, "created_at": int(b.created_at.timestamp() * 1000)}


@router.get("")
async def get_screening(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    rows = await db.scalars(select(BlockedNumber).where(BlockedNumber.owner_id == user.id).order_by(BlockedNumber.id))
    return {"blocked": [_blocked_out(b) for b in rows], "prefs": _prefs_out(await db.get(ScreeningPrefs, user.id))}


@router.post("/blocked", status_code=201)
async def block_number(body: BlockIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    existing = await db.scalar(
        select(BlockedNumber).where(BlockedNumber.owner_id == user.id, BlockedNumber.digits == body.number)
    )
    if existing:  # blocking twice is fine: keep the row, refresh the label
        if body.label:
            existing.label = body.label
            await db.commit()
        return _blocked_out(existing)
    if (await db.scalar(select(func.count()).where(BlockedNumber.owner_id == user.id)) or 0) >= MAX_BLOCKED:
        raise HTTPException(400, f"Up to {MAX_BLOCKED} blocked numbers")
    row = BlockedNumber(owner_id=user.id, digits=body.number, label=body.label)
    db.add(row)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "Already blocked") from None
    schedule_sync()
    return _blocked_out(row)


@router.delete("/blocked/{bid}", status_code=204)
async def unblock(bid: int, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    row = await db.get(BlockedNumber, bid)
    if not row or row.owner_id != user.id:
        raise HTTPException(404, "Blocked number not found")
    await db.delete(row)
    await db.commit()
    schedule_sync()


@router.put("/prefs")
async def put_prefs(body: ScreeningPrefsIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    ids = sorted(set(body.bypass_contacts))
    if ids:
        owned = set(await db.scalars(select(Contact.id).where(Contact.owner_id == user.id, Contact.id.in_(ids))))
        if owned != set(ids):
            raise HTTPException(400, "Unknown contact")
    row = await db.get(ScreeningPrefs, user.id)
    if row is None:
        row = ScreeningPrefs(user_id=user.id)
        db.add(row)
    row.anonymous = body.anonymous
    row.quiet_enabled = body.quiet_enabled
    row.quiet_json = json.dumps([w.model_dump() for w in body.quiet])
    row.timezone = body.timezone
    row.bypass_favorites = body.bypass_favorites
    row.bypass_contacts_json = json.dumps(ids)
    await db.commit()
    schedule_sync()
    return _prefs_out(row)
