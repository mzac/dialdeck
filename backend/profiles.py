"""Bridge between SipProfile rows and the Asterisk config."""

import asyncio
import logging
from dataclasses import replace
import secrets

from fastapi import HTTPException
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from . import config, crypto, sipsrv, upstream
from .asterisk.manager import asterisk
from .asterisk.render import ProfileConf, endpoint_names
from .models import ProfileSettings, SipProfile, User
from .models_shares import ProfileShare
from .schemas import PROFILE_COLORS, ProfileOut, validate_alert_info, validate_cid_prefix, validate_cid_privacy

log = logging.getLogger("dialdeck")

# Browser-leg (pN-web) credentials live only in memory: random per process, bound to the profile's owner and creation
# time (SQLite reuses ids of deleted rows, and a reused id must never inherit its predecessor's password), and rotated
# on every create / save / delete. The browser fetches them from /api/profiles/{id}/webrtc; a browser whose password
# was rotated gets a 401/403 on its next REGISTER and fetches fresh ones (phone/engine.ts).
_web_passwords: dict[int, tuple[tuple, str]] = {}


def _binding(p: SipProfile) -> tuple:
    return (p.owner_id, p.created_at.replace(tzinfo=None).isoformat() if p.created_at else "")  # SQLite drops tz


def web_password(p: SipProfile, rotate: bool = False) -> str:
    held = _web_passwords.get(p.id)
    if rotate or held is None or held[0] != _binding(p):
        held = (_binding(p), secrets.token_urlsafe(24))
        _web_passwords[p.id] = held
    return held[1]


async def rotate_web_passwords(db: AsyncSession, user_id: int, include_shared: bool = False) -> None:
    """New browser-leg credentials for all of a user's own lines (their credentials or sessions changed) and push them
    to Asterisk. Browsers that are still signed in fetch fresh ones when their next REGISTER is refused. Lines shared
    with the user are left alone (their sockets are closed and the proxy binding blocks reuse) unless
    `include_shared`: that rotation drops the OTHER members' and the owner's devices too."""
    cond = SipProfile.owner_id == user_id  # owner-only: the user's own lines
    if include_shared:
        cond = cond | SipProfile.id.in_(select(ProfileShare.profile_id).where(ProfileShare.user_id == user_id))
    rows = (await db.scalars(select(SipProfile).where(cond))).all()
    for p in rows:
        web_password(p, rotate=True)
    if rows:
        await sync_asterisk(db)


# ---- shared lines (P2) ----------------------------------------------------------------------------------------
# One rule for "may this user touch this line": the owner may do everything; an admin-shared member may use it
# (read=True: see label/colour/registration, fetch the browser leg's credentials, place and take calls) but never
# edit or delete it. Anyone else gets the same 404 as for a line that does not exist.


async def shared_ids(db: AsyncSession, user_id: int) -> set[int]:
    return set(await db.scalars(select(ProfileShare.profile_id).where(ProfileShare.user_id == user_id)))


async def accessible_ids(db: AsyncSession, user_id: int) -> set[int]:
    """Profile ids the user owns or is a member of."""
    own = set(await db.scalars(select(SipProfile.id).where(SipProfile.owner_id == user_id)))  # owner-only
    return own | await shared_ids(db, user_id)


async def accessible_profile(db: AsyncSession, user: User, profile_id: int, write: bool = False) -> SipProfile:
    """The profile if `user` owns it, or (write=False) is a member of it. Otherwise 404, never 403."""
    p = await db.get(SipProfile, profile_id)
    if p and p.owner_id == user.id:  # owner-only: this IS accessible_profile
        return p
    if (
        p
        and not write
        and await db.scalar(
            select(ProfileShare.id).where(ProfileShare.profile_id == profile_id, ProfileShare.user_id == user.id)
        )
    ):
        return p
    raise HTTPException(404, "Profile not found")


async def member_ids(db: AsyncSession, profile_id: int) -> list[int]:
    return list(await db.scalars(select(ProfileShare.user_id).where(ProfileShare.profile_id == profile_id)))


async def audience(db: AsyncSession, profile: SipProfile) -> list[int]:
    """Everyone who gets this line's calls: the owner first, then the members (history rows, push notifications).
    Disabled users are left out."""
    ids = [profile.owner_id, *await member_ids(db, profile.id)]
    live = set(await db.scalars(select(User.id).where(User.id.in_(ids), User.is_disabled.is_(False))))
    return [i for i in ids if i in live]


