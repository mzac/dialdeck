import asyncio
import os
import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.background import BackgroundTask

from .. import backup, config, database
from ..auth import revoke_sessions, totp_throttle
from .passkeys import delete_user_passkeys
from ..database import get_db
from ..deps import require_admin
from ..models import User
from ..models_ops import UserTotp
from ..profiles import rotate_web_passwords
from .auth import reauth

router = APIRouter(prefix="/api/admin", tags=["admin"])
users_router = APIRouter(prefix="/api/users", tags=["users"])

DISABLED = (
    "HTTP backup download is disabled because the archive contains the master secret. Use the CLI: "
    "docker exec dialdeck python -m backend.cli backup --passphrase ... (see docs/security.md), "
    "or set ADMIN_BACKUP_HTTP=true."
)


class BackupIn(BaseModel):
    password: str = Field(max_length=256)
    totp: str | None = Field(default=None, max_length=16)
    passphrase: str = Field(min_length=12, max_length=256)


@router.get("/backup")
async def backup_get():
    raise HTTPException(404, DISABLED if not config.ADMIN_BACKUP_HTTP else "Use POST /api/admin/backup")


@router.post("/backup")
async def download_backup(
    body: BackupIn, request: Request, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    """Encrypted backup download. Off by default; needs the admin's password (and TOTP code if enabled)."""
    if not config.ADMIN_BACKUP_HTTP:
        raise HTTPException(404, DISABLED)
    await reauth(admin, db, body.password, body.totp, request)
    fd, enc = tempfile.mkstemp(prefix="dialdeck-backup-", suffix=".tar.gz.enc")
    os.close(fd)
    db_file = Path(database.engine.url.database)
    try:
        await asyncio.to_thread(backup.create_backup, enc, db_file, body.passphrase)
    except Exception:
        Path(enc).unlink(missing_ok=True)
        raise
    return FileResponse(
        enc,
        media_type="application/octet-stream",
        filename=backup.backup_filename(encrypted=True),
        headers={"Cache-Control": "no-store"},
        background=BackgroundTask(lambda: Path(enc).unlink(missing_ok=True)),
    )


class ResetTotpIn(BaseModel):
    admin_password: str | None = Field(default=None, max_length=256)
    admin_totp: str | None = Field(default=None, max_length=16)


@users_router.post("/{user_id}/totp/reset")
async def reset_user_totp(
    user_id: int,
    request: Request,
    body: ResetTotpIn | None = None,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Admin: remove another user's two-step sign-in (lost authenticator) and sign out their sessions. Needs the
    admin's own password (and code); your own second factor is switched off under Settings, with its code."""
    if user_id == admin.id:
        raise HTTPException(400, "Turn off your own two-step sign-in in Settings")
    await reauth(admin, db, body.admin_password if body else None, body.admin_totp if body else None, request)
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(404, "User not found")
    row = await db.get(UserTotp, user_id)
    if row:
        await db.delete(row)
    await delete_user_passkeys(db, user_id)  # a passkey skips the second factor: a lost device must not keep one
    user.token_version += 1
    await revoke_sessions(db, user_id)
    await db.commit()
    totp_throttle.reset(str(user_id))
    await rotate_web_passwords(db, user_id)
    return {"enabled": False}
