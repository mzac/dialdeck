"""Admin live board (#189) and the privacy choices that limit it (#197).

The board shows only what the server already knows: registration state per line, browser registrations and which lines
have a channel up. Never a number, a name of the other party, a secret, or history. A user can hide their activity;
history metadata (no numbers) is visible to admins only for users who opted in, otherwise 404.
"""

import logging
import re

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import config
from ..asterisk.manager import asterisk
from ..asterisk.render import endpoint_names
from ..database import get_db
from ..deps import current_user, require_admin
from ..models import CallRecord, SipProfile, User
from ..models_admin import PrivacyPrefs
from ..modes import aware
from ..models_sessions import UserSession
from ..models_shares import ProfileShare
from ..profiles import upstream_states

log = logging.getLogger("dialdeck.adminboard")
router = APIRouter(tags=["adminboard"])
_CHAN = re.compile(r"^PJSIP/p(\d+)-(?:up|web)-")


async def busy_profile_ids() -> set[int]:
    """Profiles with a live call channel (from `core show channels concise`). Empty when Asterisk is off or down."""
    if not config.ASTERISK_ENABLED or not (asterisk.proc and asterisk.proc.returncode is None):
        return set()
    try:
        out = await asterisk.cli("core show channels concise", timeout=5)
    except Exception:  # noqa: BLE001
        return set()
    ids = set()
    for line in out.splitlines():
        f = line.split("!")
        m = _CHAN.match(f[0])
        # concise: Channel!Context!Exten!Priority!State!...  A pN-up leg that is only ringing is not "on a call"
        if m and len(f) > 4 and f[4] == "Up":
            ids.add(int(m.group(1)))
    return ids


async def browser_counts() -> dict[str, int]:
    if not config.ASTERISK_ENABLED:
        return {}
    return (await asterisk.status())["browsers"]


async def prefs_for(db: AsyncSession, user_id: int) -> PrivacyPrefs:
    row = await db.get(PrivacyPrefs, user_id)
    return row or PrivacyPrefs(user_id=user_id, hide_activity=False, admin_history_meta=False)


@router.get("/api/admin/board")
async def board(_: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    users = (await db.scalars(select(User).where(User.is_disabled.is_(False)).order_by(User.username))).all()
    lines = (await db.scalars(select(SipProfile).where(SipProfile.is_enabled.is_(True)))).all()
    shared_ids = set(await db.scalars(select(ProfileShare.profile_id)))
    prefs = {p.user_id: p for p in await db.scalars(select(PrivacyPrefs))}
    seen_rows = await db.execute(
        select(UserSession.user_id, func.max(UserSession.last_seen_at)).group_by(UserSession.user_id)
    )
    seen = {uid: ts for uid, ts in seen_rows.all()}
    states, browsers, busy = await upstream_states(), await browser_counts(), await busy_profile_ids()
    out = []
    for u in users:
        mine = [p for p in lines if p.owner_id == u.id]  # owner-only: the board counts a user's own lines
        names = [endpoint_names(p.id) for p in mine]
        hidden = bool(prefs.get(u.id) and prefs[u.id].hide_activity)
        row = {
            "id": u.id,
            "username": u.username,
            "display_name": u.display_name,
            "role": u.role,
            "avatar_color": u.avatar_color,
            "lines_total": len(mine),
            "lines_registered": sum(1 for n in names if states.get(n["up"]) == "Registered"),
            "hidden": hidden,
            "devices_online": None,
            "on_call": None,
            "last_seen": None,
        }
        if not hidden:
            # shared lines are left out: their contacts include members' devices, who may have hidden theirs
            row["devices_online"] = sum(
                browsers.get(endpoint_names(p.id)["web"], 0) for p in mine if p.id not in shared_ids
            )
            # calls on a shared line can't be attributed to one person: they are not shown on the owner's row
            row["on_call"] = any(p.id in busy and p.id not in shared_ids for p in mine)
            ts = seen.get(u.id)
            row["last_seen"] = aware(ts).isoformat() if ts else None
        out.append(row)
    return {"users": out, "asterisk": bool(config.ASTERISK_ENABLED)}


@router.get("/api/admin/users/{user_id}/history-meta")
async def history_meta(
    user_id: int,
    limit: int = Query(50, ge=1, le=200),
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Time, direction, duration, outcome and line of a user's calls. No numbers, names, notes or tags. 404 unless that
    user turned this on (the same answer as for an unknown user, so it can't be probed)."""
    user = await db.get(User, user_id)
    prefs = await db.get(PrivacyPrefs, user_id)
    if not user or not prefs or not prefs.admin_history_meta:
        raise HTTPException(404, "Not found")
    log.info("admin %s read the call history metadata of user %s", admin.username, user.username)
    rows = (
        await db.scalars(
            select(CallRecord)
            .where(CallRecord.owner_id == user_id)
            # only calls on the user's own lines, not their copies of calls on a line someone else owns
            .where(CallRecord.profile_id.in_(select(SipProfile.id).where(SipProfile.owner_id == user_id)))  # owner-only
            .order_by(CallRecord.started_at.desc())
            .limit(limit)
        )
    ).all()
    mine = await db.scalars(select(SipProfile).where(SipProfile.owner_id == user_id))  # owner-only: that user's lines
    labels = {p.id: p.label for p in mine}
    return [
        {
            "started_at": aware(r.started_at).isoformat(),
            "direction": r.direction,
            "disposition": r.disposition,
            "duration": int((r.ended_at - r.answered_at).total_seconds()) if r.ended_at and r.answered_at else 0,
            "line": labels.get(r.profile_id or 0, ""),
        }
        for r in rows
    ]


class PrivacyIn(BaseModel):
    hide_activity: bool | None = None
    admin_history_meta: bool | None = None


def _privacy_out(p: PrivacyPrefs) -> dict:
    return {"hide_activity": bool(p.hide_activity), "admin_history_meta": bool(p.admin_history_meta)}


@router.get("/api/me/privacy")
async def get_privacy(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    return _privacy_out(await prefs_for(db, user.id))


@router.put("/api/me/privacy")
async def put_privacy(body: PrivacyIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    row = await db.get(PrivacyPrefs, user.id)
    if not row:
        row = PrivacyPrefs(user_id=user.id, hide_activity=False, admin_history_meta=False)
        db.add(row)
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(row, k, v)
    await db.commit()
    return _privacy_out(row)