async def detach_profile_refs(db: AsyncSession, profile_ids: list[int], except_user: int | None = None) -> None:
    """A line is going away (or its owner is): nobody's history, contacts' preferred line or directory listing may keep
    its id, because SQLite reuses ids. Covers every user, members included. Caller commits."""
    from .models import CallRecord
    from .models_contacts import Contact, bump_rev
    from .models_directory import DirectoryListing

    if not profile_ids:
        return
    await db.execute(update(CallRecord).where(CallRecord.profile_id.in_(profile_ids)).values(profile_id=None))
    await db.execute(
        update(DirectoryListing).where(DirectoryListing.profile_id.in_(profile_ids)).values(profile_id=None)
    )
    affected = set(await db.scalars(select(Contact.owner_id).where(Contact.preferred_profile_id.in_(profile_ids))))
    if affected:
        await db.execute(
            update(Contact).where(Contact.preferred_profile_id.in_(profile_ids)).values(preferred_profile_id=None)
        )
        for uid in affected - {except_user}:  # (a user being deleted takes their contacts with them)
            await bump_rev(db, uid)


async def drop_member_refs(db: AsyncSession, user_id: int, profile_ids: list[int]) -> None:
    """A member loses a line: their history keeps its rows but not the id, and their buttons, preferred-line contacts and
    directory entry for it go. Caller commits."""
    from .models import CallRecord
    from .models_contacts import Contact, bump_rev
    from .models_directory import DirectoryListing
    from .models_features import FeatureButton
    from .models_paging import PageButton

    if not profile_ids:
        return
    await db.execute(
        update(CallRecord)
        .where(CallRecord.owner_id == user_id, CallRecord.profile_id.in_(profile_ids))
        .values(profile_id=None)
    )
    await db.execute(delete(PageButton).where(PageButton.owner_id == user_id, PageButton.profile_id.in_(profile_ids)))
    await db.execute(
        delete(FeatureButton).where(FeatureButton.owner_id == user_id, FeatureButton.profile_id.in_(profile_ids))
    )
    await db.execute(
        update(DirectoryListing)
        .where(DirectoryListing.user_id == user_id, DirectoryListing.profile_id.in_(profile_ids))
        .values(profile_id=None, extension="", listed=False)
    )
    moved = await db.execute(
        update(Contact)
        .where(Contact.owner_id == user_id, Contact.preferred_profile_id.in_(profile_ids))
        .values(preferred_profile_id=None)
    )
    if moved.rowcount:
        await bump_rev(db, user_id)


def forget_web_password(profile_id: int) -> None:
    _web_passwords.pop(profile_id, None)


def _decryptable(p: SipProfile) -> bool:
    try:
        crypto.decrypt(p.secret_ciphertext, crypto.ctx_profile(p.owner_id))
        return True
    except Exception:  # noqa: BLE001
        return False


async def upstream_states() -> dict:
    """Upstream registration states by endpoint name, or {} when Asterisk is off/down."""
    if not config.ASTERISK_ENABLED:
        return {}
    return (await asterisk.status())["upstream"]


async def registration(p: SipProfile) -> dict:
    """Upstream registration state for one profile. Never includes secrets."""
    if not config.ASTERISK_ENABLED:
        return {"upstream": "Unknown", "detail": "disabled"}
    if not p.is_enabled:
        return {"upstream": "Not configured", "detail": "This account is disabled"}
    if not _decryptable(p):
        return {"upstream": "Not configured", "detail": "needs_password"}
    st = await asterisk.status()
    state = st["upstream"].get(endpoint_names(p.id)["up"], "Unknown")
    return {"upstream": state, "detail": "" if st["asterisk"] == "up" else f"asterisk {st['asterisk']}"}


def to_out(p: SipProfile, color: str = "") -> ProfileOut:
    return ProfileOut(
        color=color,
        id=p.id,
        owner_id=p.owner_id,
        label=p.label,
        is_default=p.is_default,
        is_enabled=p.is_enabled,
        server_host=p.server_host,
        server_port=p.server_port,
        server_port_explicit=p.server_port_explicit,
        transport=p.transport,
        username=p.username,
        auth_username=p.auth_username,
        domain=p.domain,
        display_name=p.display_name,
        codecs=[c for c in p.codecs.split(",") if c],
        expiry=p.expiry,
        has_password=bool(p.secret_ciphertext),
        needs_password=bool(p.secret_ciphertext) and not _decryptable(p),
    )


