"""Server-side enforcement of the kiosk and guest modes (M3). Used by deps.py on every authenticated request.

A kiosk or guest account is read-mostly: every non-GET request is refused with 403 unless it is on ALLOWED_WRITES, and a
few GET routes that expose other people's data or bulk exports are refused too. Guests also stop working at `expires_at`
(the account is disabled, its sessions revoked). This is enforced here, not only in the UI.
"""

import asyncio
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
    # (POST /api/auth/change-password is allowed only while must_change_password is set: see enforce())
    ("POST", re.compile(r"^/api/push/(subscribe|unsubscribe|decline)$")),
    ("POST", re.compile(r"^/api/me/applock/verify$")),
    # unlocking the app lock with a passkey uses the re-auth ceremony (it changes nothing else)
    ("POST", re.compile(r"^/api/passkeys/reauth/(begin|finish)$")),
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
    re.compile(r"^/api/auth/oidc/(connect|reauth)"),  # linking an SSO identity changes who can sign in to the account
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


async def _finish_expiry(user_id: int) -> None:
    """The clean-up of an expired guest, in its own DB session and in this order: shared lines dropped, web passwords
    rotated, Asterisk synced, the row marked `cleaned`, and only THEN sessions revoked and sockets closed (closing the
    sockets cancels the websocket task that may be running us, so it must come last). Idempotent: safe to run twice."""
    from . import database
    from .auth import close_user_sockets, revoke_sessions
    from .models_shares import ProfileShare
    from .profiles import drop_member_refs, rotate_web_passwords, sync_asterisk

    async with database.SessionLocal() as db:
        target = await db.get(User, user_id)
        if target and not target.is_disabled:
            target.is_disabled = True  # first: from here no request or socket revalidation accepts this account
            target.token_version += 1
            await db.commit()
        try:
            gone = list(await db.scalars(select(ProfileShare.profile_id).where(ProfileShare.user_id == user_id)))
            await db.execute(delete(ProfileShare).where(ProfileShare.user_id == user_id))
            await drop_member_refs(db, user_id, gone)
            await db.commit()
            await rotate_web_passwords(db, user_id, include_shared=True)
            await sync_asterisk(db)
            row = await db.get(UserMode, user_id)
            if row:
                row.cleaned = True
                await db.commit()
        except Exception:  # the account is disabled either way; the sweeper retries (cleaned stays False)
            log.exception("guest expiry clean-up failed for user %s", user_id)
        await revoke_sessions(db, user_id)
        await db.commit()
    close_user_sockets(user_id)


_expiring: dict[int, asyncio.Task] = (
    {}
)  # user id -> the clean-up running for it (single flight; also keeps a reference)


def _start_expiry(user_id: int) -> asyncio.Task:
    task = _expiring.get(user_id)
    if task is None or task.done():
        task = asyncio.ensure_future(_finish_expiry(user_id))
        _expiring[user_id] = task

        def _done(t: asyncio.Task, uid: int = user_id) -> None:
            if _expiring.get(uid) is t:
                del _expiring[uid]
            if not t.cancelled() and t.exception():
                log.error("guest expiry clean-up of user %s failed", uid, exc_info=t.exception())

        task.add_done_callback(_done)
    return task


async def expire_if_due(db: AsyncSession, user: User, row: UserMode | None = None, wait: bool = False) -> bool:
    """A guest past `expires_at` is disabled and signed out everywhere. True when the guest is expired (now or before).
    The account is disabled right here with the caller's session. The rest of the clean-up (its own DB session) runs as
    one background task per user: a request must not wait for it while holding a pooled connection (a burst of requests
    from an expired guest would exhaust the pool). `wait` (the sweeper) awaits it."""
    if user.role == "admin":  # kiosk/guest never apply to an admin (a user promoted after being made a guest)
        return False
    row = row or await db.get(UserMode, user.id)
    if not row or row.mode != "guest" or not row.expires_at or aware(row.expires_at) > now():
        return False
    if row.cleaned and user.is_disabled:
        return True
    # a task, not an await: the websocket task that noticed the expiry is cancelled when the sockets close, the clean-up
    # must not be
    task = _start_expiry(user.id)
    if not user.is_disabled:
        user.is_disabled = True  # from here no request or socket revalidation accepts this account
        user.token_version += 1
        await db.commit()
    if wait:
        await asyncio.shield(task)
    return True


async def sweep_expired_guests(db: AsyncSession) -> int:
    """Disable every expired guest and finish the clean-up of those a websocket or request disabled but did not finish
    (call it from a periodic task; request-time checks cover the rest). Returns how many it handled."""
    rows = (
        await db.scalars(
            select(UserMode).where(UserMode.mode == "guest", UserMode.expires_at < now(), UserMode.cleaned.is_(False))
        )
    ).all()
    n = 0
    for row in rows:
        user = await db.get(User, row.user_id)
        if user and await expire_if_due(db, user, row, wait=True):
            n += 1
    return n


async def enforce(request: Request, db: AsyncSession, user: User) -> None:
    """Called for every signed-in request: expiry first, then the kiosk/guest write limits."""
    if user.role == "admin":
        return
    row = await db.get(UserMode, user.id)
    if not row or row.mode not in RESTRICTED_MODES:
        return
    if await expire_if_due(db, user, row):
        raise HTTPException(401, "Guest access has ended")
    path = app_path(request)
    if user.must_change_password and request.method == "POST" and path == "/api/auth/change-password":
        return  # a kiosk/guest account created with a first-sign-in password change must be able to finish it
    if blocked(row.mode, request.method, path):
        raise HTTPException(403, "Not allowed in this mode")
