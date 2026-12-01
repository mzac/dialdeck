import shutil

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import close_user_sockets, hash_password, revoke_provision_tokens, revoke_sessions
from ..database import get_db
from ..deps import require_admin
from ..models import CallRecord, Favorite, PushSubscription, SipProfile, User
from ..models_ops import UserTotp
from ..models_prefs import UserPrefs, UserRingtone
from . import account, ringtones
from .auth import reauth
from ..asterisk.render import endpoint_names
from ..models_shares import ProfileShare
from ..profiles import (
    detach_profile_refs,
    drop_member_refs,
    forget_web_password,
    rotate_web_passwords,
    sync_asterisk,
    upstream_states,
)
from ..sso import delete_user_auth_data
from ..schemas import UserCreate, UserOut, UserUpdate

router = APIRouter(prefix="/api/users", tags=["users"])


async def _active_admins(db: AsyncSession) -> int:
    return await db.scalar(select(func.count()).where(User.role == "admin", User.is_disabled.is_(False)))


@router.get("", response_model=list[UserOut])
async def list_users(_: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    users = (await db.scalars(select(User).order_by(User.username))).all()
    profiles = (await db.scalars(select(SipProfile).where(SipProfile.is_enabled.is_(True)))).all()
    states = await upstream_states()  # one AMI round trip for everyone
    with_totp = set((await db.scalars(select(UserTotp.user_id).where(UserTotp.enabled.is_(True)))).all())
    from ..models_passkeys import PasskeyCredential

    passkey_counts = dict(
        (await db.execute(select(PasskeyCredential.user_id, func.count()).group_by(PasskeyCredential.user_id))).all()
    )
    out = []
    for u in users:
        mine = [p for p in profiles if p.owner_id == u.id]  # owner-only: admin user manager counts a user's own lines
        o = UserOut.model_validate(u)
        o.lines_total = len(mine)
        o.totp_enabled = u.id in with_totp
        o.passkey_count = passkey_counts.get(u.id, 0)
        o.lines_registered = sum(1 for p in mine if states.get(endpoint_names(p.id)["up"]) == "Registered")
        out.append(o)
    return out


@router.post("", response_model=UserOut, status_code=201)
async def create_user(
    body: UserCreate, request: Request, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    await reauth(admin, db, body.admin_password, body.admin_totp, request)
    if await db.scalar(select(User).where(User.username == body.username)):
        raise HTTPException(409, "That username is taken")
    user = User(
        username=body.username,
        password_hash=hash_password(body.password),
        role=body.role,
        must_change_password=body.must_change_password,
    )
    db.add(user)
    await db.commit()
    return user


@router.patch("/{user_id}", response_model=UserOut)
async def update_user(
    user_id: int,
    body: UserUpdate,
    request: Request,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(404, "User not found")
    role_change = body.role is not None and body.role != user.role
    if body.password and user.id == admin.id:  # a hijacked admin session must not be able to set its own password
        raise HTTPException(400, "Change your own password under Settings (it asks for the current one)")
    if role_change or (body.password and user.id != admin.id):
        await reauth(admin, db, body.admin_password, body.admin_totp, request)
    demoting = body.role == "user" and user.role == "admin"
    disabling = body.is_disabled is True and not user.is_disabled
    if (demoting or disabling) and user.role == "admin" and await _active_admins(db) <= 1:
        raise HTTPException(400, "Keep at least one active admin")
    if body.role is not None:
        user.role = body.role
    if body.is_disabled is not None:
        user.is_disabled = body.is_disabled
        if body.is_disabled:
            user.token_version += 1
    if body.password:
        user.password_hash = hash_password(body.password)
        user.token_version += 1
        await revoke_sessions(db, user.id)
        await revoke_provision_tokens(db, user.id)  # old QR codes and invites could still sign in without it
    if body.must_change_password is not None and user.id != admin.id:
        user.must_change_password = body.must_change_password
    await db.commit()
    if body.is_disabled or body.password:  # a role change alone must not drop the user's live calls
        close_user_sockets(user.id)
        await rotate_web_passwords(db, user.id, include_shared=bool(body.is_disabled))
    if body.is_disabled:  # a disabled user keeps no shared lines (and gets none of their calls or pushes)
        gone = list(await db.scalars(select(ProfileShare.profile_id).where(ProfileShare.user_id == user.id)))
        await db.execute(delete(ProfileShare).where(ProfileShare.user_id == user.id))
        await drop_member_refs(db, user.id, gone)
        await db.commit()
    if body.is_disabled is not None:
        await sync_asterisk(db)  # disabled users' profiles stop registering
    return user


@router.delete("/{user_id}", status_code=204)
async def delete_user(user_id: int, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(404, "User not found")
    if user.id == admin.id:
        raise HTTPException(400, "You can't delete yourself")
    # like the disable path: drop the user's live calls and rotate the browser-leg credentials (incl. shared lines) so a
    # still-open device or a copied credential stops working
    close_user_sockets(user.id)
    await rotate_web_passwords(db, user.id, include_shared=True)
    own_ids = list(
        await db.scalars(select(SipProfile.id).where(SipProfile.owner_id == user.id))  # owner-only: admin user manager
    )  # owner-only: admin user manager: the deleted user's lines
    for pid in own_ids:
        forget_web_password(pid)
    await detach_profile_refs(
        db, own_ids, except_user=user.id
    )  # other users' (members') history / contacts / listings must not keep ids
    await delete_user_auth_data(db, user.id)  # TOTP secrets + SSO links (ids get reused)
    await db.execute(
        delete(SipProfile).where(SipProfile.owner_id == user.id)  # owner-only: admin user manager
    )  # owner-only: admin user manager: the deleted user's lines
    await db.execute(delete(PushSubscription).where(PushSubscription.user_id == user.id))
    await db.execute(delete(CallRecord).where(CallRecord.owner_id == user.id))
    await db.execute(delete(Favorite).where(Favorite.owner_id == user.id))
    await db.execute(delete(UserRingtone).where(UserRingtone.owner_id == user.id))
    await db.execute(delete(UserPrefs).where(UserPrefs.user_id == user.id))
    await db.delete(user)
    await db.commit()
    shutil.rmtree(ringtones.user_dir(user_id), ignore_errors=True)
    shutil.rmtree(account.avatar_dir(user_id), ignore_errors=True)
    await sync_asterisk(db)