def to_conf(p: SipProfile) -> ProfileConf | None:
    try:
        password = crypto.decrypt(p.secret_ciphertext, crypto.ctx_profile(p.owner_id))
    except Exception:  # noqa: BLE001  wrong SECRET_KEY or corrupt row
        log.error("profile %s: cannot decrypt SIP password (was SECRET_KEY changed?); skipping", p.id)
        return None
    return ProfileConf(
        id=p.id,
        server_host=p.server_host,
        server_port=p.server_port,
        port_explicit=p.server_port_explicit,
        transport=p.transport,
        username=p.username,
        auth_username=p.auth_username,
        password=password,
        domain=p.domain,
        display_name=p.display_name,
        codecs=[c for c in p.codecs.split(",") if c],
        expiry=p.expiry,
        web_password=web_password(p),
    )


def _with_alert(c: ProfileConf, r: ProfileSettings) -> ProfileConf:
    try:
        return replace(
            c,
            alert_info=validate_alert_info(r.alert_info),
            cid_privacy=validate_cid_privacy(r.cid_privacy),
            cid_prefix=validate_cid_prefix(r.cid_prefix) if r.cid_privacy == "prefix" else "",
        )
    except ValueError:
        log.error("profile %s: invalid alert-info/privacy settings ignored", c.id)
        return c


async def active_confs(db: AsyncSession, retry: frozenset[int] = frozenset()) -> list[ProfileConf]:
    rows = await db.scalars(
        select(SipProfile)
        .join(User, User.id == SipProfile.owner_id)  # owner-only: joins a line to its owner (disabled owners)
        .where(SipProfile.is_enabled.is_(True), User.is_disabled.is_(False))
        .order_by(SipProfile.id)
    )
    confs = [c for c in (to_conf(p) for p in rows) if c]
    if confs:
        # owner must match: SQLite can reuse a deleted profile's id, and a stale flag must not follow it
        q = (
            select(ProfileSettings.profile_id)
            .join(
                SipProfile,
                (SipProfile.id == ProfileSettings.profile_id)
                & (
                    SipProfile.owner_id
                    == ProfileSettings.owner_id  # owner-only: settings row vs its profile's owner (stale ids)
                ),  # owner-only: pairs a settings row with its profile's owner (stale ids)
            )
            .where(ProfileSettings.video_enabled.is_(True))
        )
        video = set(await db.scalars(q))
        confs = [replace(c, video=True) if c.id in video else c for c in confs]
        # Alert-Info / caller-ID privacy (batch I3): same owner check, and only validated values are attached.
        ai_q = (
            select(ProfileSettings)
            .join(
                SipProfile,
                (SipProfile.id == ProfileSettings.profile_id)
                & (
                    SipProfile.owner_id
                    == ProfileSettings.owner_id  # owner-only: settings row vs its profile's owner (stale ids)
                ),  # owner-only: pairs a settings row with its profile's owner (stale ids)
            )
            .where((ProfileSettings.alert_info != "off") | (ProfileSettings.cid_privacy != "none"))
        )
        extra = {r.profile_id: r for r in await db.scalars(ai_q)}
        confs = [_with_alert(c, extra[c.id]) if c.id in extra else c for c in confs]
        # Outbound policy is per OWNER: attach each user's policy to that user's profiles only.
        from .api.policy import to_policy
        from .models_policy import OutboundPolicy as PolicyRow

        owners = {pid: oid for pid, oid in (await db.execute(select(SipProfile.id, SipProfile.owner_id))).all()}
        pols = {r.user_id: to_policy(r) for r in await db.scalars(select(PolicyRow))}
        confs = [replace(c, policy=pols[owners[c.id]]) if owners.get(c.id) in pols else c for c in confs]
    # DNS SRV for domain servers without a port (no database access while the lookups run)
    return await upstream.attach(await sipsrv.attach(confs, retry))


async def sync_asterisk(db: AsyncSession) -> str:
    """Push the current profile set to Asterisk. Returns an error string ('' on success)."""
    if not config.ASTERISK_ENABLED:
        return ""
    try:
        confs = await active_confs(db)
        await asterisk.apply_profiles(confs)
        sipsrv.applied = {c.id: c.srv for c in confs}
        applied_nets.clear()
        applied_nets.update({c.id: c.upstream_nets for c in confs})
        return ""
    except Exception as exc:  # noqa: BLE001
        return str(exc)


