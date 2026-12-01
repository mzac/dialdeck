"""Call-me-back notes (#103): a short text from one user to another, only to someone listed in the directory."""

import logging
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import push
from ..database import get_db
from ..deps import current_user
from ..models import User, now
from ..models_admin import CallbackNote
from ..modes import aware
from ..models_directory import DirectoryListing

log = logging.getLogger("dialdeck.notes")
router = APIRouter(prefix="/api/notes", tags=["notes"])
PER_DAY = 20
MAX_KEPT = 100  # per recipient: the oldest are dropped


class NoteIn(BaseModel):
    extension: str = Field(min_length=1, max_length=32)  # the directory shows extensions, never user ids
    text: str

    @field_validator("text")
    @classmethod
    def _text(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v or len(v) > 280:
            raise ValueError("1-280 characters")
        if any(ord(c) < 32 or ord(c) == 127 for c in v):
            raise ValueError("control characters are not allowed")
        return v


def _sender_name(u: User) -> str:
    return u.display_name.strip() or u.username


async def _inbox(db: AsyncSession, uid: int) -> list[dict]:
    rows = (
        await db.execute(
            select(CallbackNote, User)
            .join(User, User.id == CallbackNote.from_user)
            .where(CallbackNote.to_user == uid)
            .order_by(CallbackNote.id.desc())
            .limit(MAX_KEPT)
        )
    ).all()
    return [
        {
            "id": n.id,
            "from": _sender_name(u),
            "text": n.text,
            "created_at": aware(n.created_at).isoformat(),
            "read": n.read_at is not None,
        }
        for n, u in rows
    ]


@router.get("")
async def inbox(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    rows = await _inbox(db, user.id)
    return {"notes": rows, "unread": sum(1 for r in rows if not r["read"])}


@router.post("", status_code=201)
async def send(body: NoteIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    ext = body.extension.strip()
    q = (
        select(DirectoryListing.user_id)
        .join(User, User.id == DirectoryListing.user_id)
        .where(DirectoryListing.listed.is_(True), DirectoryListing.extension == ext, User.is_disabled.is_(False))
        .where(DirectoryListing.user_id != user.id)
    )
    ids = (await db.scalars(q)).all()
    if len(ids) != 1:  # unknown, unlisted, or ambiguous: the same answer
        raise HTTPException(404, "That person is not in the directory")
    # The limit is a soft cap: two simultaneous requests from one sender could each pass the count (at most a few extra notes).
    recent = await db.scalar(
        select(func.count()).where(
            CallbackNote.from_user == user.id, CallbackNote.created_at > now() - timedelta(days=1)
        )
    )
    if (recent or 0) >= PER_DAY:
        raise HTTPException(429, f"At most {PER_DAY} notes a day")
    note = CallbackNote(from_user=user.id, to_user=ids[0], text=body.text)
    db.add(note)
    await db.flush()
    old = (
        await db.scalars(
            select(CallbackNote.id)
            .where(CallbackNote.to_user == ids[0])
            .order_by(CallbackNote.id.desc())
            .offset(MAX_KEPT)
        )
    ).all()
    for oid in old:
        await db.delete(await db.get(CallbackNote, oid))
    await db.commit()
    try:
        await push.send_to_user(
            ids[0],
            {
                "type": "note",
                "title": f"Note from {_sender_name(user)}",
                "tk": "push.note.title",
                "tp": {"name": _sender_name(user)},
                "body": body.text[:140],
                "from": _sender_name(user),
            },
            ttl=3600,
        )
    except Exception:  # noqa: BLE001  a note is saved even if the push fails
        log.exception("note push failed")
    return {"id": note.id}


@router.post("/read-all", status_code=204)
async def read_all(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    for n in await db.scalars(
        select(CallbackNote).where(CallbackNote.to_user == user.id, CallbackNote.read_at.is_(None))
    ):
        n.read_at = now()
    await db.commit()


async def _mine(db: AsyncSession, user: User, nid: int) -> CallbackNote:
    n = await db.get(CallbackNote, nid)
    if not n or n.to_user != user.id:
        raise HTTPException(404, "Not found")
    return n


@router.post("/{nid}/read", status_code=204)
async def mark_read(nid: int, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    n = await _mine(db, user, nid)
    n.read_at = n.read_at or now()
    await db.commit()


@router.delete("/{nid}", status_code=204)
async def delete(nid: int, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    await db.delete(await _mine(db, user, nid))
    await db.commit()
