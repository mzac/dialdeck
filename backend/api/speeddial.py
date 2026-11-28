"""Speed dial slots 2..9 (I1, #28). Per user; other users' slots do not exist (404)."""

import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_db
from ..deps import current_user
from ..models import User
from ..models_speeddial import SpeedDial

router = APIRouter(prefix="/api/speed-dials", tags=["speed-dials"])
DIGITS = range(2, 10)


class SpeedDialIn(BaseModel):
    label: str = Field(default="", max_length=64)
    number: str = Field(min_length=1, max_length=64)

    @field_validator("label")
    @classmethod
    def _label(cls, v: str) -> str:
        v = v.strip()
        if any(ord(c) < 32 for c in v):
            raise ValueError("no control characters")
        return v

    @field_validator("number")
    @classmethod
    def _number(cls, v: str) -> str:
        v = v.strip()
        v = re.sub(r"\s", "", v) if "@" in v else re.sub(r"[\s().\-]", "", v)  # user@host keeps its dots
        # the same charset the dialer allows, including user@domain (the pN-out FILTER keeps it)
        if not re.fullmatch(r"[0-9A-Za-z+*#@._-]{1,64}", v):
            raise ValueError("digits, letters, + * # @ only")
        return v


class SpeedDialOut(SpeedDialIn):
    digit: int


def _out(s: SpeedDial) -> SpeedDialOut:
    return SpeedDialOut(digit=s.digit, label=s.label, number=s.number)


def _check_digit(digit: int) -> None:
    if digit not in DIGITS:
        raise HTTPException(404, "Speed dial slot not found")  # slots are 2..9


async def _row(digit: int, user: User, db: AsyncSession) -> SpeedDial | None:
    return await db.scalar(select(SpeedDial).where(SpeedDial.owner_id == user.id, SpeedDial.digit == digit))


@router.get("", response_model=list[SpeedDialOut])
async def list_slots(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    rows = await db.scalars(select(SpeedDial).where(SpeedDial.owner_id == user.id).order_by(SpeedDial.digit))
    return [_out(s) for s in rows]


@router.put("/{digit}", response_model=SpeedDialOut)
async def set_slot(
    digit: int, body: SpeedDialIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    _check_digit(digit)
    row = await _row(digit, user, db)
    if row is None:
        row = SpeedDial(owner_id=user.id, digit=digit)
        db.add(row)
    row.label, row.number = body.label, body.number
    await db.commit()
    return _out(row)


@router.delete("/{digit}", status_code=204)
async def clear_slot(digit: int, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    _check_digit(digit)
    row = await _row(digit, user, db)
    if row is None:
        raise HTTPException(404, "Speed dial slot not found")
    await db.delete(row)
    await db.commit()
