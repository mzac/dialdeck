"""Password hashing, session tokens (JWT in an httpOnly cookie) and login throttling."""

import asyncio
import time
import uuid
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from sqlalchemy import delete, select, update

from . import config, database
from .crypto import derive
from .models import PushSubscription
from .models_sessions import PushHealth, UserSession, aware

COOKIE_NAME = "dialdeck_session"


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode()[:72], bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode()[:72], hashed.encode())
    except ValueError:
        return False


def cookie_secure(request) -> bool:
    """Secure flag: forced by COOKIE_SECURE=true, otherwise automatic when the request is HTTPS."""
    return config.COOKIE_SECURE or request.url.scheme == "https"


def set_session_cookie(
    resp, request, user, hours: int | None = None, via: str | None = None, sid: str | None = None
) -> None:
    hours = hours or config.SESSION_HOURS
    resp.set_cookie(
        COOKIE_NAME,
        make_token(user.id, user.token_version, hours, via, sid),
        max_age=hours * 3600,
        httponly=True,
        secure=cookie_secure(request),
        samesite="lax",
        path=config.BASE_PATH,
    )
    if config.BASE_PATH != "/":  # drop a stale Path=/ cookie from before BASE_PATH was set; it would shadow this one
        resp.delete_cookie(COOKIE_NAME, path="/")


def make_token(
    user_id: int, token_version: int, hours: int | None = None, via: str | None = None, sid: str | None = None
) -> str:
    """`via="proxy"` marks a session minted from the trusted proxy header (see deps.current_user_any).
    `sid` ties the token to a row in user_sessions (revocable per device); old tokens have none and stay valid."""
    exp = datetime.now(timezone.utc) + timedelta(hours=hours or config.SESSION_HOURS)
    claims = {"sub": str(user_id), "ver": token_version, "exp": exp}
    if via:
        claims["via"] = via
    if sid:
        claims["sid"] = sid
    return jwt.encode(claims, derive("jwt"), algorithm="HS256")


def token_via(token: str | None) -> str | None:
    try:
        return jwt.decode(token or "", derive("jwt"), algorithms=["HS256"]).get("via")
    except jwt.PyJWTError:
        return None


def read_token(token: str) -> tuple[int, int] | None:
    """(user id, token_version). The sid, if any, is read with token_sid()."""
    try:
        data = jwt.decode(token, derive("jwt"), algorithms=["HS256"])
        return int(data["sub"]), int(data["ver"])
    except (jwt.PyJWTError, KeyError, ValueError):
        return None


def token_sid(token: str | None) -> str | None:
    try:
        sid = jwt.decode(token or "", derive("jwt"), algorithms=["HS256"]).get("sid")
    except jwt.PyJWTError:
        return None
    return sid if isinstance(sid, str) and len(sid) <= 36 else None


# ---- device sessions (user_sessions) ------------------------------------------------------------------------

SESSION_CACHE_TTL = 30  # seconds: a revoked sid is noticed within this long (instantly in this process)
LAST_SEEN_EVERY = 300  # seconds between last_seen_at writes per session
_session_cache: dict[str, tuple[float, bool, int]] = {}  # sid -> (expires monotonic, valid, user id)
_signin_tasks: set[asyncio.Task] = set()


def forget_session(sid: str) -> None:
    _session_cache.pop(sid, None)


async def session_valid(sid: str, user_id: int) -> bool:
    """Is this sid a live (not revoked) session of this user? One DB read per 30 s per session, and it is also where
    last_seen_at is refreshed (at most every 5 minutes)."""
    mono = time.monotonic()
    hit = _session_cache.get(sid)
    if hit and hit[0] > mono and hit[2] == user_id:
        return hit[1]
    async with database.SessionLocal() as db:
        row = await db.get(UserSession, sid)
        valid = bool(row and not row.revoked and row.user_id == user_id)
        if valid:
            now = datetime.now(timezone.utc)
            if (now - aware(row.last_seen_at)).total_seconds() >= LAST_SEEN_EVERY:
                row.last_seen_at = now
                await db.commit()
    if len(_session_cache) > 5000:
        _session_cache.clear()
    _session_cache[sid] = (mono + SESSION_CACHE_TTL, valid, user_id)
    return valid


