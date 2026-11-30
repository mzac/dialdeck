"""Server-side enforcement of the kiosk and guest modes (M3). Used by deps.py on every authenticated request.

A kiosk or guest account is read-mostly: every non-GET request is refused with 403 unless it is on ALLOWED_WRITES, and a
few GET routes that expose other people's data or bulk exports are refused too. Guests also stop working at `expires_at`
(the account is disabled, its sessions revoked). This is enforced here, not only in the UI.
"""

import logging
import re
from datetime import datetime, timezone

from fastapi import HTTPException, Request
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import User
from .models_modes import RESTRICTED_MODES, UserMode

log = logging.getLogger("dialdeck.modes")

SAFE_METHODS = ("GET", "HEAD", "OPTIONS")
# (method, path regex) a kiosk/guest may still send: sign out, push registration, the app-lock/password check used to
# leave kiosk mode, presence. Paths are matched after BASE_PATH is stripped (the router sees the app-relative path).
ALLOWED_WRITES = [
    ("POST", re.compile(r"^/api/auth/logout$")),
    ("POST", re.compile(r"^/api/push/(subscribe|unsubscribe|decline)$")),
    ("POST", re.compile(r"^/api/me/applock/verify$")),
    ("PUT", re.compile(r"^/api/presence(/.*)?$")),
    ("POST", re.compile(r"^/api/presence(/.*)?$")),
]
# GETs refused for kiosk/guest: other people's names (directory), bulk exports, device/session list, sign-in links.
DENIED_READS = [
    re.compile(r"^/api/directory"),
    re.compile(r"^/api/me/directory"),
    re.compile(r"^/api/account/export"),
    re.compile(r"^/api/contacts/export"),
    re.compile(r"^/api/history/export"),
    re.compile(r"^/api/devices"),
    re.compile(r"^/api/provision"),
    re.compile(r"^/api/shares"),
    re.compile(r"^/api/auth/totp"),
]
MAX_GUEST_DAYS = 90


def now() -> datetime:
    return datetime.now(timezone.utc)


def aware(dt: datetime | None) -> datetime | None:
    return dt if dt is None or dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def app_path(request: Request) -> str:
    """The request path relative to the app (BASE_PATH mounts the app below a prefix; Starlette versions differ on
    whether scope["path"] already contains it, so strip it when it does)."""
    path = request.scope["path"]
    base = (request.scope.get("root_path") or "").rstrip("/")
    return path[len(base) :] if base and path.startswith(base + "/") else path


def blocked(mode: str, method: str, path: str) -> bool:
    """Would a user in `mode` be refused for this request? (pure, for tests)"""
    if mode not in RESTRICTED_MODES:
        return False
    if method in SAFE_METHODS:
        return any(p.match(path) for p in DENIED_READS)
    return not any(m == method and p.match(path) for m, p in ALLOWED_WRITES)


async def expire_if_due(db: AsyncSession, user: User, row: UserMode | None = None) -> bool:
    """A guest past `expires_at` is disabled and signed out everywhere. True when that just happened (or already was)."""
    row = row or await db.get(UserMode, user.id)
    if not row or row.mode != "guest" or not row.expires_at or aware(row.expires_at) > now():
        return False
    from .auth import close_user_sockets, revoke_sessions  # late: auth imports models, not this module

    user.is_disabled = True
    user.token_version += 1
    await revoke_sessions(db, user.id)
    await db.commit()
    close_user_sockets(user.id)
    try:  # the same clean-up as an admin disabling the account (shared lines dropped, web passwords rotated)
        from .models_shares import ProfileShare
        from .profiles import drop_member_refs, rotate_web_passwords, sync_asterisk

        gone = list(await db.scalars(select(ProfileShare.profile_id).where(ProfileShare.user_id == user.id)))
        await db.execute(delete(ProfileShare).where(ProfileShare.user_id == user.id))
        await drop_member_refs(db, user.id, gone)
        await db.commit()
        await rotate_web_passwords(db, user.id, include_shared=True)
        await sync_asterisk(db)
    except Exception:  # the account is disabled either way; never turn this into a 500
        log.exception("guest expiry clean-up failed for user %s", user.id)
    return True


async def sweep_expired_guests(db: AsyncSession) -> int:
    """Disable every expired guest (call it from a periodic task; request-time checks cover the rest)."""
    rows = (await db.scalars(select(UserMode).where(UserMode.mode == "guest", UserMode.expires_at < now()))).all()
    n = 0
    for row in rows:
        user = await db.get(User, row.user_id)
        if user and not user.is_disabled and await expire_if_due(db, user, row):
            n += 1
    return n


async def enforce(request: Request, db: AsyncSession, user: User) -> None:
    """Called for every signed-in request: expiry first, then the kiosk/guest write limits."""
    row = await db.get(UserMode, user.id)
    if not row or row.mode not in RESTRICTED_MODES:
        return
    if await expire_if_due(db, user, row):
        raise HTTPException(401, "Guest access has ended")
    if blocked(row.mode, request.method, app_path(request)):
        raise HTTPException(403, "Not allowed in this mode")
