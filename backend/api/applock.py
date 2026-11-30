"""App lock (M3, #195): a per-user PIN that reopens the PWA's privacy screen on a shared device.

The lock itself is a client-side privacy screen (frontend lib/appLock.ts), not a server security boundary: the session
cookie stays valid. The server's job is to store the PIN (bcrypt) and to make guessing it expensive: 5 wrong tries lock
the check for 60 s (doubling with each further failure), and the 10th wrong try revokes this session, so the person must
sign in with the account password. The account password is accepted too (the fallback when the PIN is forgotten), under
the same limits. State is in memory (a restart forgets it, like the login throttles).
"""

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


class AppLockThrottle:
    def __init__(self) -> None:
        self.state: dict[int, _State] = {}

    def wait(self, uid: int) -> int:
        st = self.state.get(uid)
        left = (st.locked_until - _clock()) if st else 0
        return int(left) + 1 if left > 0 else 0

    def fail(self, uid: int) -> tuple[int, bool]:
        """Record a wrong try. Returns (seconds locked out now, session must be revoked)."""
        if len(self.state) > 5000:
            self.state.clear()
        st = self.state.setdefault(uid, _State())
        st.fails += 1
        if st.fails >= REVOKE_AT:
            self.state.pop(uid, None)
            return 0, True
        if st.fails >= LOCK_AFTER:
            secs = LOCK_BASE * 2 ** (st.fails - LOCK_AFTER)
            st.locked_until = _clock() + secs
            return secs, False
        return 0, False

    def reset(self, uid: int) -> None:
        self.state.pop(uid, None)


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
    applock_throttle.reset(user.id)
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
    wait = applock_throttle.wait(user.id)
    if wait:
        return _locked(wait)
    if body.pin is not None:
        row = await db.get(AppLockPin, user.id)
        if row is None:
            raise HTTPException(400, "No PIN is set")
        ok = bool(PIN_RE.match(body.pin)) and verify_password(body.pin, row.pin_hash)
    else:
        ok = verify_password(body.password or "", user.password_hash)
    if ok:
        applock_throttle.reset(user.id)
        return {"ok": True}
    secs, revoke = applock_throttle.fail(user.id)
    if revoke:
        sid = current_sid(request)
        if sid:
            await revoke_sessions(db, user.id, only=sid)
            await db.commit()
            close_user_sockets(user.id, only_sid=sid)
        resp = JSONResponse({"detail": "session_revoked"}, status_code=401)
        resp.delete_cookie(COOKIE_NAME)
        return resp
    if secs:
        return _locked(secs)
    raise HTTPException(
        403, "Wrong PIN" if body.pin is not None else "Wrong password"
    )  # not 401: that signs the UI out
