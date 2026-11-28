"""Per-account phone settings: voicemail number and dialing rules (see render.DialRules)."""

import json
import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ..asterisk.render import DialRules, validate_rules
from ..database import get_db
from ..deps import current_user, require_admin
from ..models import ProfileSettings, SipProfile, User
from ..profiles import sync_asterisk

router = APIRouter(prefix="/api/profiles", tags=["settings"])
admin_router = APIRouter(prefix="/api/users/{user_id}/profiles", tags=["settings"])

_VM_RE = re.compile(r"^[0-9*#+]{0,20}$")


class SettingsIn(BaseModel):
    voicemail_number: str = Field(default="", max_length=20)
    dial_rules: dict = Field(default_factory=dict)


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
    return {"voicemail_number": vm, "dial_rules": _rules_dict(rules)}


async def _load(db: AsyncSession, owner_id: int, profile_id: int) -> dict:
    profile = await db.get(SipProfile, profile_id)
    if not profile or profile.owner_id != owner_id:
        raise HTTPException(404, "Account not found")
    return settings_out(await db.get(ProfileSettings, profile_id), owner_id)


async def _save(db: AsyncSession, owner_id: int, profile_id: int, body: SettingsIn) -> dict:
    profile = await db.get(SipProfile, profile_id)
    if not profile or profile.owner_id != owner_id:
        raise HTTPException(404, "Account not found")
    if not _VM_RE.match(body.voicemail_number):
        raise HTTPException(422, "Voicemail number may only contain digits, *, # and +")
    try:
        rules = validate_rules(body.dial_rules)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    row = await db.get(ProfileSettings, profile_id)
    if row is None:
        row = ProfileSettings(profile_id=profile_id, owner_id=owner_id)
        db.add(row)
    changed = row.owner_id != owner_id or settings_out(row, owner_id)["dial_rules"] != _rules_dict(rules)
    row.owner_id = owner_id
    row.voicemail_number = body.voicemail_number
    row.dial_rules_json = json.dumps(_rules_dict(rules))
    await db.commit()
    out = settings_out(row, owner_id)
    if changed:  # dial rules live in the generated dialplan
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
