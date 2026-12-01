"""Shared lines (P2): admins let other users use a line they do not own. Only admins can share or unshare, and both
need the admin's own re-authentication. A member shares the line's browser leg (pN-web); nothing else opens up."""

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import close_user_sockets
from ..database import get_db
from ..deps import require_admin
from ..models import SipProfile, User
from ..models_policy import OutboundPolicy as PolicyRow
from ..models_shares import ProfileShare
from ..profiles import drop_member_refs, sync_asterisk, web_password
from .auth import reauth
from .policy import to_policy

router = APIRouter(prefix="/api/shares", tags=["shares"])


class ShareOut(BaseModel):
    profile_id: int
    profile_label: str
    owner_id: int
    owner: str
    user_id: int
    username: str


class ShareIn(BaseModel):
    profile_id: int
    user_id: int
    admin_password: str | None = Field(default=None, max_length=256)
    admin_totp: str | None = Field(default=None, max_length=16)
    # A line is rendered with its OWNER's outbound policy. Sharing it with someone whose own policy is stricter lets
    # them dial what the owner can, so that needs an explicit yes.
    override_policy: bool = False


class Reauth(BaseModel):
    admin_password: str | None = Field(default=None, max_length=256)
    admin_totp: str | None = Field(default=None, max_length=16)


async def _rows(db: AsyncSession, profile_id: int | None = None) -> list[ShareOut]:
    owner, member = User.__table__.alias("owner"), User.__table__.alias("member")
    q = (
        select(
            ProfileShare.profile_id, SipProfile.label, SipProfile.owner_id, owner.c.username, member.c.id,
            member.c.username,
        )  # fmt: skip
        .join(SipProfile, SipProfile.id == ProfileShare.profile_id)
        .join(owner, owner.c.id == SipProfile.owner_id)  # owner-only: joins a line to its owner's name
        .join(member, member.c.id == ProfileShare.user_id)
        .order_by(ProfileShare.profile_id, member.c.username)
    )
    if profile_id is not None:
        q = q.where(ProfileShare.profile_id == profile_id)
    return [
        ShareOut(profile_id=a, profile_label=b, owner_id=c, owner=d, user_id=e, username=f)
        for a, b, c, d, e, f in (await db.execute(q)).all()
    ]


@router.get("", response_model=list[ShareOut])
async def list_shares(
    profile_id: int | None = None, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    """Every share (or those of one line). Admin only."""
    return await _rows(db, profile_id)


@router.post("", response_model=ShareOut, status_code=201)
async def share_line(
    body: ShareIn, request: Request, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    await reauth(admin, db, body.admin_password, body.admin_totp, request)
    profile = await db.get(SipProfile, body.profile_id)
    user = await db.get(User, body.user_id)
    if not profile or not user:
        raise HTTPException(404, "Line or user not found")
    if user.id == profile.owner_id:  # owner-only: an owner is never a member
        raise HTTPException(400, "That user already owns this line")
    if user.is_disabled:
        raise HTTPException(400, "That user is disabled")
    if await db.scalar(
        select(ProfileShare.id).where(ProfileShare.profile_id == profile.id, ProfileShare.user_id == user.id)
    ):
        raise HTTPException(409, "Already shared with that user")
    member_policy = to_policy(await db.get(PolicyRow, user.id))
    if member_policy.enforcing and member_policy != to_policy(await db.get(PolicyRow, profile.owner_id)):
        if not body.override_policy:
            raise HTTPException(
                409,
                "policy_mismatch: this user has an outbound call policy, but a shared line follows the owner's "
                "policy, so they could dial numbers their own policy blocks. Share anyway to allow that.",
            )
    db.add(ProfileShare(profile_id=profile.id, user_id=user.id, created_by=admin.id))
    await db.commit()
    return next(r for r in await _rows(db, profile.id) if r.user_id == user.id)


@router.post("/{profile_id}/{user_id}/revoke", status_code=204)
async def unshare_line(
    profile_id: int,
    user_id: int,
    request: Request,
    body: Reauth | None = None,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Stop sharing. The line's browser-leg password is rotated, which drops every registered device (the owner's and
    the other members' browsers fetch fresh credentials on their next REGISTER), and the member's open phone sockets
    are closed right away."""
    await reauth(admin, db, body.admin_password if body else None, body.admin_totp if body else None, request)
    share = await db.scalar(
        select(ProfileShare).where(ProfileShare.profile_id == profile_id, ProfileShare.user_id == user_id)
    )
    profile = await db.get(SipProfile, profile_id)
    if not share or not profile:
        raise HTTPException(404, "Share not found")
    await db.delete(share)
    # the member's leftovers on that line: history keeps its rows but loses the line (ids are reused); buttons,
    # preferred-line contacts and a directory entry built on it go
    await drop_member_refs(db, user_id, [profile_id])
    await db.commit()
    web_password(profile, rotate=True)
    close_user_sockets(user_id)
    await sync_asterisk(db)
