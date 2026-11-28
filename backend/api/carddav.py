"""CardDAV accounts (read-only address-book sync). The password is write-only: it is never returned."""

import hashlib
import json
import time
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import carddav, crypto, schemas
from ..database import get_db
from ..deps import current_user
from ..models import User
from ..models_carddav import CarddavAccount, CarddavCard

router = APIRouter(prefix="/api/carddav", tags=["carddav"])
SYNC_COOLDOWN = 60.0
_last_manual: dict[int, float] = {}


def _clean(v: str, what: str) -> str:
    v = v.strip()
    if not v or any(ord(c) < 32 or ord(c) == 127 for c in v):
        raise ValueError(f"enter a valid {what}")
    return v


class AccountIn(BaseModel):
    label: str = Field(min_length=1, max_length=64)
    url: str = Field(min_length=1, max_length=512)
    username: str = Field(default="", max_length=128)
    password: str = Field(default="", max_length=256)  # write-only; empty on update = keep
    enabled: bool = True

    @field_validator("label")
    @classmethod
    def _label(cls, v: str) -> str:
        return _clean(v, "name")

    @field_validator("url")
    @classmethod
    def _url(cls, v: str) -> str:
        v = schemas.validate_http_url(v)
        if "@" in v.split("//", 1)[1].split("/", 1)[0]:
            raise ValueError("put the username in its own field, not in the URL")
        return v

    @field_validator("username")
    @classmethod
    def _user(cls, v: str) -> str:
        v = v.strip()
        if any(ord(c) < 32 or ord(c) == 127 or c == ":" for c in v):
            raise ValueError("username has invalid characters")
        return v


def _out(a: CarddavAccount) -> dict:
    return {
        "id": a.id, "label": a.label, "url": a.url, "username": a.username, "has_password": bool(a.secret_ciphertext),
        "enabled": a.enabled, "card_count": a.card_count, "last_error": a.last_error,
        "last_sync_at": int(a.last_sync_at.timestamp() * 1000) if a.last_sync_at else None,
    }  # fmt: skip


async def _own(aid: int, user: User, db: AsyncSession) -> CarddavAccount:
    a = await db.get(CarddavAccount, aid)
    if not a or a.owner_id != user.id:
        raise HTTPException(404, "Address book not found")
    return a


def _need_enabled() -> None:
    if not carddav.enabled():
        raise HTTPException(403, "CardDAV address books are turned off by the admin")


@router.get("/accounts")
async def list_accounts(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    rows = await db.scalars(
        select(CarddavAccount).where(CarddavAccount.owner_id == user.id).order_by(CarddavAccount.id)
    )
    return {"enabled": carddav.enabled(), "accounts": [_out(a) for a in rows]}


@router.post("/accounts", status_code=201)
async def create_account(body: AccountIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    _need_enabled()
    n = len((await db.scalars(select(CarddavAccount.id).where(CarddavAccount.owner_id == user.id))).all())
    if n >= carddav.MAX_ACCOUNTS:
        raise HTTPException(409, f"At most {carddav.MAX_ACCOUNTS} address books per user")
    a = CarddavAccount(
        owner_id=user.id, label=body.label, url=body.url, username=body.username, enabled=body.enabled,
        secret_ciphertext=crypto.encrypt(body.password, crypto.ctx_carddav(user.id)) if body.password else "",
    )  # fmt: skip
    db.add(a)
    await db.commit()
    return _out(a)


@router.put("/accounts/{aid}")
async def update_account(
    aid: int, body: AccountIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    a = await _own(aid, user, db)
    if urlsplit(a.url).hostname != urlsplit(body.url).hostname and not body.password:
        raise HTTPException(400, "Enter the password again when you change the server")
    moved = (a.url, a.username) != (body.url, body.username) or bool(body.password)
    a.label, a.url, a.username, a.enabled = body.label, body.url, body.username, body.enabled
    if body.password:
        a.secret_ciphertext = crypto.encrypt(body.password, crypto.ctx_carddav(a.owner_id))
    if moved:
        await carddav.clear_cards(db, a)
        a.last_error = ""
    await db.commit()
    return _out(a)


@router.delete("/accounts/{aid}", status_code=204)
async def delete_account(aid: int, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    a = await _own(aid, user, db)
    await carddav.clear_cards(db, a)  # also bumps the contacts revision
    await db.delete(a)
    await db.commit()
    carddav.forget_account(aid)
    _last_manual.pop(aid, None)
    return Response(status_code=204)


@router.post("/accounts/{aid}/sync")
async def sync_now(aid: int, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    _need_enabled()
    a = await _own(aid, user, db)
    now = time.monotonic()
    if now - _last_manual.get(a.id, -SYNC_COOLDOWN) < SYNC_COOLDOWN:
        raise HTTPException(429, "Wait a minute before syncing this address book again")
    _last_manual[a.id] = now
    a = await carddav.sync_account(db, a.id)
    return _out(a)


@router.get("/cards")
async def list_cards(
    request: Request, response: Response, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    accs = (await db.scalars(select(CarddavAccount).where(CarddavAccount.owner_id == user.id))).all()
    sig = ",".join(f"{a.id}:{a.rev}:{int(a.enabled)}:{a.label}" for a in sorted(accs, key=lambda x: x.id))
    etag = f'"{user.id}-{hashlib.sha1(sig.encode()).hexdigest()[:16]}"'
    headers = {"ETag": etag, "Cache-Control": "private, no-store"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    live = {a.id: a for a in accs if a.enabled}
    rows = await db.scalars(
        select(CarddavCard).where(CarddavCard.owner_id == user.id, CarddavCard.name != "").order_by(CarddavCard.name)
    )
    response.headers.update(headers)
    return [
        {
            "id": c.id,
            "account_id": c.account_id,
            "source": "carddav",
            "badge": live[c.account_id].label,
            "name": c.name,
            "company": c.company,
            "numbers": json.loads(c.numbers_json),
        }
        for c in rows
        if c.account_id in live
    ]
