"""Signed-in devices: list, rename, remote sign-out, push health and the new-sign-in banner (batch E1)."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import config, push
from ..auth import current_sid, lifetime_hours, revoke_sessions
from ..database import get_db
from ..deps import current_user
from ..models import PushSubscription, User
from ..models_sessions import PushHealth, UserSession, aware, ua_parts, ua_summary

router = APIRouter(prefix="/api/devices", tags=["devices"])

FAILING_AFTER = 2  # consecutive push failures before the UI warns


def _iso(dt: datetime | None) -> str | None:
    dt = aware(dt)
    return dt.isoformat() if dt else None


def _push_state(session: UserSession, sub: PushSubscription | None, health: PushHealth | None) -> dict:
    if sub is None:
        return {"status": "expired" if session.push_expired_at else "none", "expired_at": _iso(session.push_expired_at)}
    failing = bool(health and (health.fail_count or 0) >= FAILING_AFTER)
    return {
        "status": "failing" if failing else "ok",
        "last_ok_at": _iso(health.last_ok_at) if health else None,
        "failing_since": _iso(health.failing_since) if health and failing else None,
        "last_error": health.last_error if health and failing else "",
        "last_status": health.last_status if health else None,
        "fail_count": health.fail_count if health else 0,
    }


def _device(s: UserSession, me: str | None, sub, health) -> dict:
    browser, os_ = ua_parts(s.user_agent)
    summary = ua_summary(s.user_agent)
    return {
        "id": s.id,
        "name": s.label or summary,
        "label": s.label,
        "browser": browser,
        "os": os_,
        "summary": summary,
        "created_at": _iso(s.created_at),
        "last_seen_at": _iso(s.last_seen_at),
        "current": s.id == me,
        "remembered": bool(s.remembered),
        "remembered_days": lifetime_hours(True) // 24 if s.remembered and config.REMEMBER_ME_ENABLED else None,
        "push": _push_state(s, sub, health),
    }


async def _own(db: AsyncSession, user: User, sid: str) -> UserSession:
    row = await db.get(UserSession, sid)
    if not row or row.user_id != user.id or row.revoked:
        raise HTTPException(404, "Device not found")
    return row


@router.get("")
async def list_devices(request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Own devices, this one first. `current` is null for an older (pre-device-list) session."""
    me = current_sid(request)
    sessions = (
        await db.scalars(select(UserSession).where(UserSession.user_id == user.id, UserSession.revoked.is_(False)))
    ).all()
    rows = (
        await db.execute(
            select(PushSubscription, PushHealth)
            .join(PushHealth, PushHealth.subscription_id == PushSubscription.id)
            .where(PushSubscription.user_id == user.id, PushHealth.session_id.is_not(None))
        )
    ).all()
    by_sid = {h.session_id: (sub, h) for sub, h in rows}
    devices = [_device(s, me, *by_sid.get(s.id, (None, None))) for s in sessions]
    devices.sort(key=lambda d: d["last_seen_at"] or "", reverse=True)
    devices.sort(key=lambda d: not d["current"])
    return {"current": me if any(d["current"] for d in devices) else None, "devices": devices}


class RenameIn(BaseModel):
    label: str = Field(max_length=64)


@router.patch("/{sid}")
async def rename(sid: str, body: RenameIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    row = await _own(db, user, sid)
    row.label = "".join(c for c in body.label if ord(c) >= 32).strip()
    await db.commit()
    return {"ok": True, "name": row.label or ua_summary(row.user_agent)}


@router.delete("/{sid}")
async def revoke(sid: str, request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Sign one device out: its cookie stops working (API and phone WebSocket) and its push subscription is removed."""
    await _own(db, user, sid)
    if sid == current_sid(request):
        raise HTTPException(400, "This is the device you are using. Use Sign out instead.")
    await revoke_sessions(db, user.id, only=sid)
    await db.commit()
    return {"ok": True}


@router.post("/{sid}/test")
async def test_push(sid: str, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    await _own(db, user, sid)
    res = await push.send_to_session(user.id, sid, {"type": "test"}, ttl=60)
    if res is None:
        raise HTTPException(404, "This device has no push subscription. Turn notifications on there first.")
    ok, status = res
    return {"delivered": ok, "status": status}


@router.get("/alerts/new")
async def new_signins(request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Other devices that signed in since this device last dismissed the banner."""
    sid = current_sid(request)
    me = await db.get(UserSession, sid) if sid else None
    if not me or me.user_id != user.id or me.revoked:
        return {"new": []}
    rows = (
        await db.scalars(
            select(UserSession)
            .where(
                UserSession.user_id == user.id,
                UserSession.revoked.is_(False),
                UserSession.id != me.id,
                UserSession.created_at > me.alerts_seen_at,
            )
            .order_by(UserSession.created_at.desc())
            .limit(5)
        )
    ).all()
    return {
        "new": [
            {"id": r.id, "name": r.label or ua_summary(r.user_agent), "created_at": _iso(r.created_at)} for r in rows
        ]
    }


@router.post("/alerts/ack")
async def ack_signins(request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    sid = current_sid(request)
    me = await db.get(UserSession, sid) if sid else None
    if me and me.user_id == user.id and not me.revoked:
        me.alerts_seen_at = datetime.now(timezone.utc)
        await db.commit()
    return {"ok": True}
