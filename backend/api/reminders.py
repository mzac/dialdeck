"""Call-back reminders (#40): created from the incoming-call screen, delivered as a Web Push when due.

Users only see their own reminders (other ids give 404). At most MAX_PENDING unsent reminders per user.
"""

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import database, push
from ..database import get_db
from ..deps import current_user
from ..models import User
from ..models_reminders import MAX_PENDING, Reminder

log = logging.getLogger("dialdeck.reminders")
router = APIRouter(prefix="/api/reminders", tags=["reminders"])

LOOP_SECONDS = 30


class ReminderIn(BaseModel):
    number: str = Field(max_length=32)
    name: str = Field("", max_length=64)
    minutes: int = Field(30, ge=1, le=1440)

    @field_validator("number")
    @classmethod
    def _number(cls, v: str) -> str:
        v = v.strip()
        if not v or any(c not in "0123456789+*#" for c in v):
            raise ValueError("number may only contain digits and + * #")
        return v

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        return "".join(c for c in v if c.isprintable()).strip()


def _ms(d: datetime) -> int:
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return int(d.timestamp() * 1000)


def _out(r: Reminder) -> dict:
    return {"id": r.id, "number": r.number, "name": r.name, "due_at": _ms(r.due_at)}


@router.get("")
async def list_reminders(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    rows = await db.scalars(
        select(Reminder).where(Reminder.owner_id == user.id, Reminder.sent_at.is_(None)).order_by(Reminder.due_at)
    )
    return [_out(r) for r in rows]


@router.post("", status_code=201)
async def create_reminder(body: ReminderIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    pending = await db.scalar(
        select(func.count()).select_from(Reminder).where(Reminder.owner_id == user.id, Reminder.sent_at.is_(None))
    )
    if (pending or 0) >= MAX_PENDING:
        raise HTTPException(409, f"At most {MAX_PENDING} reminders can be pending")
    r = Reminder(
        owner_id=user.id,
        number=body.number,
        name=body.name,
        due_at=datetime.now(timezone.utc) + timedelta(minutes=body.minutes),
    )
    db.add(r)
    await db.commit()
    return _out(r)


@router.delete("/{rid}", status_code=204)
async def delete_reminder(rid: int, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    r = await db.scalar(select(Reminder).where(Reminder.id == rid, Reminder.owner_id == user.id))
    if r is None:
        raise HTTPException(404, "Reminder not found")
    await db.delete(r)
    await db.commit()


async def send_due(now: datetime | None = None) -> int:
    """Send every due, unsent reminder once. Marked sent before delivery so a crash never re-sends. Returns the count."""
    now = now or datetime.now(timezone.utc)
    async with database.SessionLocal() as db:
        rows = (await db.scalars(select(Reminder).where(Reminder.sent_at.is_(None), Reminder.due_at <= now))).all()
        due = [(r.owner_id, r.number, r.name) for r in rows]
        for r in rows:
            r.sent_at = now
        await db.commit()
    for owner_id, number, name in due:
        try:
            await push.send_to_user(
                owner_id,
                {
                    "type": "reminder",
                    "title": f"Call back {name or number}",
                    "body": number if name else "",
                    "url": f"?dial={quote(number, safe='')}",
                },
                ttl=3600,
            )
        except Exception:  # noqa: BLE001
            log.exception("could not send a reminder")
    return len(due)


async def reminder_loop() -> None:
    """Started from the lifespan; cancelled on shutdown."""
    while True:
        try:
            await send_due()
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            log.exception("reminder loop")
        await asyncio.sleep(LOOP_SECONDS)
