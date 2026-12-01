from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import push
from ..database import get_db
from ..auth import current_sid
from ..deps import current_user
from ..config import ASTERISK_ENABLED
from ..models import PushSubscription, SipProfile, User
from ..models_sessions import PushHealth, UserSession
from ..profiles import accessible_profile

router = APIRouter(prefix="/api/push", tags=["push"])


class Keys(BaseModel):
    p256dh: str = Field(max_length=200)
    auth: str = Field(max_length=100)


class SubscriptionIn(BaseModel):
    endpoint: str = Field(max_length=1000, pattern=r"^https://")
    keys: Keys


class EndpointIn(BaseModel):
    endpoint: str = Field(max_length=1000)


@router.get("/key")
async def key(_: User = Depends(current_user)):
    return {"public_key": push.public_key_b64()}


@router.post("/subscribe")
async def subscribe(
    body: SubscriptionIn, request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    if not push.endpoint_allowed(body.endpoint):
        raise HTTPException(400, "That push service is not on the allowed list (see Allowed push services in Settings)")
    try:  # reject garbage keys now rather than at the first incoming call
        push.encrypt(b"x", body.keys.p256dh, body.keys.auth)
    except Exception:  # noqa: BLE001
        raise HTTPException(422, "Invalid subscription keys") from None
    sub = await db.scalar(select(PushSubscription).where(PushSubscription.endpoint == body.endpoint))
    if not sub:
        sub = PushSubscription(endpoint=body.endpoint)
        db.add(sub)
    elif sub.user_id != user.id:
        # An endpoint is a capability URL for one browser. Taking it over is fine on a shared device after the previous
        # user signed out (their session is gone), but not while that user still has a live session on it.
        owner_live = await db.scalar(
            select(UserSession.id)
            .join(PushHealth, PushHealth.session_id == UserSession.id)
            .where(
                PushHealth.subscription_id == sub.id,
                UserSession.user_id == sub.user_id,
                UserSession.revoked.is_(False),
            )
            .limit(1)
        )
        if owner_live:
            raise HTTPException(409, "That device is registered to another signed-in user")
    sub.user_id, sub.p256dh, sub.auth = user.id, body.keys.p256dh, body.keys.auth
    await db.flush()
    # Bind it to this device's session (so Devices shows its health and signing the device out removes it).
    sid = current_sid(request)
    session = await db.get(UserSession, sid) if sid else None
    if session and (session.user_id != user.id or session.revoked):
        session = None
    health = await db.get(PushHealth, sub.id)
    if health is None:
        health = PushHealth(subscription_id=sub.id, fail_count=0)
        db.add(health)
    health.session_id = session.id if session else None
    health.fail_count, health.failing_since, health.last_error = 0, None, ""
    if session:
        session.push_expired_at = None
    await db.commit()
    return {"ok": True}


@router.post("/unsubscribe")
async def unsubscribe(body: EndpointIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    await db.execute(
        delete(PushSubscription).where(PushSubscription.endpoint == body.endpoint, PushSubscription.user_id == user.id)
    )
    await db.commit()
    return {"ok": True}


@router.post("/test")
async def test(user: User = Depends(current_user)):
    n = await push.send_to_user(user.id, {"type": "test"}, ttl=60)
    if n == 0:
        raise HTTPException(404, "No device accepted the notification. Enable notifications on this device first.")
    return {"delivered": n}


class DeclineIn(BaseModel):
    profile: int
    uid: str = Field(default="", max_length=64)


@router.post("/decline")
async def decline(body: DeclineIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """The "Decline" button on the call notification: hang up the caller still waiting for this profile's phone."""
    try:
        profile = await accessible_profile(db, user, body.profile)  # owner or shared member
    except HTTPException:
        raise HTTPException(404, "Account not found") from None
    return {"declined": await push.decline(profile.id, body.uid) if ASTERISK_ENABLED else False}
