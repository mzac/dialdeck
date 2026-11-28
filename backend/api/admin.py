import asyncio
import os
import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.background import BackgroundTask

from .. import backup, config, database, totp
from ..auth import totp_throttle
from ..crypto import ctx_totp, decrypt
from ..database import get_db
from ..deps import require_admin
from ..models import User
from ..models_ops import UserTotp
from .auth import check_password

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
async def download_backup(body: BackupIn, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    """Encrypted backup download. Off by default; needs the admin's password (and TOTP code if enabled)."""
    if not config.ADMIN_BACKUP_HTTP:
        raise HTTPException(404, DISABLED)
    check_password(admin, body.password)
    row = await db.get(UserTotp, admin.id)
    if row and row.enabled:
        key = str(admin.id)
        if totp_throttle.blocked(key):
            raise HTTPException(429, "Too many wrong codes. Try again in a few minutes.")
        if not body.totp:
            raise HTTPException(401, "totp_required")
        step = totp.verify(decrypt(row.secret_encrypted, ctx_totp(row.user_id)), body.totp, row.last_step)
        if step is None:
            totp_throttle.fail(key)
            raise HTTPException(401, "Wrong code")
        totp_throttle.reset(key)
        row.last_step = step
        await db.commit()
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


@users_router.post("/{user_id}/totp/reset")
async def reset_user_totp(user_id: int, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    """Admin: remove a user's two-step sign-in (lost authenticator) and sign out their sessions."""
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(404, "User not found")
    row = await db.get(UserTotp, user_id)
    if row:
        await db.delete(row)
    user.token_version += 1
    await db.commit()
    totp_throttle.reset(str(user_id))
    return {"enabled": False}
