"""App lock (M3, #195): a per-user PIN that reopens the PWA's privacy screen on a shared device.

The lock itself is a client-side privacy screen (frontend lib/appLock.ts), not a server security boundary: the session
cookie stays valid. The server's job is to store the PIN (bcrypt) and to make guessing it expensive: 5 wrong tries lock
the check for 60 s (doubling with each further failure), and the 10th wrong try revokes this session, so the person must
sign in with the account password. The account password is accepted too (the fallback when the PIN is forgotten), under
the same limits. State is in memory (a restart forgets it, like the login throttles).
"""

import math
import re
import time
from dataclasses import dataclass

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import COOKIE_NAME, close_user_sockets, current_sid, hash_password, revoke_sessions, verify_password
from ..database import get_db
from ..deps import current_user
from ..models import User
from ..models_modes import AppLockPin, now
from .auth import reauth

router = APIRouter(prefix="/api/me/applock", tags=["applock"])

PIN_RE = re.compile(r"^[0-9]{4,8}$")
LOCK_AFTER = 5  # failures before the first lockout
LOCK_BASE = 60  # seconds, doubled for each failure past LOCK_AFTER
REVOKE_AT = 10  # failures that end the session
_clock = time.monotonic  # tests replace this


@dataclass
class _State:
    fails: int = 0
    locked_until: float = 0.0
    revoked: bool = False
    last: float = 0.0


Key = tuple[int, str | None]  # (user id, session id); the session id is None only for proxy-header sign-in (no cookie)
DECAY = 3600  # seconds without a try before an old failure count is forgotten
MAX_LOCK = 3600


class AppLockThrottle:
    """Counts tries per (user, session). The try is counted by `begin()` BEFORE the PIN is checked and before any await,
    so parallel requests can't each get a free guess: at most 5 guesses run before the lockout, and the 10th try marks
    the session revoked at once (the marker stays, later tries are refused without being checked).
    A correct answer resets only THAT session's counter, so the owner unlocking never clears an attacker's count on
    another session. A proxy-header sign-in has no session id: its tries are counted per user and never reset by a
    success (they only decay after an hour), and the 10th try just keeps it locked (there is no session to revoke)."""

    def __init__(self) -> None:
        self.state: dict[Key, _State] = {}

    def wait(self, key: Key) -> int:
        st = self.state.get(key)
        left = (st.locked_until - _clock()) if st else 0
        return math.ceil(left) if left > 0 else 0

    def begin(self, key: Key) -> tuple[str, int]:
        """("go", 0): check it. ("locked", seconds) or ("revoked", 0): refuse without checking."""
        if len(self.state) > 5000:
            self.state.clear()
        now_ = _clock()
        st = self.state.setdefault(key, _State(last=now_))
        if st.revoked:
            return "revoked", 0
        if st.locked_until > now_:
            return "locked", math.ceil(st.locked_until - now_)
        if st.fails and now_ - st.last > DECAY:
            st.fails = 0
        st.last = now_
        st.fails += 1  # counted now; `succeed` takes it back
        if st.fails >= REVOKE_AT:
            if key[1] is not None:
                st.revoked = True  # the check of this one try still runs; every concurrent one is refused
            st.locked_until = now_ + MAX_LOCK
        elif st.fails >= LOCK_AFTER:
            st.locked_until = now_ + min(MAX_LOCK, LOCK_BASE * 2 ** (st.fails - LOCK_AFTER))
        return "go", 0

    def succeed(self, key: Key) -> None:
        if key[1] is not None:
            self.state.pop(key, None)

    def is_revoked(self, key: Key) -> bool:
        st = self.state.get(key)
        return bool(st and st.revoked)

    def reset_user(self, uid: int) -> None:
        for k in [k for k in self.state if k[0] == uid]:
            del self.state[k]


applock_throttle = AppLockThrottle()


class PinIn(BaseModel):
    pin: str = Field(pattern=r"^[0-9]{4,8}$")
    admin_password: str | None = Field(default=None, max_length=256)  # the account password (re-authentication)
    admin_totp: str | None = Field(default=None, max_length=16)


class RemoveIn(BaseModel):
    admin_password: str | None = Field(default=None, max_length=256)
    admin_totp: str | None = Field(default=None, max_length=16)


class VerifyIn(BaseModel):
    pin: str | None = Field(default=None, max_length=16)
    password: str | None = Field(default=None, max_length=256)


@router.get("")
async def status(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    return {"set": await db.get(AppLockPin, user.id) is not None}


@router.put("")
async def set_pin(
    body: PinIn, request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    """Set or change the PIN. Asks for the account password (and a 2FA code when that is on)."""
    await reauth(user, db, body.admin_password, body.admin_totp, request)
    row = await db.get(AppLockPin, user.id)
    if row:
        row.pin_hash, row.updated_at = hash_password(body.pin), now()
    else:
        db.add(AppLockPin(user_id=user.id, pin_hash=hash_password(body.pin)))
    await db.commit()
    applock_throttle.reset_user(user.id)
    return {"set": True}


@router.post("/remove")
async def remove_pin(
    body: RemoveIn, request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    await reauth(user, db, body.admin_password, body.admin_totp, request)
    row = await db.get(AppLockPin, user.id)
    if row:
        await db.delete(row)
        await db.commit()
    return {"set": False}


def _locked(wait: int) -> JSONResponse:
    return JSONResponse(
        {"detail": "Too many wrong tries. Try again shortly.", "retry_after": wait},
        status_code=429,
        headers={"Retry-After": str(wait)},
    )


@router.post("/verify")
async def verify(
    body: VerifyIn, request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    """Check the PIN (or, as the fallback, the account password). 403 wrong, 429 locked out, 401 `session_revoked`."""
    if (body.pin is None) == (body.password is None):
        raise HTTPException(400, "Send a PIN or the password")
    sid = current_sid(request)
    key: Key = (user.id, sid)
    verdict, wait = applock_throttle.begin(key)  # counts this try before anything is awaited (parallel requests)
    if verdict == "locked":
        return _locked(wait)
    if verdict == "revoked":
        return await _revoke(db, user, sid)
    if body.pin is not None:
        row = await db.get(AppLockPin, user.id)
        if row is None:
            applock_throttle.succeed(key)  # not a guess: nothing to check against
            raise HTTPException(400, "No PIN is set")
        ok = bool(PIN_RE.match(body.pin)) and verify_password(body.pin, row.pin_hash)
    else:
        ok = verify_password(body.password or "", user.password_hash)
    if ok:
        applock_throttle.succeed(key)
        return {"ok": True}
    if applock_throttle.is_revoked(key):
        return await _revoke(db, user, sid)
    secs = applock_throttle.wait(key)
    if secs:
        return _locked(secs)
    raise HTTPException(403, "Wrong PIN" if body.pin is not None else "Wrong password")  # not 401: signs the UI out


async def _revoke(db: AsyncSession, user: User, sid: str | None) -> JSONResponse:
    if sid:
        await revoke_sessions(db, user.id, only=sid)
        await db.commit()
        close_user_sockets(user.id, only_sid=sid)
    resp = JSONResponse({"detail": "session_revoked"}, status_code=401)
    resp.delete_cookie(COOKIE_NAME)
    return resp
