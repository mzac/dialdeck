"""Per-user preferences synced across devices."""

import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_db
from ..deps import current_user
from ..models import User
from ..models_prefs import UserPrefs, UserRingtone
from .ringtones import builtin_ids

router = APIRouter(prefix="/api/me", tags=["prefs"])
REGIONS = {"", "na", "uk", "eu", "au", "jp"}
# UI languages the frontend can load. "" means "follow the browser". en-XA is the pseudo-RTL test locale.
LANGUAGES = {"", "en", "fr", "es", "de", "pt-BR", "ar", "en-XA"}
HOUR_CYCLES = {"", "h12", "h23"}


class PrefsIn(BaseModel):
    # Every field is optional on PUT: None leaves the stored value alone, so each settings screen sends only its own.
    ringtone: str | None = None
    ring_region: str | None = None
    language: str | None = None
    hour_cycle: str | None = None
    week_start: int | None = None


def _out(p: UserPrefs | None) -> PrefsIn:
    return PrefsIn(
        ringtone=p.ringtone if p else "",
        ring_region=p.ring_region if p else "",
        language=p.language if p else "",
        hour_cycle=p.hour_cycle if p else "",
        week_start=p.week_start if p else -1,
    )


async def check_ringtone(value: str, user: User, db: AsyncSession) -> bool:
    """True when `value` is '' or names a built-in tone or one of the user's own custom tones.

    Reusable by later batches (per-contact ringtones)."""
    if value == "":
        return True
    m = re.fullmatch(r"(builtin|custom):([A-Za-z0-9_-]{1,64})", value)
    if not m:
        return False
    if m[1] == "builtin":
        return m[2] in builtin_ids()
    if not m[2].isdigit():
        return False
    r = await db.get(UserRingtone, int(m[2]))
    return bool(r and r.owner_id == user.id)


@router.get("/prefs", response_model=PrefsIn)
async def get_prefs(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    return _out(await db.get(UserPrefs, user.id))


@router.put("/prefs", response_model=PrefsIn)
async def put_prefs(body: PrefsIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    if body.ring_region is not None and body.ring_region not in REGIONS:
        raise HTTPException(422, "Unknown ring region")
    if body.ringtone is not None and not await check_ringtone(body.ringtone, user, db):
        raise HTTPException(422, "Unknown ringtone")
    if body.language is not None and body.language not in LANGUAGES:
        raise HTTPException(422, "Unknown language")
    if body.hour_cycle is not None and body.hour_cycle not in HOUR_CYCLES:
        raise HTTPException(422, "Unknown hour cycle")
    if body.week_start is not None and not -1 <= body.week_start <= 6:
        raise HTTPException(422, "Unknown first day of week")
    p = await db.get(UserPrefs, user.id)
    if not p:
        p = UserPrefs(user_id=user.id)
        db.add(p)
    if body.ringtone is not None:
        p.ringtone = body.ringtone
    if body.ring_region is not None:
        p.ring_region = body.ring_region
    if body.language is not None:
        p.language = body.language
    if body.hour_cycle is not None:
        p.hour_cycle = body.hour_cycle
    if body.week_start is not None:
        p.week_start = body.week_start
    await db.commit()
    return _out(p)
