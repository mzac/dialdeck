"""Password hashing, session tokens (JWT in an httpOnly cookie) and login throttling."""

import asyncio
import secrets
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


_DUMMY_HASH: str | None = None


def verify_or_dummy(password: str, hashed: str | None) -> bool:
    """bcrypt-check against `hashed`, or against a throwaway hash when there is none, so an unknown username costs the
    same time as a wrong password (no user enumeration by timing). Never true for the dummy."""
    global _DUMMY_HASH
    if hashed is None:
        if _DUMMY_HASH is None:
            _DUMMY_HASH = hash_password(secrets.token_urlsafe(16))
        verify_password(password, _DUMMY_HASH)
        return False
    return verify_password(password, hashed)


def cookie_secure(request) -> bool:
    """Secure flag: forced by COOKIE_SECURE=true, otherwise automatic when the request is HTTPS."""
    return config.COOKIE_SECURE or request.url.scheme == "https"


def set_session_cookie(
    resp,
    request,
    user,
    hours: int | None = None,
    via: str | None = None,
    sid: str | None = None,
    sso: bool = False,
    keep: tuple[int | None, int] | None = None,
) -> None:
    """`keep` = (iat, exp) of the cookie being re-issued: the new one expires when the old one would have."""
    hours = hours or config.SESSION_HOURS
    max_age = hours * 3600 if keep is None else max(1, keep[1] - int(time.time()))
    resp.set_cookie(
        COOKIE_NAME,
        make_token(user.id, user.token_version, hours, via, sid, sso, keep),
        max_age=max_age,
        httponly=True,
        secure=cookie_secure(request),
        samesite="lax",
        path=config.BASE_PATH,
    )
    if config.BASE_PATH != "/":  # drop a stale Path=/ cookie from before BASE_PATH was set; it would shadow this one
        resp.delete_cookie(COOKIE_NAME, path="/")


def make_token(
    user_id: int,
    token_version: int,
    hours: int | None = None,
    via: str | None = None,
    sid: str | None = None,
    sso: bool = False,
    keep: tuple[int | None, int] | None = None,
) -> str:
    """`via="proxy"` marks a session minted from the trusted proxy header (see deps.current_user_any).
    `sid` ties the token to a row in user_sessions (revocable per device); old tokens have none and stay valid."""
    now = int(time.time())
    if keep is not None:  # re-issue of a live session: same sign-in time, same expiry
        iat, exp = keep[0], keep[1]
    else:
        iat, exp = now, now + int(timedelta(hours=hours or config.SESSION_HOURS).total_seconds())
    claims = {"sub": str(user_id), "ver": token_version, "exp": exp}
    if iat is not None:  # tokens from before #91 have none and live until their exp
        claims["iat"] = iat
    if via:
        claims["via"] = via
    if sid:
        claims["sid"] = sid
    if sso:  # when the identity provider last vouched for this person (see api/auth.reauth)
        claims["sso"] = int(time.time())
    return jwt.encode(claims, derive("jwt"), algorithm="HS256")


def token_times(token: str | None) -> tuple[int | None, int] | None:
    """(iat or None, exp) of a currently valid token."""
    try:
        data = jwt.decode(token or "", derive("jwt"), algorithms=["HS256"])
    except jwt.PyJWTError:
        return None
    iat, exp = data.get("iat"), data.get("exp")
    if not isinstance(exp, int):
        return None
    return (iat if isinstance(iat, int) else None), exp


def token_sso_at(token: str | None) -> int | None:
    """Unix time of the OIDC sign-in this session came from (or was last re-confirmed by), if any."""
    try:
        at = jwt.decode(token or "", derive("jwt"), algorithms=["HS256"]).get("sso")
    except jwt.PyJWTError:
        return None
    return at if isinstance(at, int) else None


