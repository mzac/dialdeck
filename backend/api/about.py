"""Settings > About / Help data (batch S1): build info, the optional support contact, the shipped component list and an
admin-only server panel."""

import os
import time

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from .. import config, support, updatecheck
from ..asterisk.manager import asterisk
from ..database import get_db
from ..deps import current_user, require_admin
from ..migrations import latest
from ..models import User

router = APIRouter(prefix="/api/about", tags=["about"])

_STARTED = time.time()


def components_file():
    """Generated at image build time by tools/licenses.py. Next to static/, never in it (static/ is public)."""
    return config.STATIC_DIR.parent / "licenses.json"


@router.get("/build")
async def build(_: User = Depends(current_user)):
    return {
        "version": config.VERSION,
        "commit": os.getenv("DIALDECK_COMMIT", "") or None,
        "image_tag": os.getenv("DIALDECK_IMAGE_TAG", "") or None,
    }


@router.get("/support")
async def support_contact(_: User = Depends(current_user)):
    ext = support.cfg("SUPPORT_EXTENSION")
    return {"contact": support.cfg("SUPPORT_CONTACT"), "extension": ext or None}


@router.get("/components")
async def components(_: User = Depends(current_user)):
    f = components_file()
    if not f.is_file():
        raise HTTPException(404, "The component list is generated when the image is built")
    return FileResponse(f, media_type="application/json", filename="dialdeck-components.json")


async def _asterisk_version() -> str | None:
    if not config.ASTERISK_ENABLED:
        return None
    try:
        out = (await asterisk.cli("core show version", timeout=3)).strip()
    except Exception:
        return None
    return out.splitlines()[0][:200] if out else None


@router.get("/server")
async def server(_: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    stored = (await db.execute(text("SELECT version FROM schema_version WHERE id = 1"))).scalar()
    return {
        "uptime_seconds": int(time.time() - _STARTED),
        "asterisk": await _asterisk_version(),
        "migrations": {"applied": stored or 0, "latest": latest()},
    }


@router.get("/update")
async def update_status(_: User = Depends(require_admin)):
    """Admin only. {enabled, current, latest, url, checked_at, available}. With UPDATE_CHECK off (the default) this makes
    no outbound request; with it on, at most one per 24 h (backend/updatecheck.py)."""
    return await updatecheck.status()
