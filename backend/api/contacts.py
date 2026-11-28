import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_db
from ..deps import current_user
from ..models import SipProfile, User
from ..models_contacts import Contact, ContactNumber, bump_rev, get_rev

router = APIRouter(prefix="/api/contacts", tags=["contacts"])
MAX_CONTACTS = 5000
MAX_NUMBERS = 10
Label = Literal["mobile", "work", "home", "other", "sip"]


def normalize_number(v: str) -> str:
    """Drop spaces and brackets; plain phone numbers also lose `.` and `-` separators. SIP URIs keep theirs."""
    v = re.sub(r"[\s()]", "", v.strip())
    if re.fullmatch(r"[0-9+*#.\-]+", v):
        v = re.sub(r"[.\-]", "", v)
    return v


def number_digits(number: str) -> str:
    """Digits used for matching: only 0-9 of the user part, last 32."""
    return re.sub(r"\D", "", number.split("@")[0])[-32:]


def _clean(v: str, what: str, required: bool = False) -> str:
    v = v.strip()
    if required and not v:
        raise ValueError(f"enter a {what}")
    if any(ord(c) < 32 for c in v if c not in "\n\t"):
        raise ValueError(f"{what} has invalid characters")
    return v


class NumberIn(BaseModel):
    label: Label = "mobile"
    number: str = Field(min_length=1, max_length=64)

    @field_validator("number")
    @classmethod
    def _number(cls, v: str) -> str:
        v = normalize_number(v)
        if not re.fullmatch(r"[0-9+*#a-zA-Z@._\-]{1,64}", v):
            raise ValueError("digits, letters and + * # @ . _ - only")
        return v


class ContactIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    company: str = Field(default="", max_length=80)
    notes: str = Field(default="", max_length=1000)
    ringtone: str = Field(default="", max_length=80, pattern=r"^(|builtin:[a-z0-9_-]+|custom:\d+)$")
    preferred_profile_id: int | None = None
    numbers: list[NumberIn] = Field(default_factory=list, max_length=MAX_NUMBERS)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        return _clean(v, "name", True)

    @field_validator("company")
    @classmethod
    def _company(cls, v: str) -> str:
        return _clean(v, "company")

    @field_validator("notes")
    @classmethod
    def _notes(cls, v: str) -> str:
        return _clean(v, "notes")


class NumberOut(BaseModel):
    label: str
    number: str
    digits: str


class ContactOut(BaseModel):
    id: int
    name: str
    company: str
    notes: str
    ringtone: str
    preferred_profile_id: int | None
    numbers: list[NumberOut]


class BulkDelete(BaseModel):
    ids: list[int] = Field(max_length=MAX_CONTACTS)


def _out(c: Contact, nums: list[ContactNumber]) -> ContactOut:
    return ContactOut(
        id=c.id, name=c.name, company=c.company, notes=c.notes, ringtone=c.ringtone,
        preferred_profile_id=c.preferred_profile_id,
        numbers=[NumberOut(label=n.label, number=n.number, digits=n.digits) for n in sorted(nums, key=lambda n: n.position)],
    )  # fmt: skip


async def _numbers(db: AsyncSession, user: User, cid: int | None = None) -> dict[int, list[ContactNumber]]:
    q = select(ContactNumber).where(ContactNumber.owner_id == user.id)
    if cid is not None:
        q = q.where(ContactNumber.contact_id == cid)
    by: dict[int, list[ContactNumber]] = {}
    for n in await db.scalars(q):
        by.setdefault(n.contact_id, []).append(n)
    return by


async def _own(cid: int, user: User, db: AsyncSession) -> Contact:
    c = await db.get(Contact, cid)
    if not c or c.owner_id != user.id:
        raise HTTPException(404, "Contact not found")
    return c


async def _check_profile(pid: int | None, user: User, db: AsyncSession) -> None:
    if pid is None:
        return
    p = await db.get(SipProfile, pid)
    if not p or p.owner_id != user.id:
        raise HTTPException(404, "Account not found")


def _set_numbers(db: AsyncSession, c: Contact, user: User, numbers: list[NumberIn]) -> None:
    for pos, n in enumerate(numbers):
        db.add(
            ContactNumber(
                contact_id=c.id, owner_id=user.id, label=n.label, number=n.number,
                digits=number_digits(n.number), position=pos,
            )
        )  # fmt: skip


@router.get("", response_model=list[ContactOut])
async def list_contacts(
    request: Request, response: Response, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    etag = f'"{user.id}-{await get_rev(db, user.id)}"'
    headers = {"ETag": etag, "Cache-Control": "private, no-store"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)  # checked before any rows are loaded
    q = select(Contact).where(Contact.owner_id == user.id).order_by(func.lower(Contact.name), Contact.id)
    rows = (await db.scalars(q)).all()
    nums = await _numbers(db, user)
    response.headers.update(headers)
    return [_out(c, nums.get(c.id, [])) for c in rows]


@router.post("", response_model=ContactOut, status_code=201)
async def create_contact(body: ContactIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    count = await db.scalar(select(func.count()).where(Contact.owner_id == user.id))
    if count >= MAX_CONTACTS:
        raise HTTPException(400, f"Up to {MAX_CONTACTS} contacts")
    await _check_profile(body.preferred_profile_id, user, db)
    c = Contact(
        owner_id=user.id, name=body.name, company=body.company, notes=body.notes, ringtone=body.ringtone,
        preferred_profile_id=body.preferred_profile_id,
    )  # fmt: skip
    db.add(c)
    await db.flush()
    _set_numbers(db, c, user, body.numbers)
    await bump_rev(db, user.id)
    await db.commit()
    return _out(c, (await _numbers(db, user, c.id)).get(c.id, []))


@router.post("/bulk-delete", status_code=204)
async def bulk_delete(body: BulkDelete, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Deletes the caller's contacts among `ids`; unknown or other users' ids are ignored."""
    own = list(await db.scalars(select(Contact.id).where(Contact.owner_id == user.id, Contact.id.in_(body.ids))))
    if own:
        await db.execute(
            delete(ContactNumber).where(ContactNumber.owner_id == user.id, ContactNumber.contact_id.in_(own))
        )
        await db.execute(delete(Contact).where(Contact.owner_id == user.id, Contact.id.in_(own)))
        await bump_rev(db, user.id)
        await db.commit()


@router.put("/{cid}", response_model=ContactOut)
async def update_contact(
    cid: int, body: ContactIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    c = await _own(cid, user, db)
    await _check_profile(body.preferred_profile_id, user, db)
    c.name, c.company, c.notes, c.ringtone = body.name, body.company, body.notes, body.ringtone
    c.preferred_profile_id = body.preferred_profile_id
    await db.execute(delete(ContactNumber).where(ContactNumber.contact_id == c.id, ContactNumber.owner_id == user.id))
    _set_numbers(db, c, user, body.numbers)
    await bump_rev(db, user.id)
    await db.commit()
    return _out(c, (await _numbers(db, user, c.id)).get(c.id, []))


@router.delete("/{cid}", status_code=204)
async def delete_contact(cid: int, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    c = await _own(cid, user, db)
    await db.execute(delete(ContactNumber).where(ContactNumber.contact_id == c.id))
    await db.delete(c)
    await bump_rev(db, user.id)
    await db.commit()
