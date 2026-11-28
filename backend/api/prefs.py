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


class PrefsIn(BaseModel):
    ringtone: str = ""
    ring_region: str = ""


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
    p = await db.get(UserPrefs, user.id)
    return PrefsIn(ringtone=p.ringtone if p else "", ring_region=p.ring_region if p else "")


@router.put("/prefs", response_model=PrefsIn)
async def put_prefs(body: PrefsIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    if body.ring_region not in REGIONS:
        raise HTTPException(422, "Unknown ring region")
    if not await check_ringtone(body.ringtone, user, db):
        raise HTTPException(422, "Unknown ringtone")
    p = await db.get(UserPrefs, user.id)
    if not p:
        p = UserPrefs(user_id=user.id)
        db.add(p)
    p.ringtone, p.ring_region = body.ringtone, body.ring_region
    await db.commit()
    return PrefsIn(ringtone=p.ringtone, ring_region=p.ring_region)