async def _prune_sessions(db) -> None:
    now = datetime.now(timezone.utc)
    stale = now - timedelta(hours=max(config.SESSION_HOURS, config.OIDC_SESSION_HOURS) + 24)
    doomed = select(UserSession.id).where(
        (UserSession.revoked.is_(True) & (UserSession.last_seen_at < now - timedelta(days=1)))
        | (UserSession.last_seen_at < stale)
    )
    # A push subscription must not outlive the session it was bound to.
    sub_ids = select(PushHealth.subscription_id).where(PushHealth.session_id.in_(doomed))
    await db.execute(delete(PushSubscription).where(PushSubscription.id.in_(sub_ids)))
    await db.execute(delete(UserSession).where(UserSession.id.in_(doomed)))


def current_sid(request) -> str | None:
    return token_sid(request.cookies.get(COOKIE_NAME))


async def create_session(db, request, user, alert: bool = True) -> UserSession:
    """Record a new login. With `alert`, the user's other devices hear about it (push + in-app banner)."""
    await _prune_sessions(db)
    ua = (request.headers.get("user-agent") or "")[:200]
    row = UserSession(id=str(uuid.uuid4()), user_id=user.id, user_agent=ua)
    db.add(row)
    await db.commit()
    if alert:
        from . import push

        task = asyncio.create_task(push.notify_signin(user.id, row.id, ua))
        _signin_tasks.add(task)
        task.add_done_callback(_signin_tasks.discard)
    return row


async def issue_session(db, request, response, user, hours=None, via=None, reuse=False) -> str:
    """Set the login cookie. `reuse` keeps the caller's live session (password change, token_version bump);
    otherwise this is a new sign-in and gets a new session."""
    row = None
    if reuse and (sid := current_sid(request)):
        row = await db.get(UserSession, sid)
        if row and (row.revoked or row.user_id != user.id):
            row = None
    if row is None:
        row = await create_session(db, request, user, alert=not reuse)
    set_session_cookie(response, request, user, hours=hours, via=via, sid=row.id)
    return row.id


async def revoke_sessions(db, user_id: int, keep: str | None = None, only: str | None = None) -> list[str]:
    """Revoke a user's sessions (all but `keep`, or just `only`) and drop their push subscriptions. Caller commits."""
    q = select(UserSession.id).where(UserSession.user_id == user_id, UserSession.revoked.is_(False))
    if keep:
        q = q.where(UserSession.id != keep)
    if only:
        q = q.where(UserSession.id == only)
    sids = list((await db.scalars(q)).all())
    if sids:
        await db.execute(update(UserSession).where(UserSession.id.in_(sids)).values(revoked=True))
        sub_ids = select(PushHealth.subscription_id).where(PushHealth.session_id.in_(sids))
        await db.execute(delete(PushSubscription).where(PushSubscription.id.in_(sub_ids)))
    for sid in sids:
        forget_session(sid)
    return sids


class LoginThrottle:
    """At most `limit` failed logins per key within `window` seconds."""

    def __init__(self, limit: int = 10, window: int = 300):
        self.limit, self.window = limit, window
        self.failures: dict[str, deque[float]] = defaultdict(deque)

    MAX_KEYS = 10000

    def _trim(self, key: str) -> int:
        q = self.failures.get(key)
        if q is None:
            return 0
        cutoff = time.monotonic() - self.window
        while q and q[0] < cutoff:
            q.popleft()
        if not q:
            del self.failures[key]
            return 0
        return len(q)

    def blocked(self, key: str) -> bool:
        return self._trim(key) >= self.limit

    def fail(self, key: str) -> None:
        self._trim(key)
        if len(self.failures) >= self.MAX_KEYS:  # drop the stalest entry rather than grow forever
            oldest = min(self.failures, key=lambda k: self.failures[k][-1])
            del self.failures[oldest]
        self.failures[key].append(time.monotonic())

    def reset(self, key: str) -> None:
        self.failures.pop(key, None)


throttle = LoginThrottle()
# Per-username, whatever the source IP (stops IP-rotating guessers).
user_throttle = LoginThrottle(limit=30)
# TOTP guessing budget: 5 wrong codes per 15 minutes per user (a code is 10^6 possibilities), keyed by user id.
totp_throttle = LoginThrottle(limit=5, window=900)
# Re-authentication (password re-entry for sensitive actions), keyed by user id.
reauth_throttle = LoginThrottle(limit=10, window=300)
