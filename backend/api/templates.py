"""Account templates (#194): an admin fixes the server side of an account, a user adds one with only their own
credentials. A template holds no username, password or any secret, and every field goes through the same validators as
a normal profile (400 on a bad value)."""

import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_db
from ..deps import current_user, require_admin
from ..models import ProfileSettings, User
from ..models_admin import ProfileTemplate
from ..profiles import sync_asterisk
from ..schemas import CODECS, ProfileCreate, _host, _server_host
from . import profiles as profiles_api

router = APIRouter(tags=["templates"])
MAX_TEMPLATES = 50
_VM_RE = re.compile(r"^[0-9*#+]{0,20}$")


class TemplateIn(BaseModel):
    name: str = Field(max_length=64)
    server_host: str = Field(max_length=253)
    server_port: int | None = Field(default=None, ge=1, le=65535)
    transport: Literal["udp", "tcp"] = "udp"
    domain: str = Field(default="", max_length=253)
    codecs: list[Literal["ulaw", "alaw", "g722", "opus"]] = Field(
        default_factory=lambda: ["ulaw", "alaw"], max_length=4
    )
    expiry: int = Field(default=3600, ge=60, le=86400)
    voicemail_number: str = Field(default="", max_length=20)
    video: bool = False


def _clean(body: TemplateIn) -> TemplateIn:
    """The profile validators, so a template can never hold what a profile could not. 400 on a bad value."""
    try:
        name = " ".join(body.name.split())
        if not name or any(ord(c) < 32 for c in name):
            raise ValueError("name: 1-64 characters")
        host = _server_host(body.server_host)
        domain = _host(body.domain) if body.domain.strip() else ""
        if not _VM_RE.match(body.voicemail_number):
            raise ValueError("voicemail number: digits, *, # and + only")
        codecs = [c for c in CODECS if c in body.codecs]
        if not codecs:
            raise ValueError("pick at least one codec")
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    return body.model_copy(update={"name": name, "server_host": host, "domain": domain, "codecs": codecs})


def _out(t: ProfileTemplate) -> dict:
    return {
        "id": t.id,
        "name": t.name,
        "server_host": t.server_host,
        "server_port": t.server_port,
        "transport": t.transport,
        "domain": t.domain,
        "codecs": [c for c in t.codecs.split(",") if c],
        "expiry": t.expiry,
        "voicemail_number": t.voicemail_number,
        "video": t.video,
    }


def _apply(t: ProfileTemplate, b: TemplateIn) -> None:
    t.name, t.server_host, t.server_port, t.transport, t.domain = (
        b.name,
        b.server_host,
        b.server_port,
        b.transport,
        b.domain,
    )
    t.codecs, t.expiry, t.voicemail_number, t.video = ",".join(b.codecs), b.expiry, b.voicemail_number, b.video


async def _commit(db: AsyncSession) -> None:
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "A template with that name exists") from None


@router.get("/api/templates")
async def list_templates(_: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """What a user may pick from, read-only."""
    return [_out(t) for t in await db.scalars(select(ProfileTemplate).order_by(ProfileTemplate.name))]


@router.get("/api/admin/templates")
async def admin_list(_: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    return [_out(t) for t in await db.scalars(select(ProfileTemplate).order_by(ProfileTemplate.name))]


@router.post("/api/admin/templates", status_code=201)
async def admin_create(body: TemplateIn, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    body = _clean(body)
    if len((await db.scalars(select(ProfileTemplate.id))).all()) >= MAX_TEMPLATES:
        raise HTTPException(400, f"At most {MAX_TEMPLATES} templates")
    t = ProfileTemplate()
    _apply(t, body)
    db.add(t)
    await _commit(db)
    return _out(t)


@router.put("/api/admin/templates/{tid}")
async def admin_update(
    tid: int, body: TemplateIn, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    t = await db.get(ProfileTemplate, tid)
    if not t:
        raise HTTPException(404, "Not found")
    _apply(t, _clean(body))
    await _commit(db)
    return _out(t)


@router.delete("/api/admin/templates/{tid}", status_code=204)
async def admin_delete(tid: int, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    t = await db.get(ProfileTemplate, tid)
    if not t:
        raise HTTPException(404, "Not found")
    await db.delete(t)  # accounts already made from it are ordinary profiles and stay
    await db.commit()


class FromTemplateIn(BaseModel):
    label: str = Field(max_length=64)
    username: str = Field(max_length=64)
    auth_username: str = Field(default="", max_length=64)
    password: str = Field(max_length=128)
    display_name: str = Field(default="", max_length=64)


@router.post("/api/profiles/from-template/{tid}", status_code=201)
async def from_template(
    tid: int, body: FromTemplateIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    t = await db.get(ProfileTemplate, tid)
    if not t:
        raise HTTPException(404, "Not found")
    try:  # the user's own fields go through the normal profile validators; the server side comes from the template only
        create = ProfileCreate(
            label=body.label,
            server_host=t.server_host,
            server_port=t.server_port,
            transport=t.transport,
            username=body.username,
            auth_username=body.auth_username,
            domain=t.domain,
            display_name=body.display_name,
            codecs=[c for c in t.codecs.split(",") if c],
            expiry=t.expiry,
            password=body.password,
        )
    except ValidationError as exc:
        raise HTTPException(
            400, "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())
        ) from None
    out = await profiles_api._create(create, user, db)
    if t.voicemail_number or t.video:
        db.add(
            ProfileSettings(
                profile_id=out["id"], owner_id=user.id, voicemail_number=t.voicemail_number, video_enabled=t.video
            )
        )
        await db.commit()
        if t.video:
            out["apply_error"] = await sync_asterisk(db) or out.get("apply_error")
    return out