def token_via(token: str | None, verify_exp: bool = True) -> str | None:
    try:
        return jwt.decode(token or "", derive("jwt"), algorithms=["HS256"], options={"verify_exp": verify_exp}).get(
            "via"
        )
    except jwt.PyJWTError:
        return None


def read_token(token: str, verify_exp: bool = True) -> tuple[int, int] | None:
    """(user id, token_version). The sid, if any, is read with token_sid(). `verify_exp=False` is for a live phone
    socket, which only has to notice revocation (the expiry was checked when it opened)."""
    try:
        data = jwt.decode(token, derive("jwt"), algorithms=["HS256"], options={"verify_exp": verify_exp})
        return int(data["sub"]), int(data["ver"])
    except (jwt.PyJWTError, KeyError, ValueError):
        return None


def device_known(token: str | None, user_id: int) -> bool:
    """Does this cookie carry a genuine signature for this user, even if it has since expired or been revoked? Used to
    keep a username lockout (set off by strangers) from locking out the person's own browser."""
    try:
        data = jwt.decode(token or "", derive("jwt"), algorithms=["HS256"], options={"verify_exp": False})
        return int(data["sub"]) == user_id
    except (jwt.PyJWTError, KeyError, ValueError):
        return False


async def claim_totp_step(db, user_id: int, step: int) -> bool:
    """Record `step` as used, atomically: of two requests replaying one code exactly one gets True."""
    from .models_ops import UserTotp

    res = await db.execute(
        update(UserTotp)
        .where(UserTotp.user_id == user_id, UserTotp.last_step < step)
        .values(last_step=step)
        .execution_options(synchronize_session=False)
    )
    return res.rowcount == 1


def token_sid(token: str | None, verify_exp: bool = True) -> str | None:
    try:
        sid = jwt.decode(token or "", derive("jwt"), algorithms=["HS256"], options={"verify_exp": verify_exp}).get(
            "sid"
        )
    except jwt.PyJWTError:
        return None
    return sid if isinstance(sid, str) and len(sid) <= 36 else None


# ---- device sessions (user_sessions) ------------------------------------------------------------------------

SESSION_CACHE_TTL = 30  # seconds: a revoked sid is noticed within this long (instantly in this process)
LAST_SEEN_EVERY = 300  # seconds between last_seen_at writes per session
_session_cache: dict[str, tuple[float, bool, int, bool]] = {}  # sid -> (expires monotonic, valid, user id, remembered)
_signin_tasks: set[asyncio.Task] = set()


def forget_session(sid: str) -> None:
    _session_cache.pop(sid, None)


_session_inflight: dict[str, "asyncio.Future[tuple[bool, bool]]"] = {}
_bg_tasks: set[asyncio.Task] = set()


async def _touch_last_seen(sid: str) -> None:
    """Refresh last_seen_at in its own short session, after the request's check (never while holding the caller's)."""
    try:
        async with database.SessionLocal() as db:
            row = await db.get(UserSession, sid)
            if row and not row.revoked:
                row.last_seen_at = datetime.now(timezone.utc)
                await db.commit()
    except Exception:  # noqa: BLE001  (best effort: last_seen is informational)
        pass


async def session_valid(sid: str, user_id: int, db=None) -> bool:
    return (await session_state(sid, user_id, db))[0]


