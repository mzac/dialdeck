"""Per-account phone settings: voicemail number and dialing rules (see render.DialRules)."""

import json
import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ..asterisk.render import DialRules, validate_rules
from ..database import get_db
from ..deps import current_user, require_admin
from ..schemas import PROFILE_COLORS
from ..models import ProfileSettings, SipProfile, User
from ..profiles import sync_asterisk

router = APIRouter(prefix="/api/profiles", tags=["settings"])
admin_router = APIRouter(prefix="/api/users/{user_id}/profiles", tags=["settings"])

_VM_RE = re.compile(r"^[0-9*#+]{0,20}$")


class SettingsIn(BaseModel):
    # A field left out (None) keeps its stored value, so the video toggle can save on its own.
    voicemail_number: str | None = Field(default=None, max_length=20)
    dial_rules: dict | None = None
    video: bool | None = None
    color: str | None = None


def _rules_dict(r: DialRules) -> dict:
    return {
        "plus_replacement": r.plus_replacement,
        "strip_country_code": r.strip_country_code,
        "outside_line_prefix": r.outside_line_prefix,
        "min_length_for_prefix": r.min_length_for_prefix,
    }


def settings_out(row: ProfileSettings | None, owner_id: int) -> dict:
    rules = DialRules()
    if row and row.owner_id == owner_id and row.dial_rules_json:
        try:
            rules = validate_rules(json.loads(row.dial_rules_json))
        except ValueError:
            pass
    vm = row.voicemail_number if row and row.owner_id == owner_id else ""
    video = bool(row and row.owner_id == owner_id and row.video_enabled)
    color = row.color if row and row.owner_id == owner_id and row.color in PROFILE_COLORS else ""
    return {"voicemail_number": vm, "dial_rules": _rules_dict(rules), "video": video, "color": color}


async def _load(db: AsyncSession, owner_id: int, profile_id: int) -> dict:
    profile = await db.get(SipProfile, profile_id)
    if not profile or profile.owner_id != owner_id:
        raise HTTPException(404, "Account not found")
    return settings_out(await db.get(ProfileSettings, profile_id), owner_id)


async def _save(db: AsyncSession, owner_id: int, profile_id: int, body: SettingsIn) -> dict:
    profile = await db.get(SipProfile, profile_id)
    if not profile or profile.owner_id != owner_id:
        raise HTTPException(404, "Account not found")
    row = await db.get(ProfileSettings, profile_id)
    before = settings_out(row, owner_id)
    voicemail = before["voicemail_number"] if body.voicemail_number is None else body.voicemail_number
    if not _VM_RE.match(voicemail):
        raise HTTPException(422, "Voicemail number may only contain digits, *, # and +")
    try:
        rules = validate_rules(before["dial_rules"] if body.dial_rules is None else body.dial_rules)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    if row is None:
        row = ProfileSettings(profile_id=profile_id, owner_id=owner_id)
        db.add(row)
    new_video = before["video"] if body.video is None else body.video
    color = before["color"] if body.color is None else body.color
    if color and color not in PROFILE_COLORS:
        raise HTTPException(422, "Unknown line colour")
    changed = row.owner_id != owner_id or before["dial_rules"] != _rules_dict(rules) or before["video"] != new_video
    row.owner_id = owner_id
    row.video_enabled = new_video
    row.color = color
    row.voicemail_number = voicemail
    row.dial_rules_json = json.dumps(_rules_dict(rules))
    await db.commit()
    out = settings_out(row, owner_id)
    if changed:  # dial rules and video codecs live in the generated config
        err = await sync_asterisk(db)
        if err:
            out["sync_error"] = err
    return out


@router.get("/{profile_id}/settings")
async def get_settings(profile_id: int, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    return await _load(db, user.id, profile_id)


@router.put("/{profile_id}/settings")
async def put_settings(
    profile_id: int, body: SettingsIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    return await _save(db, user.id, profile_id, body)


@admin_router.get("/{profile_id}/settings")
async def admin_get_settings(
    user_id: int, profile_id: int, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    return await _load(db, user_id, profile_id)


@admin_router.put("/{profile_id}/settings")
async def admin_put_settings(
    user_id: int,
    profile_id: int,
    body: SettingsIn,
    _: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    return await _save(db, user_id, profile_id, body)
