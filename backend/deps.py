from fastapi import Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from .auth import COOKIE_NAME, read_token
from .database import get_db
from .models import User
from .sso import proxy_header_active, proxy_user


async def user_from_cookie(token: str | None, db: AsyncSession) -> User | None:
    if not token:
        return None
    parsed = read_token(token)
    if not parsed:
        return None
    user = await db.get(User, parsed[0])
    if not user or user.is_disabled or user.token_version != parsed[1]:
        return None
    return user


async def current_user_any(request: Request, db: AsyncSession = Depends(get_db)) -> User:
    """Signed-in user, even if they still have to change their password."""
    if proxy_header_active(request):  # the proxy decides who this is: an old cookie must not override it
        user = await proxy_user(request, db)
    else:
        user = await user_from_cookie(request.cookies.get(COOKIE_NAME), db)
    if not user:
        raise HTTPException(401, "Not signed in")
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
