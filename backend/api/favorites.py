import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_db
from ..deps import current_user
from ..models import Favorite, User
from .screening import schedule_sync

router = APIRouter(prefix="/api/favorites", tags=["favorites"])
MAX_FAVORITES = 50


class FavoriteIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    number: str = Field(min_length=1, max_length=64)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = v.strip()
        if not v or any(ord(c) < 32 for c in v):
            raise ValueError("enter a name")
        return v

    @field_validator("number")
    @classmethod
    def _number(cls, v: str) -> str:
        v = re.sub(r"[\s().\-]", "", v.strip())
        if not re.fullmatch(r"[0-9A-Za-z+*#]{1,64}", v):
            raise ValueError("digits, letters, + * # only")
        return v


class FavoriteOut(FavoriteIn):
    id: int


def _out(f: Favorite) -> FavoriteOut:
    return FavoriteOut(id=f.id, name=f.name, number=f.number)


async def _own(fid: int, user: User, db: AsyncSession) -> Favorite:
    f = await db.get(Favorite, fid)
    if not f or f.owner_id != user.id:
        raise HTTPException(404, "Favorite not found")
    return f


@router.get("", response_model=list[FavoriteOut])
async def list_favorites(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    rows = await db.scalars(
        select(Favorite).where(Favorite.owner_id == user.id).order_by(Favorite.position, Favorite.id)
    )
    return [_out(f) for f in rows]


@router.post("", response_model=FavoriteOut, status_code=201)
async def add_favorite(body: FavoriteIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    count = await db.scalar(select(func.count()).where(Favorite.owner_id == user.id))
    if count >= MAX_FAVORITES:
        raise HTTPException(400, f"Up to {MAX_FAVORITES} favorites")
    f = Favorite(owner_id=user.id, name=body.name, number=body.number, position=count)
    db.add(f)
    await db.commit()
    schedule_sync()
    return _out(f)


class OrderIn(BaseModel):
    ids: list[int] = Field(max_length=MAX_FAVORITES)


@router.put("/order", response_model=list[FavoriteOut])
async def reorder_favorites(body: OrderIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Set the display order. Unknown or other users' ids are ignored; unlisted ones keep their relative order."""
    rows = {
        f.id: f
        for f in await db.scalars(select(Favorite).where(Favorite.owner_id == user.id).order_by(Favorite.position))
    }
    ordered = [rows.pop(i) for i in body.ids if i in rows] + list(rows.values())
    for pos, f in enumerate(ordered):
        f.position = pos
    await db.commit()
    return [_out(f) for f in ordered]


@router.put("/{fid}", response_model=FavoriteOut)
async def update_favorite(
    fid: int, body: FavoriteIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    f = await _own(fid, user, db)
    f.name, f.number = body.name, body.number
    await db.commit()
    schedule_sync()
    return _out(f)


@router.delete("/{fid}", status_code=204)
async def delete_favorite(fid: int, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    await db.delete(await _own(fid, user, db))
    await db.commit()
    schedule_sync()
