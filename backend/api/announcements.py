"""Announcements (#193): admins post a short plain-text banner; everyone sees the ones that are active."""

from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, field_validator
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_db
from ..deps import current_user, require_admin
from ..models import User, now
from ..models_admin import Announcement

router = APIRouter(tags=["announcements"])
MAX_LISTED = 200


def _utc(v: datetime | None) -> datetime | None:
    if v is None:
        return None
    return (v.replace(tzinfo=timezone.utc) if v.tzinfo is None else v).astimezone(timezone.utc)


class AnnouncementIn(BaseModel):
    text: str
    level: Literal["info", "warn"] = "info"
    starts_at: datetime | None = None
    ends_at: datetime | None = None

    @field_validator("text")
    @classmethod
    def _text(cls, v: str) -> str:
        v = " ".join(v.split())  # collapses newlines and tabs too
        if not v or len(v) > 200:
            raise ValueError("1-200 characters")
        if any(ord(c) < 32 or ord(c) == 127 for c in v):
            raise ValueError("control characters are not allowed")
        return v


def _out(a: Announcement) -> dict:
    def iso(d: datetime | None) -> str | None:
        return _utc(d).isoformat() if d else None

    return {"id": a.id, "text": a.text, "level": a.level, "starts_at": iso(a.starts_at), "ends_at": iso(a.ends_at)}


def _apply(a: Announcement, body: AnnouncementIn) -> None:
    s, e = _utc(body.starts_at), _utc(body.ends_at)
    if s and e and e <= s:
        raise HTTPException(400, "The end must be after the start")
    a.text, a.level, a.starts_at, a.ends_at = body.text, body.level, s, e


@router.get("/api/announcements/active")
async def active(_: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    n = now()
    q = (
        select(Announcement)
        .where(or_(Announcement.starts_at.is_(None), Announcement.starts_at <= n))
        .where(or_(Announcement.ends_at.is_(None), Announcement.ends_at > n))
        .order_by(Announcement.id.desc())
        .limit(10)
    )
    return [_out(a) for a in await db.scalars(q)]


@router.get("/api/admin/announcements")
async def list_all(_: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    rows = await db.scalars(select(Announcement).order_by(Announcement.id.desc()).limit(MAX_LISTED))
    return [_out(a) for a in rows]


@router.post("/api/admin/announcements", status_code=201)
async def create(body: AnnouncementIn, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    a = Announcement(created_by=admin.id)
    _apply(a, body)
    db.add(a)
    await db.commit()
    return _out(a)


@router.put("/api/admin/announcements/{aid}")
async def update(aid: int, body: AnnouncementIn, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    a = await db.get(Announcement, aid)
    if not a:
        raise HTTPException(404, "Not found")
    _apply(a, body)
    await db.commit()
    return _out(a)


@router.delete("/api/admin/announcements/{aid}", status_code=204)
async def delete(aid: int, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    a = await db.get(Announcement, aid)
    if not a:
        raise HTTPException(404, "Not found")
    await db.delete(a)
    await db.commit()
