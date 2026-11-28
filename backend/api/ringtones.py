"""Custom ringtone uploads: raw-body POST, owner-only serving, files under DATA_DIR/ringtones/<user_id>/."""

import asyncio
import json
from collections import defaultdict
import logging
import os
import re
import shutil
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import config, database
from ..database import get_db
from ..deps import current_user
from ..models import User
from ..models_prefs import UserPrefs, UserRingtone

log = logging.getLogger("dialdeck.ringtones")
router = APIRouter(prefix="/api/ringtones", tags=["ringtones"])
MAX_BYTES = 2 * 1024 * 1024
MAX_PER_USER = 5

# declared Content-Type -> detected kind
DECLARED = {
    "audio/mpeg": "mp3",
    "audio/mp3": "mp3",
    "audio/mp4": "m4a",
    "audio/x-m4a": "m4a",
    "audio/m4a": "m4a",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/wave": "wav",
    "audio/ogg": "ogg",
}
KIND_MIME = {"mp3": "audio/mpeg", "m4a": "audio/mp4", "wav": "audio/wav", "ogg": "audio/ogg"}


def sniff(head: bytes) -> str | None:
    """Audio kind from the first bytes, or None."""
    if head[:3] == b"ID3" or (len(head) >= 2 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0):
        return "mp3"
    if head[4:8] == b"ftyp":
        return "m4a"
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "wav"
    if head[:4] == b"OggS":
        return "ogg"
    return None


def root() -> Path:
    return config.DATA_DIR / "ringtones"


def user_dir(user_id: int) -> Path:
    return root() / str(int(user_id))


def builtin_ids() -> set[str]:
    for base in (config.STATIC_DIR, Path(__file__).resolve().parents[2] / "frontend" / "public"):
        p = base / "ringtones" / "index.json"
        try:
            return {str(t["id"]) for t in json.loads(p.read_text())}
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return set()


class RingtoneOut(BaseModel):
    id: int
    label: str
    mime: str
    size: int


def _out(r: UserRingtone) -> RingtoneOut:
    return RingtoneOut(id=r.id, label=r.label, mime=r.mime, size=r.size)


def clean_label(raw: str) -> str:
    s = re.sub(r"[\x00-\x1f\x7f<>\"'\\/]", "", raw or "")
    s = re.sub(r"\.(mp3|m4a|ogg|wav|mp4)$", "", s.strip(), flags=re.I).strip()
    return s.strip(" .")[:64] or "Custom ringtone"


async def _own(rid: int, user: User, db: AsyncSession) -> UserRingtone:
    r = await db.get(UserRingtone, rid)
    if not r or r.owner_id != user.id:
        raise HTTPException(404, "Ringtone not found")
    return r


_caps: defaultdict[int, asyncio.Lock] = defaultdict(asyncio.Lock)


async def _check_cap(db: AsyncSession, user_id: int) -> None:
    count = await db.scalar(select(func.count()).select_from(UserRingtone).where(UserRingtone.owner_id == user_id))
    if (count or 0) >= MAX_PER_USER:
        raise HTTPException(409, f"At most {MAX_PER_USER} custom ringtones. Delete one first")


@router.get("", response_model=list[RingtoneOut])
async def list_ringtones(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    rows = await db.scalars(select(UserRingtone).where(UserRingtone.owner_id == user.id).order_by(UserRingtone.id))
    return [_out(r) for r in rows]


@router.post("", response_model=RingtoneOut, status_code=201)
async def upload(
    request: Request, label: str = "", user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    declared = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
    kind = DECLARED.get(declared)
    if not kind:
        raise HTTPException(415, "Use an MP3, M4A, WAV or OGG file")
    await _check_cap(db, user.id)
    try:
        declared_len = int(request.headers.get("content-length", "0"))
    except ValueError:
        declared_len = 0
    if declared_len > MAX_BYTES:
        raise HTTPException(413, "File is too large (2 MB max)")
    buf = bytearray()
    async for chunk in request.stream():
        buf += chunk
        if len(buf) > MAX_BYTES:
            raise HTTPException(413, "File is too large (2 MB max)")
    if not buf:
        raise HTTPException(400, "Empty file")
    if sniff(bytes(buf[:16])) != kind:
        raise HTTPException(400, "The file isn't really that type of audio")
    stored = f"{uuid.uuid4().hex}.{kind}"
    d = user_dir(user.id)
    async with _caps[user.id]:  # the cap is re-checked under a per-user lock: parallel uploads can't exceed it
        await _check_cap(db, user.id)
        d.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd = os.open(d / stored, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(buf)
        row = UserRingtone(
            owner_id=user.id, label=clean_label(label), stored_name=stored, mime=KIND_MIME[kind], size=len(buf)
        )
        db.add(row)
        try:
            await db.commit()
        except BaseException:
            (d / stored).unlink(missing_ok=True)
            raise
        await db.refresh(row)
    return _out(row)


@router.get("/{rid}/file")
async def file(rid: int, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    r = await _own(rid, user, db)
    path = user_dir(user.id) / Path(r.stored_name).name
    if not path.is_file():
        raise HTTPException(404, "Ringtone not found")
    return FileResponse(
        path,
        media_type=r.mime,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": "inline",
            "Cache-Control": "private, max-age=86400",
        },
    )


@router.delete("/{rid}", status_code=204)
async def delete(rid: int, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    r = await _own(rid, user, db)
    (user_dir(user.id) / Path(r.stored_name).name).unlink(missing_ok=True)
    prefs = await db.get(UserPrefs, user.id)
    if prefs and prefs.ringtone == f"custom:{r.id}":
        prefs.ringtone = ""
    await db.delete(r)
    await db.commit()


async def sweep_orphans() -> int:
    """Remove ringtone dirs of users that no longer exist (call from the lifespan). Returns dirs removed."""
    if not root().is_dir():
        return 0
    async with database.SessionLocal() as db:
        ids = {str(i) for i in await db.scalars(select(User.id))}
    removed = 0
    for d in root().iterdir():
        if d.is_dir() and d.name not in ids:
            shutil.rmtree(d, ignore_errors=True)
            removed += 1
    return removed
