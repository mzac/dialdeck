"""Intercom / Page buttons (I4). Each user defines up to 8 per line; admins define household-wide shared buttons.
The button only stores a label and a target: the browser dials it through the line's own pN-up path like any call
(outbound policy and history apply). Other users' ids answer 404."""

import json
import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..asterisk.render import DEFAULT_EMERGENCY
from ..database import get_db
from ..deps import current_user, require_admin
from ..models import User
from ..profiles import accessible_profile
from ..models_paging import PageButton
from ..models_policy import OutboundPolicy as PolicyRow

router = APIRouter(prefix="/api/paging", tags=["paging"])
MAX_PER_LINE = 8
MAX_HOUSEHOLD = 8
# Page buttons are one-press "walkie-talkie" calls; they must never be an emergency call. Besides the owner's own
# policy list, a conservative built-in set is refused for everybody (household buttons: also every user's list). A
# leading "+" or *NN / #NN service code and trailing "#" / "*" do not hide a number.
BUILTIN_EMERGENCY = frozenset(DEFAULT_EMERGENCY) | {"110", "119"}
_PREFIX = re.compile(r"(?:\+|[*#][0-9]{1,3}#?)")


def is_emergency_target(target: str, extra: set[str] | frozenset[str] = frozenset()) -> bool:
    bad = BUILTIN_EMERGENCY | extra
    t = target.rstrip("#*")
    # every way a service code can be cut off the front ("*67911" is *67 + 911; "*679" + "11" is not a code)
    starts = {t} | {t[i:] for i in range(1, min(len(t), 6)) if _PREFIX.fullmatch(t[:i])}
    return any(x in bad for x in starts) or target in extra


async def _emergency_for(db: AsyncSession, user: User | None) -> set[str]:
    """The emergency numbers an admin configured: one user's list, or (user None) everybody's."""
    q = select(PolicyRow.emergency_numbers)
    if user is not None:
        q = q.where(PolicyRow.user_id == user.id)
    out: set[str] = set()
    for raw in await db.scalars(q):
        try:
            out |= {str(x) for x in json.loads(raw or "[]")}
        except (ValueError, TypeError):
            pass
    return out


async def _refuse_emergency(db: AsyncSession, user: User | None, target: str) -> None:
    if is_emergency_target(target, await _emergency_for(db, user)):
        raise HTTPException(422, "Emergency numbers can't be page targets")


class PageIn(BaseModel):
    label: str = Field(min_length=1, max_length=64)
    target: str = Field(min_length=1, max_length=64)

    @field_validator("label")
    @classmethod
    def _label(cls, v: str) -> str:
        v = v.strip()
        if not v or any(ord(c) < 32 for c in v):
            raise ValueError("a label without control characters is required")
        return v

    @field_validator("target")
    @classmethod
    def _target(cls, v: str) -> str:
        v = re.sub(r"[\s().\-]", "", v.strip())
        # the same charset as dialled numbers (feature codes like *80101 included)
        if not re.fullmatch(r"[0-9A-Za-z+*#]{1,64}", v):
            raise ValueError("digits, letters, + * # only")
        return v


class PageCreate(PageIn):
    profile_id: int


class PageOut(BaseModel):
    id: int
    label: str
    target: str
    profile_id: int | None = None  # None: a household button, shown on every line
    shared: bool = False


class PageList(BaseModel):
    buttons: list[PageOut]
    shared: list[PageOut]


def _out(b: PageButton) -> PageOut:
    return PageOut(id=b.id, label=b.label, target=b.target, profile_id=b.profile_id, shared=b.owner_id is None)


async def _own_button(button_id: int, user: User, db: AsyncSession) -> PageButton:
    b = await db.get(PageButton, button_id)
    if not b or b.owner_id != user.id:
        raise HTTPException(404, "Page button not found")
    return b


async def _household_button(button_id: int, db: AsyncSession) -> PageButton:
    b = await db.get(PageButton, button_id)
    if not b or b.owner_id is not None:
        raise HTTPException(404, "Page button not found")
    return b


async def _household(db: AsyncSession) -> list[PageButton]:
    return list(await db.scalars(select(PageButton).where(PageButton.owner_id.is_(None)).order_by(PageButton.id)))


@router.get("", response_model=PageList)
async def list_buttons(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    own = await db.scalars(select(PageButton).where(PageButton.owner_id == user.id).order_by(PageButton.id))
    return PageList(buttons=[_out(b) for b in own], shared=[_out(b) for b in await _household(db)])


@router.post("", response_model=PageOut, status_code=201)
async def create_button(body: PageCreate, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    p = await accessible_profile(db, user, body.profile_id)  # your own line or one shared with you
    await _refuse_emergency(db, user, body.target)
    n = await db.scalar(
        select(func.count(PageButton.id)).where(PageButton.profile_id == p.id, PageButton.owner_id == user.id)
    )
    if (n or 0) >= MAX_PER_LINE:
        raise HTTPException(409, f"At most {MAX_PER_LINE} page buttons per line")
    b = PageButton(owner_id=user.id, profile_id=p.id, label=body.label, target=body.target)
    db.add(b)
    await db.commit()
    return _out(b)


# ---- household buttons (admin) ----  declared before /{button_id}


@router.post("/household", response_model=PageOut, status_code=201)
async def create_household(body: PageIn, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    await _refuse_emergency(db, None, body.target)
    if len(await _household(db)) >= MAX_HOUSEHOLD:
        raise HTTPException(409, f"At most {MAX_HOUSEHOLD} household page buttons")
    b = PageButton(owner_id=None, profile_id=None, label=body.label, target=body.target)
    db.add(b)
    await db.commit()
    return _out(b)


@router.put("/household/{button_id}", response_model=PageOut)
async def update_household(
    button_id: int, body: PageIn, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    b = await _household_button(button_id, db)
    await _refuse_emergency(db, None, body.target)
    b.label, b.target = body.label, body.target
    await db.commit()
    return _out(b)


@router.delete("/household/{button_id}", status_code=204)
async def delete_household(button_id: int, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    await db.delete(await _household_button(button_id, db))
    await db.commit()


@router.put("/{button_id}", response_model=PageOut)
async def update_button(
    button_id: int, body: PageIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    b = await _own_button(button_id, user, db)
    await _refuse_emergency(db, user, body.target)
    b.label, b.target = body.label, body.target
    await db.commit()
    return _out(b)


@router.delete("/{button_id}", status_code=204)
async def delete_button(button_id: int, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    await db.delete(await _own_button(button_id, user, db))
    await db.commit()