applied_nets: dict[int, tuple[str, ...] | None] = {}  # the inbound ACL last written, by profile id
SRV_TICK = 30  # seconds between refresh checks (lookups themselves follow the record TTL)


async def sipsrv_refresh_once() -> bool:
    """Re-resolve SRV for profiles whose TTL ran out or whose registration is failing; re-render when a result
    changed. Returns True when the config was re-applied."""
    from . import database

    st = await asterisk.status()
    retry = frozenset(
        pid
        for pid in sipsrv.applied
        if st["asterisk"] == "up" and st["upstream"].get(endpoint_names(pid)["up"], "Unknown") != "Registered"
    )
    async with database.SessionLocal() as db:
        confs = await active_confs(db, retry)
        if {c.id: c.srv for c in confs} == sipsrv.applied and {c.id: c.upstream_nets for c in confs} == applied_nets:
            return False
        error = await sync_asterisk(db)
        if error:
            log.warning("SRV change could not be applied: %s", error)
        return not error


async def sipsrv_refresh_loop() -> None:
    while True:
        await asyncio.sleep(SRV_TICK)
        try:
            await sipsrv_refresh_once()
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001  (never let discovery take the app down)
            log.exception("SRV refresh failed")


async def video_enabled(db: AsyncSession, profile: SipProfile) -> bool:
    row = await db.get(ProfileSettings, profile.id)
    return bool(
        row
        and row.owner_id == profile.owner_id  # owner-only: stale ids
        and row.video_enabled  # owner-only: settings row vs its profile's owner (stale ids)
    )  # owner-only: pairs a settings row with its profile's owner (stale ids)


async def colors_for(db: AsyncSession, owner_id: int) -> dict[int, str]:
    """Line colour per profile id of one owner: the stored choice, else the first palette colour nobody uses yet."""
    ids = list(
        await db.scalars(
            select(SipProfile.id).where(SipProfile.owner_id == owner_id).order_by(SipProfile.id)  # owner-only: palette
        )  # owner-only: colour palette of one owner's lines
    )  # owner-only: colour palette of one owner's lines
    stored = {
        r.profile_id: r.color
        for r in await db.scalars(select(ProfileSettings).where(ProfileSettings.owner_id == owner_id))
        if r.color in PROFILE_COLORS
    }
    out = {i: stored[i] for i in ids if i in stored}
    used = list(out.values())
    for i in ids:
        if i in out:
            continue
        free = [c for c in PROFILE_COLORS if c not in used]
        out[i] = free[0] if free else PROFILE_COLORS[len(used) % len(PROFILE_COLORS)]
        used.append(out[i])
    return out


class LineOut(ProfileOut):
    shared: bool = False  # a line shared with you: label, colour and registration only


def to_shared_out(p: SipProfile, color: str = "") -> LineOut:
    """What a member sees: no server, account name, password state or owner."""
    return LineOut(
        id=p.id, owner_id=0, label=p.label, is_default=False, is_enabled=p.is_enabled, server_host="", server_port=0,
        transport="", username="", auth_username="", domain="", display_name="", codecs=[], expiry=0,
        has_password=False, color=color, shared=True,
    )  # fmt: skip


async def outs_for(db: AsyncSession, user: User, rows) -> list[LineOut]:
    """Profiles as `user` may see them: the full view for their own lines, the reduced one for shared lines."""
    res: list[LineOut] = []
    cache: dict[int, dict[int, str]] = {}
    for p in rows:
        if p.owner_id not in cache:
            cache[p.owner_id] = await colors_for(db, p.owner_id)
        color = cache[p.owner_id].get(p.id, "")
        if p.owner_id == user.id:  # owner-only: how much of the line to show, not access
            res.append(LineOut(**to_out(p, color).model_dump()))
        else:
            res.append(to_shared_out(p, color))
    return res


async def outs(db: AsyncSession, rows) -> list[ProfileOut]:
    cache: dict[int, dict[int, str]] = {}
    res = []
    for p in rows:
        if p.owner_id not in cache:
            cache[p.owner_id] = await colors_for(db, p.owner_id)
        res.append(to_out(p, cache[p.owner_id].get(p.id, "")))
    return res
