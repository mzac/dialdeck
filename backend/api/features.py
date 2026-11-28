"""Feature-code buttons (J2, #26 #57 #58 #59): CRUD for a user's saved codes. Nothing here reaches the Asterisk config:
the browser dials the code through the line's own pN-out path like any number (policy and history apply) or sends it
as DTMF. Other users' ids, profiles and contacts answer 404."""

import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_db
from ..deps import current_user
from ..models import SipProfile, User
from ..models_contacts import Contact
from ..models_features import FeatureButton

router = APIRouter(prefix="/api/features", tags=["features"])
MAX_PER_USER = 40
# digits and dial/DTMF symbols, plus the three placeholders the UI asks for when the button is pressed
TEMPLATE_RE = re.compile(r"(?:[0-9*#+,;]|\{number\}|\{ext\}|\{slot\})+")

Kind = Literal["dial", "dtmf", "transfer", "pickup"]
Where = Literal["phone", "incall", "both"]


class FeatureIn(BaseModel):
    label: str = Field(min_length=1, max_length=32)
    kind: Kind
    template: str = Field(min_length=1, max_length=64)
    profile_id: int | None = None
    contact_id: int | None = None
    where: Where = "both"
    position: int | None = Field(default=None, ge=0, le=1000)

    @field_validator("label")
    @classmethod
    def _label(cls, v: str) -> str:
        v = v.strip()
        if not v or any(ord(c) < 32 for c in v):
            raise ValueError("a label without control characters is required")
        return v

    @field_validator("template")
    @classmethod
    def _template(cls, v: str) -> str:
        v = re.sub(r"\s", "", v)
        if not v or len(v) > 32 or not TEMPLATE_RE.fullmatch(v):
            raise ValueError("up to 32 of: digits, * # + , ; and the placeholders {number} {ext} {slot}")
        return v


class FeatureOut(BaseModel):
    id: int
    label: str
    kind: str
    template: str
    profile_id: int | None
    contact_id: int | None
    where: str
    position: int


def _out(b: FeatureButton) -> FeatureOut:
    return FeatureOut(
        id=b.id,
        label=b.label,
        kind=b.kind,
        template=b.template,
        profile_id=b.profile_id,
        contact_id=b.contact_id,
        where=b.where,
        position=b.position,
    )


async def _own(button_id: int, user: User, db: AsyncSession) -> FeatureButton:
    b = await db.get(FeatureButton, button_id)
    if not b or b.owner_id != user.id:
        raise HTTPException(404, "Button not found")
    return b


async def _check_refs(body: FeatureIn, user: User, db: AsyncSession) -> None:
    if body.profile_id is not None:
        p = await db.get(SipProfile, body.profile_id)
        if not p or p.owner_id != user.id:
            raise HTTPException(404, "Profile not found")
    if body.contact_id is not None:
        c = await db.get(Contact, body.contact_id)
        if not c or c.owner_id != user.id:
            raise HTTPException(404, "Contact not found")


@router.get("", response_model=list[FeatureOut])
async def list_buttons(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    rows = await db.scalars(
        select(FeatureButton)
        .where(FeatureButton.owner_id == user.id)
        .order_by(FeatureButton.position, FeatureButton.id)
    )
    return [_out(b) for b in rows]


@router.post("", response_model=FeatureOut, status_code=201)
async def create_button(body: FeatureIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    await _check_refs(body, user, db)
    n = await db.scalar(select(func.count(FeatureButton.id)).where(FeatureButton.owner_id == user.id)) or 0
    if n >= MAX_PER_USER:
        raise HTTPException(409, f"At most {MAX_PER_USER} feature buttons")
    pos = body.position
    if pos is None:
        last = await db.scalar(select(func.max(FeatureButton.position)).where(FeatureButton.owner_id == user.id))
        pos = (last or 0) + 1
    b = FeatureButton(
        owner_id=user.id,
        profile_id=body.profile_id,
        contact_id=body.contact_id,
        label=body.label,
        kind=body.kind,
        template=body.template,
        position=pos,
        where=body.where,
    )
    db.add(b)
    await db.commit()
    return _out(b)


@router.put("/{button_id}", response_model=FeatureOut)
async def update_button(
    button_id: int, body: FeatureIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    b = await _own(button_id, user, db)
    await _check_refs(body, user, db)
    b.label, b.kind, b.template, b.where = body.label, body.kind, body.template, body.where
    b.profile_id, b.contact_id = body.profile_id, body.contact_id
    if body.position is not None:
        b.position = body.position
    await db.commit()
    return _out(b)


@router.delete("/{button_id}", status_code=204)
async def delete_button(button_id: int, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    await db.delete(await _own(button_id, user, db))
    await db.commit()
