"""Admin Settings API. Admin-only; secrets are never returned; sensitive keys need the admin's password."""

import logging
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from .. import config, settings, totp
from ..asterisk.manager import asterisk
from ..auth import totp_throttle
from ..crypto import ctx_totp, decrypt
from ..database import get_db
from ..deps import current_user, require_admin
from ..models import User
from ..models_ops import UserTotp
from .auth import check_password

log = logging.getLogger("dialdeck.settings")
router = APIRouter(prefix="/api/admin/settings", tags=["settings"])
client_router = APIRouter(prefix="/api/settings", tags=["settings"])


class SettingsIn(BaseModel):
    values: dict[str, Any] = Field(max_length=64)
    password: str | None = Field(default=None, max_length=256)
    totp: str | None = Field(default=None, max_length=16)


class ApplyIn(BaseModel):
    mode: Literal["now", "when_idle"] = "when_idle"


async def _body(extra: dict | None = None) -> dict:
    calls = await asterisk.active_calls() if config.ASTERISK_ENABLED else 0
    return {
        "locked_all": settings.locked_all(),
        "groups": [{"id": i, "label": label} for i, label in settings.GROUPS],
        "items": [settings.describe(k) for k in settings.SPECS],
        "env_only": settings.env_only_items(),
        "pending": settings.pending(),
        "active_calls": calls,
        **(extra or {}),
    }


async def _reauth(admin: User, db: AsyncSession, password: str | None, code: str | None) -> None:
    if not password:
        raise HTTPException(401, "password_required")
    check_password(admin, password)
    row = await db.get(UserTotp, admin.id)
    if row and row.enabled:
        key = str(admin.id)
        if totp_throttle.blocked(key):
            raise HTTPException(429, "Too many wrong codes. Try again in a few minutes.")
        if not code:
            raise HTTPException(401, "totp_required")
        step = totp.verify(decrypt(row.secret_encrypted, ctx_totp(row.user_id)), code, row.last_step)
        if step is None:
            totp_throttle.fail(key)
            raise HTTPException(401, "Wrong code")
        totp_throttle.reset(key)
        row.last_step = step
        await db.commit()


@router.get("")
async def get_settings(_: User = Depends(require_admin)):
    return await _body()


@router.put("")
async def put_settings(body: SettingsIn, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    if settings.locked_all():
        raise HTTPException(409, "Settings are locked by DIALDECK_SETTINGS_LOCKED")
    locked = [k for k in body.values if k in settings.SPECS and settings.env_value(k) is not None]
    if locked:
        return JSONResponse(
            {"detail": "Set by the environment: " + ", ".join(locked), "locked": locked}, status_code=409
        )
    unknown = {k: "Unknown setting" for k in body.values if k not in settings.SPECS}
    if unknown:
        return JSONResponse({"detail": "Invalid settings", "errors": unknown}, status_code=400)
    if any(settings.SPECS[k].sensitive for k in body.values):
        await _reauth(admin, db, body.password, body.totp)
    try:
        result = await settings.put(db, body.values, admin.id)
    except settings.SettingsError as exc:
        return JSONResponse({"detail": "Invalid settings", "errors": exc.errors}, status_code=400)
    except settings.LockedError as exc:
        return JSONResponse({"detail": "Set by the environment", "locked": exc.keys}, status_code=409)
    return await _body({"applied": result["changed"]})


@router.post("/asterisk")
async def apply_asterisk(body: ApplyIn, _: User = Depends(require_admin)):
    """Apply pending media / phone-server settings. Restarts wait for live calls unless mode is "now"."""
    if settings.locked_all():
        raise HTTPException(409, "Settings are locked by DIALDECK_SETTINGS_LOCKED")
    kind = settings.pending()
    if kind == "none":
        return await _body({"result": "nothing_pending"})
    if not config.ASTERISK_ENABLED:
        settings.clear_pending()
        return await _body({"result": "asterisk_disabled"})
    try:
        result = await asterisk.apply_runtime(kind, when_idle=body.mode == "when_idle")
    except Exception as exc:  # noqa: BLE001
        log.error("applying %s failed: %s", kind, exc)
        raise HTTPException(
            502, "The phone server did not accept the change; the previous settings stay active"
        ) from exc
    logging.getLogger("dialdeck.audit").info("phone server %s requested (%s): %s", kind, body.mode, result)
    return await _body({"result": result})


@router.post("/asterisk/cancel")
async def cancel_asterisk_restart(_: User = Depends(require_admin)):
    """Cancel a restart that is waiting for the last call to end."""
    try:
        await asterisk.cancel_restart()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, "Could not cancel the pending restart") from exc
    return await _body({"result": "cancelled"})


@client_router.get("/client")
async def client_settings(_: User = Depends(current_user)):
    """Defaults every signed-in user's browser needs (ringtone picker, ringback region)."""
    return {
        "default_ring_region": settings.get("DEFAULT_RING_REGION"),
        "default_ringtone": settings.get("DEFAULT_RINGTONE"),
    }
