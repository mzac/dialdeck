import asyncio
import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import contacts_io
from ..database import get_db
from ..deps import current_user
from ..models import User
from ..profiles import accessible_profile
from .screening import schedule_sync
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
    try:
        await accessible_profile(db, user, pid)
    except HTTPException:
        raise HTTPException(404, "Account not found") from None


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


MAX_IMPORT = 1000


class ImportNumber(BaseModel):
    label: str = Field(default="mobile", max_length=32)
    number: str = Field(max_length=200)


class ImportItem(BaseModel):
    """Lenient on purpose: bad items are skipped (and counted), not a reason to reject the whole batch."""

    name: str = Field(default="", max_length=500)
    company: str = Field(default="", max_length=500)
    notes: str = Field(default="", max_length=5000)
    numbers: list[ImportNumber] = Field(default_factory=list, max_length=50)


class ImportIn(BaseModel):
    contacts: list[ImportItem] = Field(max_length=MAX_IMPORT)
    dry_run: bool = False
    skip_duplicates: bool = False


def _sanitize(item: ImportItem | dict) -> ContactIn | None:
    d = item.model_dump() if isinstance(item, ImportItem) else item
    nums: list[dict] = []
    for n in d.get("numbers", []):
        num = str(n.get("number", "")).strip()
        if num.lower().startswith(("sip:", "sips:")):
            num = num.split(":", 1)[1]
        label = n.get("label") if n.get("label") in ("mobile", "work", "home", "other", "sip") else "other"
        if num and not any(x["number"] == normalize_number(num) for x in nums):
            nums.append({"label": label, "number": num})
    name = re.sub(r"[\x00-\x08\x0b-\x1f]", "", str(d.get("name", ""))).strip()[:80]
    try:
        return ContactIn(
            name=name,
            company=re.sub(r"[\x00-\x08\x0b-\x1f]", "", str(d.get("company", "")))[:80],
            notes=re.sub(r"[\x00-\x08\x0b-\x1f]", "", str(d.get("notes", "")))[:1000],
            numbers=nums[:MAX_NUMBERS],
        )
    except ValidationError:
        # drop the invalid numbers one by one and retry once without them
        good = []
        for n in nums[:MAX_NUMBERS]:
            try:
                good.append(NumberIn(**n))
            except ValidationError:
                continue
        try:
            return ContactIn(
                name=name, company=d.get("company", "")[:80], notes=d.get("notes", "")[:1000], numbers=good
            )
        except ValidationError:
            return None


def _key(number: str) -> str:
    return number_digits(number) or number.lower()


class _Dups:
    """Existing numbers by normalised digits; two numbers match when equal or (>= 7 digits) one ends with the other."""

    def __init__(self) -> None:
        self.exact: set[str] = set()
        self.tail: dict[str, list[str]] = {}

    def add(self, number: str) -> None:
        k = _key(number)
        self.exact.add(k)
        if k.isdigit() and len(k) >= 7:
            self.tail.setdefault(k[-7:], []).append(k)

    def has(self, number: str) -> bool:
        k = _key(number)
        if k in self.exact:
            return True
        return k.isdigit() and len(k) >= 7 and any(x.endswith(k) or k.endswith(x) for x in self.tail.get(k[-7:], []))


async def _dups(db: AsyncSession, user: User) -> _Dups:
    d = _Dups()
    for num in await db.scalars(select(ContactNumber.number).where(ContactNumber.owner_id == user.id)):
        d.add(num)
    return d


def _classify(items: list[ImportItem | dict], dups: _Dups) -> tuple[list[tuple[ContactIn, bool]], int]:
    """(contact, is_duplicate) for the valid items, plus the invalid count. A later copy within the batch is a duplicate."""
    out: list[tuple[ContactIn, bool]] = []
    bad = 0
    for it in items:
        c = _sanitize(it)
        if c is None or not c.numbers:
            bad += 1
            continue
        dup = any(dups.has(n.number) for n in c.numbers)
        for n in c.numbers:
            dups.add(n.number)
        out.append((c, dup))
    return out, bad


def _preview_row(c: ContactIn, dup: bool) -> dict:
    return {"name": c.name, "company": c.company, "notes": c.notes, "duplicate": dup,
            "numbers": [{"label": n.label, "number": n.number} for n in c.numbers]}  # fmt: skip


