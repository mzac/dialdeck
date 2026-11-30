"""User modes (M3): normal | simple | kiosk | guest.

- Admins set any mode (`PUT /api/admin/users/{id}/mode`). kiosk and guest are enforced by `deps.current_user_any`
  (modes.py): non-GET requests are refused except a short allowlist, so a kiosk or guest cannot change profiles,
  contacts or settings even with a hand-made request. Guests need an expiry and are disabled when it passes.
- Users switch themselves between normal and simple (`PUT /api/me/mode`) unless an admin set their mode.
- Admins can't be put in kiosk/guest (it would lock the only people who can undo it).
"""

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_db
from ..deps import current_user, require_admin
from ..models import User
from ..models_modes import MODES, AppLockPin, UserMode
from ..modes import MAX_GUEST_DAYS, aware, now

router = APIRouter(tags=["modes"])


class ModeIn(BaseModel):
    mode: str
    expires_at: datetime | None = None  # guests only (required there)


class SelfModeIn(BaseModel):
    mode: str


def mode_out(row: UserMode | None, has_pin: bool = False) -> dict:
    mode = row.mode if row else "normal"
    return {
        "mode": mode,
        "locked": bool(row and (row.set_by_admin or mode in ("kiosk", "guest"))),
        "expires_at": aware(row.expires_at).isoformat() if row and row.expires_at else None,  # UTC, with offset
        "applock_set": has_pin,
    }


@router.get("/api/me/mode")
async def my_mode(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    return mode_out(await db.get(UserMode, user.id), await db.get(AppLockPin, user.id) is not None)


@router.put("/api/me/mode")
async def set_my_mode(body: SelfModeIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """normal <-> simple, unless an admin set the mode (then 403: no self-escalation out of simple/kiosk/guest)."""
    if body.mode not in ("normal", "simple"):
        raise HTTPException(403, "An admin sets that mode")
    row = await db.get(UserMode, user.id)
    if row and (row.set_by_admin or row.mode in ("kiosk", "guest")):
        raise HTTPException(403, "An admin set your mode")
    if row:
        row.mode = body.mode
    else:
        db.add(UserMode(user_id=user.id, mode=body.mode, set_by_admin=False))
    await db.commit()
    return mode_out(await db.get(UserMode, user.id), await db.get(AppLockPin, user.id) is not None)


@router.get("/api/admin/users/modes")
async def list_modes(_: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    rows = (await db.scalars(select(UserMode))).all()
    return {r.user_id: mode_out(r) for r in rows}


@router.get("/api/admin/users/{user_id}/mode")
async def get_mode(user_id: int, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    if not await db.get(User, user_id):
        raise HTTPException(404, "User not found")
    return mode_out(await db.get(UserMode, user_id))


@router.put("/api/admin/users/{user_id}/mode")
async def set_mode(
    user_id: int, body: ModeIn, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(404, "User not found")
    if body.mode not in MODES:
        raise HTTPException(422, "Unknown mode")
    if body.mode in ("kiosk", "guest") and (user.role == "admin" or user.id == admin.id):
        raise HTTPException(400, "An admin account can't be a kiosk or a guest")
    expires = None
    if body.mode == "guest":
        if body.expires_at is None:
            raise HTTPException(422, "A guest needs an expiry")
        expires = aware(body.expires_at).astimezone(timezone.utc)  # naive input is taken as UTC
        if expires <= now():
            raise HTTPException(422, "The expiry is in the past")
        if expires > now() + timedelta(days=MAX_GUEST_DAYS):
            raise HTTPException(422, f"A guest can last at most {MAX_GUEST_DAYS} days")
    row = await db.get(UserMode, user_id)
    if not row:
        row = UserMode(user_id=user_id)
        db.add(row)
    row.mode = body.mode
    row.expires_at = expires
    row.cleaned = False  # a new guest period needs a new clean-up when it ends
    row.set_by_admin = body.mode != "normal"  # back to normal hands control to the user again
    await db.commit()
    return mode_out(row)
