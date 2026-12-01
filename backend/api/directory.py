"""Household directory (#7), opt-in user directory (#8) and duplicate-contact merge (#14).

Shared entries are admin-curated data every signed-in user may read. The user directory exposes only a display name
and an extension, and only for users who opted in. Nothing here reveals another user's profiles or servers.
"""

import hashlib
import json
import re

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_db
from ..deps import current_user, require_admin
from ..models import SipProfile, User
from ..models_contacts import Contact, ContactNumber, bump_rev
from ..models_directory import DirectoryListing, SharedContact, SharedNumber
from ..models_screening import ScreeningPrefs, loads_list
from .contacts import (
    ContactIn,
    ContactOut,
    NumberIn,
    _check_profile,
    _clean,
    _numbers,
    _out,
    _set_numbers,
    number_digits,
)
from .screening import schedule_sync

router = APIRouter(prefix="/api", tags=["directory"])
MAX_SHARED = 1000
MAX_NUMBERS = 10
EXTENSION = re.compile(r"^[0-9A-Za-z*#+._-]{1,32}$")


class SharedIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    company: str = Field(default="", max_length=80)
    notes: str = Field(default="", max_length=1000)
    numbers: list[NumberIn] = Field(default_factory=list, max_length=MAX_NUMBERS)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        return _clean(v, "name", True)

    @field_validator("company", "notes")
    @classmethod
    def _text(cls, v: str) -> str:
        return _clean(v, "text")


class ListingIn(BaseModel):
    listed: bool = False
    display_name: str = Field(default="", max_length=80)
    extension: str = Field(default="", max_length=32)
    profile_id: int | None = None

    @field_validator("display_name")
    @classmethod
    def _dn(cls, v: str) -> str:
        return _clean(v, "name")

    @field_validator("extension")
    @classmethod
    def _ext(cls, v: str) -> str:
        v = v.strip()
        if v and not EXTENSION.fullmatch(v):
            raise ValueError("extension: digits, letters and + * # . _ - only")
        return v


def _shared_out(c: SharedContact, nums: list[SharedNumber]) -> dict:
    return {
        "id": c.id, "name": c.name, "company": c.company, "notes": c.notes,
        "numbers": [{"label": n.label, "number": n.number, "digits": n.digits} for n in sorted(nums, key=lambda n: n.position)],
    }  # fmt: skip


async def _shared_all(db: AsyncSession) -> list[dict]:
    by: dict[int, list[SharedNumber]] = {}
    for n in await db.scalars(select(SharedNumber)):
        by.setdefault(n.shared_id, []).append(n)
    rows = await db.scalars(select(SharedContact).order_by(func.lower(SharedContact.name), SharedContact.id))
    return [_shared_out(c, by.get(c.id, [])) for c in rows]


async def _one_shared(db: AsyncSession, sid: int) -> dict:
    c = await db.get(SharedContact, sid)
    if not c:
        raise HTTPException(404, "Entry not found")
    nums = list(await db.scalars(select(SharedNumber).where(SharedNumber.shared_id == sid)))
    return _shared_out(c, nums)


def _put_numbers(db: AsyncSession, sid: int, numbers: list[NumberIn]) -> None:
    for pos, n in enumerate(numbers):
        db.add(
            SharedNumber(shared_id=sid, label=n.label, number=n.number, digits=number_digits(n.number), position=pos)
        )


