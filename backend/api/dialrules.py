"""Per-account phone settings: voicemail number and dialing rules (see render.DialRules)."""

import json
import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ..asterisk.render import DialRules, validate_rules
from ..database import get_db
from ..deps import current_user, require_admin
from ..schemas import (
    ALERT_INFO_MODES,
    CID_PREFIX_RE,
    CID_PRIVACY_MODES,
    PROFILE_COLORS,
    validate_alert_info,
    validate_cid_prefix,
    validate_cid_privacy,
)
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
    alert_info: str | None = None  # off | ring | intercom
    cid_privacy: str | None = None  # none | header | prefix
    cid_prefix: str | None = Field(default=None, max_length=8)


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
    own = bool(row and row.owner_id == owner_id)
    return {
        "voicemail_number": vm,
        "dial_rules": _rules_dict(rules),
        "video": video,
        "color": color,
        "alert_info": row.alert_info if own and row.alert_info in ALERT_INFO_MODES else "off",
        "cid_privacy": row.cid_privacy if own and row.cid_privacy in CID_PRIVACY_MODES else "none",
        "cid_prefix": row.cid_prefix if own and CID_PREFIX_RE.fullmatch(row.cid_prefix or "") else "",
    }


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
    try:
        alert_info = validate_alert_info(before["alert_info"] if body.alert_info is None else body.alert_info)
        cid_privacy = validate_cid_privacy(before["cid_privacy"] if body.cid_privacy is None else body.cid_privacy)
        cid_prefix = validate_cid_prefix(before["cid_prefix"] if body.cid_prefix is None else body.cid_prefix)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    if cid_privacy == "prefix" and not cid_prefix:
        raise HTTPException(422, "Enter the prefix that hides your number (for example *67)")
    changed = (
        row.owner_id != owner_id
        or before["dial_rules"] != _rules_dict(rules)
        or before["video"] != new_video
        or before["alert_info"] != alert_info
        or before["cid_privacy"] != cid_privacy
        or before["cid_prefix"] != cid_prefix
    )
    row.owner_id = owner_id
    row.video_enabled = new_video
    row.color = color
    row.alert_info = alert_info
    row.cid_privacy = cid_privacy
    row.cid_prefix = cid_prefix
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
