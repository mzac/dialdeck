from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import push
from ..database import get_db
from ..deps import current_user
from ..config import ASTERISK_ENABLED
from ..models import PushSubscription, SipProfile, User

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
async def subscribe(body: SubscriptionIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    try:  # reject garbage keys now rather than at the first incoming call
        push.encrypt(b"x", body.keys.p256dh, body.keys.auth)
    except Exception:  # noqa: BLE001
        raise HTTPException(422, "Invalid subscription keys") from None
    sub = await db.scalar(select(PushSubscription).where(PushSubscription.endpoint == body.endpoint))
    if not sub:
        sub = PushSubscription(endpoint=body.endpoint)
        db.add(sub)
    sub.user_id, sub.p256dh, sub.auth = user.id, body.keys.p256dh, body.keys.auth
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
    profile = await db.get(SipProfile, body.profile)
    if not profile or profile.owner_id != user.id:
        raise HTTPException(404, "Account not found")
    return {"declined": await push.decline(profile.id, body.uid) if ASTERISK_ENABLED else False}
