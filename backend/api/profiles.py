from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .. import config, crypto, push, sipsrv
from ..asterisk.manager import asterisk
from ..asterisk.render import BROWSER_DOMAIN, endpoint_names
from ..database import get_db
from ..deps import current_user, require_admin
from ..models_paging import PageButton
from ..models import ProfileSettings, SipProfile, User
from ..models_shares import ProfileShare
from ..profiles import (
    LineOut,
    accessible_profile,
    detach_profile_refs,
    forget_web_password,
    outs,
    outs_for,
    registration,
    sync_asterisk,
    video_enabled,
    web_password,
)
from ..schemas import ProfileCreate, ProfileOut, ProfileUpdate

router = APIRouter(prefix="/api/profiles", tags=["profiles"])


async def _clear_other_defaults(db: AsyncSession, user: User, keep_id: int) -> None:
    await db.execute(
        update(SipProfile)  # owner-only: your own default line
        .where(SipProfile.owner_id == user.id, SipProfile.id != keep_id)  # owner-only: the user's own default line
        .values(is_default=False)
    )


def _apply(p: SipProfile, body: ProfileCreate | ProfileUpdate) -> None:
    for field in (
        "label", "is_default", "is_enabled", "server_host", "transport",
        "username", "auth_username", "domain", "display_name", "expiry",
    ):  # fmt: skip
        setattr(p, field, getattr(body, field))
    p.server_port = body.server_port or 5060
    p.server_port_explicit = body.server_port is not None
    p.codecs = ",".join(body.codecs)
    if body.password:
        p.secret_ciphertext = crypto.encrypt(body.password, crypto.ctx_profile(p.owner_id))


async def _save(p: SipProfile, user: User, db: AsyncSession) -> dict:
    await db.flush()
    count = len((await db.scalars(select(SipProfile.id).where(SipProfile.owner_id == user.id))).all())  # owner-only
    if p.is_default or count == 1:
        p.is_default = True
        await _clear_other_defaults(db, user, p.id)
    await db.commit()
    web_password(p, rotate=True)  # new/changed account: the browser leg gets a fresh credential
    error = await sync_asterisk(db)
    return {**(await outs(db, [p]))[0].model_dump(), "apply_error": error}


