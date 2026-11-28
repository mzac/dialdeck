from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import config
from ..auth import COOKIE_NAME, hash_password, make_token, throttle, user_throttle, verify_password
from ..database import get_db
from ..deps import current_user_any
from ..models import User
from ..schemas import ChangePasswordIn, LoginIn, UserOut

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _set_cookie(resp: Response, user: User) -> None:
    resp.set_cookie(
        COOKIE_NAME,
        make_token(user.id, user.token_version),
        max_age=config.SESSION_HOURS * 3600,
        httponly=True,
        secure=config.COOKIE_SECURE,
        samesite="lax",
        path="/",
    )


@router.get("/hint")
async def login_hint(db: AsyncSession = Depends(get_db)):
    """On a fresh install, tell the login page the default credentials (until they're changed)."""
    if config.ADMIN_PASSWORD:
        return {"default_login": None}
    admin = await db.scalar(select(User).where(User.username == config.ADMIN_USERNAME))
    if admin and admin.must_change_password and _is_default_password(admin.password_hash):
        return {"default_login": {"username": config.ADMIN_USERNAME, "password": "admin"}}
    return {"default_login": None}


_default_checked: dict[str, bool] = {}


def _is_default_password(password_hash: str) -> bool:
    """Cached per hash so this unauthenticated endpoint can't be used to burn CPU on bcrypt."""
    if password_hash not in _default_checked:
        _default_checked.clear()
        _default_checked[password_hash] = verify_password("admin", password_hash)
    return _default_checked[password_hash]


@router.post("/login", response_model=UserOut)
async def login(body: LoginIn, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    username = body.username.strip().lower()
    key = f"{request.client.host if request.client else '?'}|{username}"
    if throttle.blocked(key) or user_throttle.blocked(username):
        raise HTTPException(429, "Too many failed sign-ins. Try again in a few minutes.")
    user = await db.scalar(select(User).where(User.username == username))
    if not user or user.is_disabled or not verify_password(body.password, user.password_hash):
        throttle.fail(key)
        user_throttle.fail(username)
        raise HTTPException(401, "Wrong username or password")
    throttle.reset(key)
    user.last_login_at = datetime.now(timezone.utc)
    await db.commit()
    _set_cookie(response, user)
    return user


@router.post("/logout")
async def logout(response: Response):
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(current_user_any)):
    return user


@router.post("/change-password", response_model=UserOut)
async def change_password(
    body: ChangePasswordIn,
    response: Response,
    user: User = Depends(current_user_any),
    db: AsyncSession = Depends(get_db),
):
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(400, "Current password is wrong")
    if body.new_password == body.current_password:
        raise HTTPException(400, "Choose a different password")
    user.password_hash = hash_password(body.new_password)
    user.must_change_password = False
    user.token_version += 1  # sign out other sessions
    await db.commit()
    _set_cookie(response, user)
    return user