async def session_state(sid: str, user_id: int, db=None) -> tuple[bool, bool]:
    """(is this sid a live, not revoked session of this user, was it remembered). One DB read per 30 s per session, and
    it is also where last_seen_at is refreshed (at most every 5 minutes).

    #88: pass the caller's `db`. Opening a second pooled connection here while the request already holds one
    deadlocked the pool when a burst of requests (the app right after sign-in) all missed the cache at once.
    Concurrent lookups of the same sid share one read (single flight)."""
    mono = time.monotonic()
    hit = _session_cache.get(sid)
    if hit and hit[0] > mono and hit[2] == user_id:
        return hit[1], hit[3]
    pending = _session_inflight.get(sid)
    if pending is not None:
        res = await asyncio.shield(pending)
        if res is None:  # the leader was cancelled (its request went away): its cancellation is not ours, look it up
            return await session_state(sid, user_id, db)
        valid, rem = res
        return valid and _session_cache.get(sid, (0, False, None, False))[2] == user_id, rem
    fut: asyncio.Future[tuple[bool, bool] | None] = asyncio.get_running_loop().create_future()
    _session_inflight[sid] = fut
    try:
        if db is not None:
            row = await db.get(UserSession, sid)
        else:
            async with database.SessionLocal() as own:
                row = await own.get(UserSession, sid)
        valid = bool(row and not row.revoked and row.user_id == user_id)
        rem = bool(valid and row.remembered)
        stale = bool(
            valid and (datetime.now(timezone.utc) - aware(row.last_seen_at)).total_seconds() >= LAST_SEEN_EVERY
        )
        if len(_session_cache) > 5000:
            _session_cache.clear()
        _session_cache[sid] = (mono + SESSION_CACHE_TTL, valid, user_id, rem)
        fut.set_result((valid, rem))
    except asyncio.CancelledError:
        fut.set_result(None)  # waiters do their own lookup; they must not inherit the leader's cancellation
        raise
    except BaseException as e:
        fut.set_exception(e)
        fut.exception()  # mark retrieved: waiters re-raise it themselves
        raise
    finally:
        _session_inflight.pop(sid, None)
    if stale:
        t = asyncio.create_task(_touch_last_seen(sid))
        _bg_tasks.add(t)
        t.add_done_callback(_bg_tasks.discard)
    return valid, rem


async def _prune_sessions(db) -> None:
    now = datetime.now(timezone.utc)
    stale = now - timedelta(hours=session_horizon() + 24)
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


def lifetime_hours(remember: bool, base: int | None = None) -> int:
    """Session length in hours. `base` is the ordinary lifetime (SESSION_HOURS, or OIDC_SESSION_HOURS for SSO).
    Remembering only ever lengthens it, and only while the admin allows it; the client never names a duration."""
    base = base or config.SESSION_HOURS
    if remember and config.REMEMBER_ME_ENABLED:
        return max(base, config.REMEMBER_ME_DAYS * 24)
    return base


def session_horizon() -> int:
    """Longest session lifetime (hours) the current settings can produce. Pruning and the push cut-off both key off it."""
    return max(config.SESSION_HOURS, config.OIDC_SESSION_HOURS, lifetime_hours(True))


TOKEN_SLACK_S = 300


def within_lifetime(token: str | None, remembered: bool) -> bool:
    """Server-side lifetime check: a cookie older than the lifetime the settings allow *now* is refused, so turning the
    feature off or lowering REMEMBER_ME_DAYS cuts existing remembered sessions at once. The cookie does not say whether
    it came from SSO, so an ordinary session is measured against the longer of SESSION_HOURS and OIDC_SESSION_HOURS
    (its own `exp` still ends it sooner). Tokens without `iat` (issued before #91) are only bound by `exp`."""
    times = token_times(token)
    if times is None or times[0] is None:
        return True
    limit = lifetime_hours(remembered, max(config.SESSION_HOURS, config.OIDC_SESSION_HOURS)) * 3600 + TOKEN_SLACK_S
    return time.time() - times[0] <= limit


async def create_session(
    db, request, user, alert: bool = True, remembered: bool = False, method: str = ""
) -> UserSession:
    """Record a new login. With `alert`, the user's other devices hear about it (push + in-app banner)."""
    await _prune_sessions(db)
    ua = (request.headers.get("user-agent") or "")[:200]
    row = UserSession(id=str(uuid.uuid4()), user_id=user.id, user_agent=ua, remembered=remembered, method=method)
    db.add(row)
    await db.commit()
    if alert:
        from . import push

        task = asyncio.create_task(push.notify_signin(user.id, row.id, ua))
        _signin_tasks.add(task)
        task.add_done_callback(_signin_tasks.discard)
    return row