@router.get("", response_model=list[LineOut])
async def list_profiles(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Your own lines (full view) plus the lines an admin shared with you (`shared: true`, reduced view)."""
    shared = select(ProfileShare.profile_id).where(ProfileShare.user_id == user.id)
    rows = await db.scalars(
        select(SipProfile)  # owner-only: plus the shared ones
        .where(
            (SipProfile.owner_id == user.id) | SipProfile.id.in_(shared)  # owner-only: own lines plus shared ones
        )  # owner-only: own lines plus shared ones (the OR)
        .order_by(SipProfile.id)
    )
    return await outs_for(db, user, rows)


async def _create(body: ProfileCreate, owner: User, db: AsyncSession) -> dict:
    p = SipProfile(owner_id=owner.id)
    _apply(p, body)
    db.add(p)
    return await _save(p, owner, db)


async def _delete(p: SipProfile, owner: User, db: AsyncSession) -> None:
    was_default = p.is_default
    # profile ids can be reused by SQLite: detach history so it never points at a future profile
    await detach_profile_refs(db, [p.id])  # every user's history / preferred line / directory entry, members included
    await db.execute(delete(ProfileSettings).where(ProfileSettings.profile_id == p.id))
    await db.execute(delete(ProfileShare).where(ProfileShare.profile_id == p.id))  # ids are reused
    await db.execute(delete(PageButton).where(PageButton.profile_id == p.id))
    await db.delete(p)
    await db.flush()
    if was_default:
        nxt = await db.scalar(
            select(SipProfile)
            .where(SipProfile.owner_id == owner.id)  # owner-only: admin view of one user's lines
            .order_by(SipProfile.id)  # owner-only: admin view of one user's lines
        )  # owner-only
        if nxt:
            nxt.is_default = True
    await db.commit()
    forget_web_password(p.id)
    asterisk.forget_profile(p.id)
    push.forget_profile(p.id)
    sipsrv.forget(p.id)
    await sync_asterisk(db)


@router.post("", status_code=201)
async def create_profile(body: ProfileCreate, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    return await _create(body, user, db)


@router.get("/{profile_id}", response_model=LineOut)
async def get_profile(profile_id: int, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    return (await outs_for(db, user, [await accessible_profile(db, user, profile_id)]))[0]


@router.put("/{profile_id}")
async def update_profile(
    profile_id: int, body: ProfileUpdate, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    p = await accessible_profile(db, user, profile_id, write=True)  # members can't edit
    _apply(p, body)
    return await _save(p, user, db)


@router.post("/{profile_id}/default")
async def set_default_profile(profile_id: int, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Make this line the server-side default (`is_default`). Owner only: the flag lives on the line, so a member of a
    shared line has none of their own (404, like any line that isn't yours to change). Exactly one default per owner."""
    p = await accessible_profile(db, user, profile_id, write=True)
    p.is_default = True
    await _clear_other_defaults(db, user, p.id)
    await db.commit()
    return {"id": p.id, "is_default": True}


@router.delete("/{profile_id}", status_code=204)
async def delete_profile(profile_id: int, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    await _delete(await accessible_profile(db, user, profile_id, write=True), user, db)


@router.get("/{profile_id}/registration")
async def get_registration(profile_id: int, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    return await registration(await accessible_profile(db, user, profile_id))


@router.get("/{profile_id}/webrtc")
async def webrtc_session(profile_id: int, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """What the browser needs to register its WebRTC leg. Never the upstream SIP password."""
    p = await accessible_profile(db, user, profile_id)  # a member gets the SAME pN-web leg as the owner
    if not p.is_enabled:
        raise HTTPException(409, "This profile is disabled")
    ice = []
    if config.STUN_URL:
        ice.append({"urls": config.STUN_URL})
    if config.TURN_URL:
        ice.append({"urls": config.TURN_URL, "username": config.TURN_USERNAME, "credential": config.TURN_PASSWORD})
    names = endpoint_names(p.id)
    is_owner = p.owner_id == user.id  # owner-only: only decides how much of the identity to show, not access
    return {
        "ws_path": config.under_base("/ws-sip"),
        "username": names["web"],
        "password": web_password(p),
        "domain": BROWSER_DOMAIN,
        "display_name": (p.display_name or p.username) if is_owner else (p.display_name or p.label),
        "ice_servers": ice,
        "video": await video_enabled(db, p),
    }


# ---- admin: manage another user's SIP accounts ---------------------------------------------

admin_router = APIRouter(prefix="/api/users/{user_id}/profiles", tags=["admin"])


async def _target(user_id: int, db: AsyncSession) -> User:
    owner = await db.get(User, user_id)
    if not owner:
        raise HTTPException(404, "User not found")
    return owner


@admin_router.get("", response_model=list[ProfileOut])
async def admin_list(user_id: int, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    owner = await _target(user_id, db)
    rows = await db.scalars(
        select(SipProfile).where(SipProfile.owner_id == owner.id).order_by(SipProfile.id)  # owner-only: admin view
    )
    return await outs(db, rows)


@admin_router.post("", status_code=201)
async def admin_create(
    user_id: int, body: ProfileCreate, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    return await _create(body, await _target(user_id, db), db)


@admin_router.put("/{profile_id}")
async def admin_update(
    user_id: int,
    profile_id: int,
    body: ProfileUpdate,
    _: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    owner = await _target(user_id, db)
    p = await accessible_profile(db, owner, profile_id, write=True)
    _apply(p, body)
    return await _save(p, owner, db)


@admin_router.get("/{profile_id}/registration")
async def admin_registration(
    user_id: int, profile_id: int, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    owner = await _target(user_id, db)
    return await registration(await accessible_profile(db, owner, profile_id, write=True))


@admin_router.delete("/{profile_id}", status_code=204)
async def admin_delete(
    user_id: int, profile_id: int, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    owner = await _target(user_id, db)
    await _delete(await accessible_profile(db, owner, profile_id, write=True), owner, db)


def _srv_out(pid: int) -> dict | None:
    t = sipsrv.found(pid)
    return {"target": t.target or t.ip, "port": t.port} if t else None


status_router = APIRouter(prefix="/api/status", tags=["status"])


@status_router.get("")
async def status(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Asterisk state plus upstream/browser registration for your profiles (all profiles for admins)."""
    st = (
        await asterisk.status() if config.ASTERISK_ENABLED else {"asterisk": "disabled", "upstream": {}, "browsers": {}}
    )
    q = (
        select(SipProfile, User.username)
        .join(User, User.id == SipProfile.owner_id)  # owner-only: join
        .order_by(SipProfile.id)  # owner-only: joins a line to its owner's name
    )  # owner-only: joins a line to its owner's name
    if user.role != "admin":
        shared = select(ProfileShare.profile_id).where(ProfileShare.user_id == user.id)
        q = q.where((SipProfile.owner_id == user.id) | SipProfile.id.in_(shared))  # owner-only: plus shared lines
    profiles = []
    for p, owner in (await db.execute(q)).all():
        n = endpoint_names(p.id)
        mine = p.owner_id == user.id  # owner-only: display detail; access was decided in the query above
        profiles.append(
            {
                "id": p.id,
                "label": p.label,
                "owner": owner if user.role == "admin" or mine else "",
                "shared": not mine,
                "enabled": p.is_enabled,
                "upstream": st["upstream"].get(n["up"], "Not configured" if not p.is_enabled else "Unknown"),
                "browsers": st["browsers"].get(n["web"], 0),
                "srv": _srv_out(p.id) if user.role == "admin" or mine else None,
            }
        )
    return {"asterisk": st["asterisk"], "last_error": asterisk.last_error, "profiles": profiles}
