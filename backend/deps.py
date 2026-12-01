from fastapi import Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from .auth import COOKIE_NAME, read_token, session_state, token_sid, token_via, within_lifetime
from .database import get_db
from .models import User
from . import modes
from .models_modes import UserMode  # noqa: F401  (registers the M3 tables with create_all)
from .sso import proxy_header_active, proxy_user, request_from_trusted_proxy


async def user_from_cookie(token: str | None, db: AsyncSession, verify_exp: bool = True) -> User | None:
    if not token:
        return None
    parsed = read_token(token, verify_exp)
    if not parsed:
        return None
    user = await db.get(User, parsed[0])
    if not user or user.is_disabled or user.token_version != parsed[1]:
        return None
    sid = token_sid(token, verify_exp)  # a token without a session id (pre-device-sessions) is no longer accepted
    if not sid:
        return None
    valid, remembered = await session_state(sid, user.id, db)
    if not valid or (verify_exp and not within_lifetime(token, remembered)):
        return None
    row = await db.get(UserMode, user.id)
    if row and row.mode == "guest" and await modes.expire_if_due(db, user, row):
        return None  # a guest past expiry: also stops the phone websocket
    return user


async def current_user_any(request: Request, db: AsyncSession = Depends(get_db)) -> User:
    """Signed-in user, even if they still have to change their password."""
    if proxy_header_active(request):  # the proxy decides who this is: an old cookie must not override it
        user = await proxy_user(request, db)
    elif request_from_trusted_proxy(request) and token_via(request.cookies.get(COOKIE_NAME)) == "proxy":
        user = None  # the proxy is the authority: it no longer vouches for this user, so its old session is void
    else:
        user = await user_from_cookie(request.cookies.get(COOKIE_NAME), db)
    if not user:
        raise HTTPException(401, "Not signed in")
    await modes.enforce(request, db, user)  # M3: guest expiry, kiosk/guest write limits
    return user


async def current_user(user: User = Depends(current_user_any)) -> User:
    if user.must_change_password:
        raise HTTPException(403, "Change your password first")
    return user


def require_role(*roles: str):
    async def dep(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(403, "Not allowed")
        return user

    return dep


require_admin = require_role("admin")
