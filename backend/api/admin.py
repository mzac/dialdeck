import asyncio
import os
import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from .. import backup, database
from ..deps import require_admin
from ..models import User

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/backup")
async def download_backup(_: User = Depends(require_admin)):
    """Download a backup archive. It contains the encryption key, i.e. every saved SIP password: treat it as a secret."""
    fd, tmp = tempfile.mkstemp(prefix="dialdeck-backup-", suffix=".tar.gz")
    os.close(fd)
    db_file = Path(database.engine.url.database)
    try:
        await asyncio.to_thread(backup.create_backup, tmp, db_file)
    except Exception:
        Path(tmp).unlink(missing_ok=True)
        raise
    return FileResponse(
        tmp,
        media_type="application/gzip",
        filename=backup.backup_filename(),
        headers={"Cache-Control": "no-store"},
        background=BackgroundTask(lambda: Path(tmp).unlink(missing_ok=True)),
    )