async def issue_session(
    db, request, response, user, hours=None, via=None, reuse=False, sso=False, remember=False, method=""
) -> str:
    """Set the login cookie. `reuse` keeps the caller's live session (password change, token_version bump);
    otherwise this is a new sign-in and gets a new session. `remember` ("Keep me signed in") lengthens the session
    (see lifetime_hours); a reused session keeps the choice it was created with."""
    row = None
    if reuse and (sid := current_sid(request)):
        row = await db.get(UserSession, sid)
        if row and (row.revoked or row.user_id != user.id):
            row = None
    if row is None:
        row = await create_session(
            db,
            request,
            user,
            alert=not reuse,
            remembered=bool(remember and config.REMEMBER_ME_ENABLED),
            method=method or via or "",
        )
    hours = lifetime_hours(row.remembered, hours)
    keep = token_times(request.cookies.get(COOKIE_NAME)) if reuse and current_sid(request) == row.id else None
    set_session_cookie(response, request, user, hours=hours, via=via, sid=row.id, sso=sso, keep=keep)
    return row.id


async def revoke_provision_tokens(db, user_id: int, purposes: tuple[str, ...] = ("qr", "invite")) -> None:
    """Void the user's unused one-time sign-in links. Caller commits."""
    from .models_provision import ProvisionToken

    await db.execute(
        update(ProvisionToken)
        .where(
            ProvisionToken.user_id == user_id,
            ProvisionToken.purpose.in_(purposes),
            ProvisionToken.used_at.is_(None),
            ProvisionToken.revoked_at.is_(None),
        )
        .values(revoked_at=datetime.now(timezone.utc))
        .execution_options(synchronize_session=False)
    )


# Open phone WebSockets by user id: revoking a session closes its sockets at once (they also re-check every few s).
_sockets: dict[int, set] = defaultdict(set)


class SocketHandle:
    def __init__(self, user_id: int, sid: str | None, close):
        self.user_id, self.sid, self.close = user_id, sid, close  # close: callable scheduling the socket's close


def register_socket(h: "SocketHandle") -> None:
    _sockets[h.user_id].add(h)


def unregister_socket(h: "SocketHandle") -> None:
    _sockets[h.user_id].discard(h)
    if not _sockets[h.user_id]:
        _sockets.pop(h.user_id, None)


def close_user_sockets(user_id: int, keep_sid: str | None = None, only_sid: str | None = None) -> None:
    for h in list(_sockets.get(user_id, ())):
        if only_sid and h.sid != only_sid:
            continue
        if keep_sid and h.sid == keep_sid:
            continue
        h.close()


async def revoke_sessions(db, user_id: int, keep: str | None = None, only: str | None = None) -> list[str]:
    """Revoke a user's sessions (all but `keep`, or just `only`) and drop their push subscriptions. Caller commits."""
    q = select(UserSession.id).where(UserSession.user_id == user_id, UserSession.revoked.is_(False))
    if keep:
        q = q.where(UserSession.id != keep)
    if only:
        q = q.where(UserSession.id == only)
    sids = list((await db.scalars(q)).all())
    from . import webauthn

    webauthn.clear_fresh(user_id)  # a passkey confirmation must not outlive a revocation or credential change
    if not only:  # a credential or factor changed: unused sign-in QR codes minted before it are void too
        await revoke_provision_tokens(db, user_id, ("qr",))
    if sids:
        await db.execute(update(UserSession).where(UserSession.id.in_(sids)).values(revoked=True))
        sub_ids = select(PushHealth.subscription_id).where(PushHealth.session_id.in_(sids))
        await db.execute(delete(PushSubscription).where(PushSubscription.id.in_(sub_ids)))
    for sid in sids:
        forget_session(sid)
    close_user_sockets(user_id, keep_sid=keep, only_sid=only)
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
