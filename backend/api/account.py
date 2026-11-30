"""Self-service account (P1): display name + avatar (#190), portable UI settings (#191), export / import (#192).

Everything here acts on the signed-in user only: no id in any path, so there is no other user's row to reach."""

import json
import os
import re
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from .. import accountio, config
from ..database import get_db
from ..deps import current_user
from ..models import User
from ..models_uiprefs import UserUiPrefs
from .screening import schedule_sync

router = APIRouter(prefix="/api/account", tags=["account"])
AVATAR_MAX = 256 * 1024
AVATAR_KINDS = {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp", "gif": "image/gif"}
DECLARED = {"image/png": "png", "image/jpeg": "jpg", "image/jpg": "jpg", "image/webp": "webp", "image/gif": "gif"}
COLOR_RE = re.compile(r"^(|#[0-9a-fA-F]{6})$")


def sniff_image(head: bytes) -> str | None:
    """Image kind from the magic bytes, or None. SVG is deliberately not accepted (it can carry script)."""
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if head[:3] == b"\xff\xd8\xff":
        return "jpg"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    return None


def avatar_dir(user_id: int) -> Path:
    return config.DATA_DIR / "avatars" / str(int(user_id))


async def read_capped(request: Request, limit: int, what: str) -> bytes:
    """The raw request body; refuses (413) as soon as it passes `limit`, before anything is parsed."""
    try:
        declared = int(request.headers.get("content-length", "0"))
    except ValueError:
        declared = 0
    if declared > limit:
        raise HTTPException(413, f"{what} is too large")
    buf = bytearray()
    async for chunk in request.stream():
        buf += chunk
        if len(buf) > limit:
            raise HTTPException(413, f"{what} is too large")
    return bytes(buf)


def _account_out(u: User) -> dict:
    return {
        "username": u.username,
        "display_name": u.display_name,
        "avatar_color": u.avatar_color,
        "avatar_url": f"/api/account/avatar?v={Path(u.avatar_file).stem}" if u.avatar_file else "",
    }


class AccountIn(BaseModel):
    display_name: str | None = Field(default=None, max_length=80)
    avatar_color: str | None = None

    @field_validator("display_name")
    @classmethod
    def _dn(cls, v: str | None) -> str | None:
        if v is None:
            return v
        v = v.strip()
        if any(ord(c) < 32 for c in v):
            raise ValueError("no control characters")
        return v

    @field_validator("avatar_color")
    @classmethod
    def _color(cls, v: str | None) -> str | None:
        if v is not None and not COLOR_RE.fullmatch(v):
            raise ValueError("use a colour like #3b82f6")
        return v.lower() if v else v


@router.get("")
async def get_account(user: User = Depends(current_user)):
    return _account_out(user)


@router.put("")
async def put_account(body: AccountIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    if body.display_name is not None:
        user.display_name = body.display_name
    if body.avatar_color is not None:
        user.avatar_color = body.avatar_color
    await db.commit()
    return _account_out(user)


@router.post("/avatar")
async def upload_avatar(request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    declared = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
    kind = DECLARED.get(declared)
    if not kind:
        raise HTTPException(415, "Use a PNG, JPEG, WebP or GIF image")
    data = await read_capped(request, AVATAR_MAX, "The image (256 KB max)")
    if not data:
        raise HTTPException(400, "Empty file")
    if sniff_image(data[:16]) != kind:
        raise HTTPException(400, "The file isn't really that type of image")
    stored = f"{uuid.uuid4().hex}.{kind}"
    d = avatar_dir(user.id)
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(d / stored, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    old = user.avatar_file
    user.avatar_file, user.avatar_mime = stored, AVATAR_KINDS[kind]
    try:
        await db.commit()
    except BaseException:
        (d / stored).unlink(missing_ok=True)
        raise
    if old:
        (d / Path(old).name).unlink(missing_ok=True)
    return _account_out(user)


@router.get("/avatar")
async def get_avatar(user: User = Depends(current_user)):
    path = avatar_dir(user.id) / Path(user.avatar_file).name if user.avatar_file else None
    if not path or not path.is_file():
        raise HTTPException(404, "No picture")
    return FileResponse(
        path,
        media_type=user.avatar_mime or "application/octet-stream",
        headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": "inline",
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "Cache-Control": "private, max-age=86400",
        },
    )


@router.delete("/avatar", status_code=204)
async def delete_avatar(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    if user.avatar_file:
        (avatar_dir(user.id) / Path(user.avatar_file).name).unlink(missing_ok=True)
    user.avatar_file = user.avatar_mime = ""
    await db.commit()


# ---- portable UI settings --------------------------------------------------------------------------------------------


class UiPrefsIn(BaseModel):
    data: dict
    base: int = Field(default=0, ge=0)  # the updated_at this browser last saw; the server's clock stamps the write


async def _ui_out(row: UserUiPrefs | None, applied: bool = True) -> dict:
    try:
        data = json.loads(row.json) if row else {}
    except ValueError:
        data = {}
    return {"data": data, "updated_at": row.updated_at if row else 0, "applied": applied}


@router.get("/ui-prefs")
async def get_ui_prefs(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    return await _ui_out(await db.get(UserUiPrefs, user.id))


@router.put("/ui-prefs")
async def put_ui_prefs(body: UiPrefsIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Last write wins on the SERVER clock. A writer that has not seen the latest copy (`base` older than the stored
    `updated_at`) gets 409 with the current copy and must merge or pull before writing again."""
    try:
        data = accountio.validate_ui_prefs(body.data)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    row = await db.get(UserUiPrefs, user.id)
    if row is not None and body.base < row.updated_at:
        out = await _ui_out(row, applied=False)
        return JSONResponse({**out, "detail": "Newer settings exist"}, status_code=409)
    if row is None:
        row = UserUiPrefs(user_id=user.id)
        db.add(row)
    row.json = json.dumps(data, separators=(",", ":"))
    row.updated_at = max(accountio.now_ms(), (row.updated_at or 0) + 1)
    await db.commit()
    return await _ui_out(row)


# ---- export / import -------------------------------------------------------------------------------------------------


@router.get("/export")
async def export_account(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    doc = await accountio.build_export(db, user)
    return JSONResponse(
        doc,
        headers={"Content-Disposition": 'attachment; filename="dialdeck-export.json"', "Cache-Control": "no-store"},
    )


@router.post("/import")
async def import_account(
    request: Request, apply: bool = False, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    """Raw JSON body (<= 5 MB, checked while reading). `apply=false` only reports counts; `apply=true` merges."""
    raw = await read_capped(request, accountio.MAX_IMPORT_BYTES, "The file (5 MB max)")
    try:
        doc = accountio.parse_document(raw)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    result = await accountio.run_import(db, user, doc, apply)
    if apply and result["changed"]:
        schedule_sync()  # screening, favorites and contacts feed the dialplan
    return result