@router.get("/directory")
async def get_directory(
    request: Request, response: Response, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    """Household entries plus listed users (never the caller). Only name/extension of users is exposed."""
    shared = await _shared_all(db)
    q = (
        select(DirectoryListing)
        .join(User, User.id == DirectoryListing.user_id)
        .where(DirectoryListing.listed.is_(True), User.is_disabled.is_(False), User.id != user.id)
        .where(DirectoryListing.extension != "")
    )
    # No login names and no user ids in the payload: a blank display name falls back to the extension.
    users = [{"name": r.display_name.strip() or r.extension, "extension": r.extension} for r in await db.scalars(q)]
    users.sort(key=lambda u: (u["name"].lower(), u["extension"]))
    out = {"shared": shared, "users": users}
    etag = '"d-' + hashlib.sha1(json.dumps(out, sort_keys=True).encode()).hexdigest()[:16] + '"'
    headers = {"ETag": etag, "Cache-Control": "private, no-store"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    response.headers.update(headers)
    return out


# ---- admin: household directory ----------------------------------------------------------------------------------


@router.post("/admin/directory/shared", status_code=201)
async def create_shared(body: SharedIn, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    if await db.scalar(select(func.count()).select_from(SharedContact)) >= MAX_SHARED:
        raise HTTPException(400, f"Up to {MAX_SHARED} entries")
    c = SharedContact(name=body.name, company=body.company, notes=body.notes, created_by=admin.id)
    db.add(c)
    await db.flush()
    _put_numbers(db, c.id, body.numbers)
    await db.commit()
    return await _one_shared(db, c.id)


@router.put("/admin/directory/shared/{sid}")
async def update_shared(
    sid: int, body: SharedIn, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    c = await db.get(SharedContact, sid)
    if not c:
        raise HTTPException(404, "Entry not found")
    c.name, c.company, c.notes = body.name, body.company, body.notes
    await db.execute(delete(SharedNumber).where(SharedNumber.shared_id == sid))
    _put_numbers(db, sid, body.numbers)
    await db.commit()
    return await _one_shared(db, sid)


@router.delete("/admin/directory/shared/{sid}", status_code=204)
async def delete_shared(sid: int, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    c = await db.get(SharedContact, sid)
    if not c:
        raise HTTPException(404, "Entry not found")
    await db.execute(delete(SharedNumber).where(SharedNumber.shared_id == sid))
    await db.delete(c)
    await db.commit()


# ---- user directory opt-in ---------------------------------------------------------------------------------------


def _listing_out(row: DirectoryListing | None) -> dict:
    if row is None:
        return {"listed": False, "display_name": "", "extension": "", "profile_id": None}
    return {
        "listed": row.listed,
        "display_name": row.display_name,
        "extension": row.extension,
        "profile_id": row.profile_id,
    }


@router.get("/me/directory")
async def get_my_listing(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    return _listing_out(await db.get(DirectoryListing, user.id))


@router.put("/me/directory")
async def put_my_listing(body: ListingIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    ext = body.extension
    if body.profile_id is not None:
        await _check_profile(body.profile_id, user, db)
        line = await db.get(SipProfile, body.profile_id)
        if not ext:  # default: the chosen own line's username; never a shared line's (that is the owner's account name)
            if line.owner_id != user.id:  # owner-only: the upstream username is the owner's
                raise HTTPException(422, "Enter an extension for this line")
            ext = line.username
            if not EXTENSION.fullmatch(ext):
                raise HTTPException(422, "Enter an extension for this line")
    if body.listed and not ext:
        raise HTTPException(422, "Enter an extension to be listed")
    row = await db.get(DirectoryListing, user.id)
    if row is None:
        row = DirectoryListing(user_id=user.id)
        db.add(row)
    row.listed, row.display_name, row.extension, row.profile_id = body.listed, body.display_name, ext, body.profile_id
    await db.commit()
    return _listing_out(row)


# ---- duplicate merge (#14) ---------------------------------------------------------------------------------------


class MergeIn(BaseModel):
    keep_id: int
    remove_id: int
    merged: ContactIn  # fields picked by the user; numbers are the union, de-duplicated by digits here


@router.post("/contacts/merge", response_model=ContactOut)
async def merge_contacts(body: MergeIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Fold `remove_id` into `keep_id` atomically. Both must be the caller's own (404 otherwise)."""
    if body.keep_id == body.remove_id:
        raise HTTPException(400, "Pick two different contacts")
    keep, gone = await db.get(Contact, body.keep_id), await db.get(Contact, body.remove_id)
    if not keep or keep.owner_id != user.id or not gone or gone.owner_id != user.id:
        raise HTTPException(404, "Contact not found")
    await _check_profile(body.merged.preferred_profile_id, user, db)
    seen: set[str] = set()
    nums: list[NumberIn] = []
    for n in body.merged.numbers:
        k = number_digits(n.number) or n.number.lower()
        if k not in seen:
            seen.add(k)
            nums.append(n)
    m = body.merged
    keep.name, keep.company, keep.notes, keep.ringtone = m.name, m.company, m.notes, m.ringtone
    keep.preferred_profile_id = m.preferred_profile_id
    await db.execute(
        delete(ContactNumber).where(ContactNumber.owner_id == user.id, ContactNumber.contact_id.in_([keep.id, gone.id]))
    )
    _set_numbers(db, keep, user, nums)
    await db.delete(gone)
    prefs = await db.get(ScreeningPrefs, user.id)  # a bypass flag on either side stays on the survivor
    if prefs:
        ids = [i for i in loads_list(prefs.bypass_contacts_json) if isinstance(i, int)]
        if gone.id in ids:
            prefs.bypass_contacts_json = json.dumps(sorted({keep.id if i == gone.id else i for i in ids}))
    await bump_rev(db, user.id)
    await db.commit()
    schedule_sync()
    return _out(keep, (await _numbers(db, user, keep.id)).get(keep.id, []))