@router.post("/parse")
async def parse_file(
    request: Request,
    format: Literal["auto", "vcard", "csv"] = "auto",
    name_col: int | None = Query(default=None, ge=0, le=200),
    number_col: int | None = Query(default=None, ge=0, le=200),
    label_col: int | None = Query(default=None, ge=0, le=200),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    """Parse an uploaded vCard/CSV body (raw bytes) into a preview with duplicate flags. Nothing is stored."""
    try:
        declared = int(request.headers.get("content-length", "0"))
    except ValueError:
        declared = 0
    if declared > contacts_io.MAX_BYTES:
        raise HTTPException(413, "File is larger than 2 MB")
    data = b""
    async for chunk in request.stream():
        data += chunk
        if len(data) > contacts_io.MAX_BYTES:
            raise HTTPException(413, "File is larger than 2 MB")
    text = await asyncio.to_thread(contacts_io.decode_bytes, data)
    if format == "auto":
        format = "vcard" if "BEGIN:VCARD" in text[:100000].upper() else "csv"
    info: dict = {}
    try:
        if format == "vcard":
            raw, skipped = await asyncio.to_thread(contacts_io.parse_vcard, text)
        else:
            raw, skipped, info = await asyncio.to_thread(contacts_io.parse_csv, text, name_col, number_col, label_col)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    rows, bad = _classify(raw, await _dups(db, user))
    if not rows and not bad and not skipped:
        raise HTTPException(400, "No contacts found in this file")
    return {
        "format": format, "skipped": skipped + bad, "info": info,
        "contacts": [_preview_row(c, d) for c, d in rows],
    }  # fmt: skip


@router.post("/import")
async def import_contacts(body: ImportIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Create contacts in bulk (<= 1000 per request). `dry_run` only reports what would happen."""
    rows, bad = _classify(list(body.contacts), await _dups(db, user))
    dups = sum(1 for _, d in rows if d)
    todo = [c for c, d in rows if not (d and body.skip_duplicates)]
    count = await db.scalar(select(func.count()).where(Contact.owner_id == user.id))
    if count + len(todo) > MAX_CONTACTS:
        raise HTTPException(400, f"Up to {MAX_CONTACTS} contacts")
    if body.dry_run:
        return {"created": 0, "would_create": len(todo), "duplicates": dups, "invalid": bad,
                "contacts": [_preview_row(c, d) for c, d in rows]}  # fmt: skip
    for c in todo:
        row = Contact(owner_id=user.id, name=c.name, company=c.company, notes=c.notes)
        db.add(row)
        await db.flush()
        _set_numbers(db, row, user, c.numbers)
    if todo:
        await bump_rev(db, user.id)
    await db.commit()
    schedule_sync()
    return {"created": len(todo), "duplicates": dups, "invalid": bad}


async def _export_rows(user: User, db: AsyncSession) -> list[dict]:
    q = select(Contact).where(Contact.owner_id == user.id).order_by(func.lower(Contact.name), Contact.id)
    nums = await _numbers(db, user)
    return [_out(c, nums.get(c.id, [])).model_dump() for c in (await db.scalars(q)).all()]


@router.get("/export.vcf")
async def export_vcf(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    body = contacts_io.to_vcard(await _export_rows(user, db))
    return Response(body, media_type="text/vcard; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="dialdeck-contacts.vcf"', "Cache-Control": "private, no-store"})  # fmt: skip


@router.get("/export.csv")
async def export_csv(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    body = contacts_io.to_csv(await _export_rows(user, db))
    return Response(body, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="dialdeck-contacts.csv"', "Cache-Control": "private, no-store"})  # fmt: skip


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
    schedule_sync()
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
        schedule_sync()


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
    schedule_sync()
    return _out(c, (await _numbers(db, user, c.id)).get(c.id, []))


@router.delete("/{cid}", status_code=204)
async def delete_contact(cid: int, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    c = await _own(cid, user, db)
    await db.execute(delete(ContactNumber).where(ContactNumber.contact_id == c.id))
    await db.delete(c)
    await bump_rev(db, user.id)
    await db.commit()
    schedule_sync()
