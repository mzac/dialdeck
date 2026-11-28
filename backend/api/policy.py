"""Outbound call policy: admins set it per user; users can read (only) their own.

Enforcement lives in the generated dialplan (render.render_profile_dialplan); this module stores and validates.
Admin routes use require_admin (403 for non-admins). Unknown user ids are 404.
"""

import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from ..asterisk.render import DEFAULT_EMERGENCY, OutboundPolicy, validate_policy
from ..database import get_db
from ..deps import current_user, require_admin
from ..models import User
from ..models_policy import OutboundPolicy as PolicyRow
from ..profiles import sync_asterisk
from ..schemas import PolicyIn

router = APIRouter(tags=["policy"])

PRESETS = {
    "international": {
        "label": "Block international",
        "mode": "blocklist",
        "blocked_prefixes": ["+", "00", "011"],
    },
    "premium": {
        "label": "Block premium numbers",
        "mode": "blocklist",
        "blocked_prefixes": ["1900", "0900", "09xx"],  # edit to match your country's premium ranges
    },
    "child": {"label": "Allow-list only (child)", "mode": "allowlist", "allow_numbers": []},
}


def to_policy(row: PolicyRow | None) -> OutboundPolicy:
    """Stored row to a validated policy. An unreadable row falls back to open."""
    if row is None:
        return OutboundPolicy()
    try:
        return validate_policy(
            {
                "mode": row.mode,
                "allow_numbers": json.loads(row.allow_numbers or "[]"),
                "blocked_prefixes": json.loads(row.blocked_prefixes or "[]"),
                "emergency_numbers": json.loads(row.emergency_numbers or "null") or list(DEFAULT_EMERGENCY),
            }
        )
    except (ValueError, TypeError):
        return OutboundPolicy()


def policy_out(pol: OutboundPolicy) -> dict:
    return {
        "mode": pol.mode,
        "allow_numbers": list(pol.allow_numbers),
        "blocked_prefixes": list(pol.blocked_prefixes),
        "emergency_numbers": list(pol.emergency_numbers),
        "restricted": pol.enforcing,
    }


@router.get("/api/policy")
async def my_policy(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Read-only view of the signed-in user's own restrictions (for the notice in More and the emergency sheet)."""
    return policy_out(to_policy(await db.get(PolicyRow, user.id)))


@router.get("/api/policy/presets")
async def presets(_: User = Depends(current_user)):
    return {"presets": PRESETS, "emergency_default": list(DEFAULT_EMERGENCY)}


@router.get("/api/users/{user_id}/policy")
async def get_policy(user_id: int, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    if not await db.get(User, user_id):
        raise HTTPException(404, "User not found")
    return policy_out(to_policy(await db.get(PolicyRow, user_id)))


@router.put("/api/users/{user_id}/policy")
async def put_policy(
    user_id: int, body: PolicyIn, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    if not await db.get(User, user_id):
        raise HTTPException(404, "User not found")
    try:
        pol = validate_policy(body.model_dump())
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    row = await db.get(PolicyRow, user_id) or PolicyRow(user_id=user_id)
    row.mode = pol.mode
    row.allow_numbers = json.dumps(list(pol.allow_numbers))
    row.blocked_prefixes = json.dumps(list(pol.blocked_prefixes))
    row.emergency_numbers = json.dumps(list(pol.emergency_numbers))
    db.add(row)
    await db.commit()
    out = policy_out(pol)
    err = await sync_asterisk(db)
    if err:
        out["sync_error"] = err
    return out
