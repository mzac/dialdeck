import secrets
import urllib.parse
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import config, sso, totp
from ..auth import (
    COOKIE_NAME,
    cookie_secure,
    hash_password,
    set_session_cookie,
    throttle,
    user_throttle,
    verify_password,
)
from ..crypto import decrypt, encrypt
from ..database import get_db
from ..deps import current_user, current_user_any, user_from_cookie
from ..models import User
from ..models_ops import OidcLink, UserTotp
from ..schemas import ChangePasswordIn, LoginIn, UserOut

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginBody(LoginIn):
    totp: str | None = Field(default=None, max_length=16)


@router.get("/hint")
async def login_hint(db: AsyncSession = Depends(get_db)):
    """Tells the login page the default credentials (fresh install, until changed) and whether OIDC is on."""
    out = {"default_login": None, "oidc": {"enabled": config.OIDC_ENABLED, "label": config.OIDC_LABEL}}
    if config.ADMIN_PASSWORD:
        return out
    admin = await db.scalar(select(User).where(User.username == config.ADMIN_USERNAME))
    if admin and admin.must_change_password and _is_default_password(admin.password_hash):
        out["default_login"] = {"username": config.ADMIN_USERNAME, "password": "admin"}
    return out


_default_checked: dict[str, bool] = {}


def _is_default_password(password_hash: str) -> bool:
    """Cached per hash so this unauthenticated endpoint can't be used to burn CPU on bcrypt."""
    if password_hash not in _default_checked:
        _default_checked.clear()
        _default_checked[password_hash] = verify_password("admin", password_hash)
    return _default_checked[password_hash]


@router.post("/login", response_model=UserOut)
async def login(body: LoginBody, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    username = body.username.strip().lower()
    key = f"{request.client.host if request.client else '?'}|{username}"
    if throttle.blocked(key) or user_throttle.blocked(username):
        raise HTTPException(429, "Too many failed sign-ins. Try again in a few minutes.")
    user = await db.scalar(select(User).where(User.username == username))
    if not user or user.is_disabled or not verify_password(body.password, user.password_hash):
        throttle.fail(key)
        user_throttle.fail(username)
        raise HTTPException(401, "Wrong username or password")
    row = await db.get(UserTotp, user.id)
    if row and row.enabled:
        if not body.totp:
            raise HTTPException(401, "totp_required")
        step = totp.verify(decrypt(row.secret_encrypted), body.totp, row.last_step)
        if step is None:
            throttle.fail(key)
            user_throttle.fail(username)
            raise HTTPException(401, "Wrong code")
        row.last_step = step
    throttle.reset(key)
    user.last_login_at = datetime.now(timezone.utc)
    await db.commit()
    set_session_cookie(response, request, user)
    return user


@router.post("/logout")
async def logout(response: Response):
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/me", response_model=UserOut)
async def me(
    request: Request,
    response: Response,
    user: User = Depends(current_user_any),
    db: AsyncSession = Depends(get_db),
):
    # Signed in by the trusted proxy header: issue the normal cookie so the phone WebSocket works too.
    if config.AUTH_PROXY_HEADER and await sso.proxy_user(request, db):
        current = await user_from_cookie(request.cookies.get(COOKIE_NAME), db)
        if not current or current.id != user.id:
            set_session_cookie(response, request, user)
    return user


@router.post("/change-password", response_model=UserOut)
async def change_password(
    body: ChangePasswordIn,
    request: Request,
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
    set_session_cookie(response, request, user)
    return user


@router.post("/logout-others")
async def logout_others(
    request: Request,
    response: Response,
    user: User = Depends(current_user_any),
    db: AsyncSession = Depends(get_db),
):
    """Sign out every other device: bump the token version, keep this one signed in."""
    user.token_version += 1
    await db.commit()
    set_session_cookie(response, request, user)
    return {"ok": True}


# ---- TOTP (second factor for built-in logins) -----------------------------------------------


class CodeIn(BaseModel):
    code: str = Field(max_length=16)


class TotpDisableIn(BaseModel):
    code: str | None = Field(default=None, max_length=16)
    password: str | None = Field(default=None, max_length=256)


def _totp_guard(user: User) -> str:
    key = f"totp:{user.id}"
    if user_throttle.blocked(key):
        raise HTTPException(429, "Too many wrong codes. Try again in a few minutes.")
    return key


@router.get("/totp")
async def totp_status(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    row = await db.get(UserTotp, user.id)
    return {"enabled": bool(row and row.enabled)}


@router.post("/totp/setup")
async def totp_setup(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Start enrolling: returns a new secret (not active until /totp/enable verifies a code)."""
    row = await db.get(UserTotp, user.id)
    if row and row.enabled:
        raise HTTPException(409, "Two-step sign-in is already on")
    secret = totp.new_secret()
    if row:
        row.secret_encrypted = encrypt(secret)
    else:
        db.add(UserTotp(user_id=user.id, secret_encrypted=encrypt(secret), enabled=False))
    await db.commit()
    return {"secret": secret, "uri": totp.otpauth_uri(secret, user.username)}


@router.post("/totp/enable")
async def totp_enable(body: CodeIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    key = _totp_guard(user)
    row = await db.get(UserTotp, user.id)
    if not row:
        raise HTTPException(400, "Start setup first")
    step = totp.verify(decrypt(row.secret_encrypted), body.code)
    if step is None:
        user_throttle.fail(key)
        raise HTTPException(400, "That code is wrong. Check the time on your phone and try again.")
    row.enabled, row.last_step = True, step
    await db.commit()
    return {"enabled": True}


@router.post("/totp/disable")
async def totp_disable(body: TotpDisableIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    key = _totp_guard(user)
    row = await db.get(UserTotp, user.id)
    if not row:
        return {"enabled": False}
    ok = False
    if body.password:
        ok = verify_password(body.password, user.password_hash)
    elif body.code:
        ok = totp.verify(decrypt(row.secret_encrypted), body.code, row.last_step) is not None
    if not ok:
        user_throttle.fail(key)
        raise HTTPException(400, "Wrong code or password")
    await db.delete(row)
    await db.commit()
    return {"enabled": False}


# ---- OpenID Connect -----------------------------------------------------------------------

OIDC_COOKIE = "dialdeck_oidc"


def _oidc_redirect_uri(request: Request) -> str:
    return config.OIDC_REDIRECT_URL or str(request.base_url).rstrip("/") + "/api/auth/oidc/callback"


def _oidc_fail(message: str) -> RedirectResponse:
    resp = RedirectResponse("/?" + urllib.parse.urlencode({"sso_error": message}), status_code=303)
    resp.delete_cookie(OIDC_COOKIE, path="/api/auth/oidc")
    return resp


@router.get("/oidc/start")
async def oidc_start(request: Request):
    if not config.OIDC_ENABLED:
        raise HTTPException(404, "OIDC is not configured")
    try:
        endpoint = (await sso.discovery())["authorization_endpoint"]
    except (sso.OIDCError, KeyError) as exc:
        sso.log.warning("OIDC discovery failed: %s", exc)
        return _oidc_fail("The sign-in provider is unreachable")
    state, nonce = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    verifier, challenge = sso.pkce_pair()
    params = {
        "response_type": "code",
        "client_id": config.OIDC_CLIENT_ID,
        "redirect_uri": _oidc_redirect_uri(request),
        "scope": "openid profile email",
        "state": state,
        "nonce": nonce,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    sep = "&" if "?" in endpoint else "?"
    resp = RedirectResponse(endpoint + sep + urllib.parse.urlencode(params), status_code=302)
    resp.set_cookie(
        OIDC_COOKIE,
        sso.pack_state(state, nonce, verifier),
        max_age=600,
        httponly=True,
        secure=cookie_secure(request),
        samesite="lax",
        path="/api/auth/oidc",
    )
    return resp


@router.get("/oidc/callback")
async def oidc_callback(
    request: Request,
    code: str = "",
    state: str = "",
    error: str = "",
    db: AsyncSession = Depends(get_db),
):
    if not config.OIDC_ENABLED:
        raise HTTPException(404, "OIDC is not configured")
    saved = sso.unpack_state(request.cookies.get(OIDC_COOKIE, ""))
    if error:
        return _oidc_fail("Sign-in was cancelled or refused")
    if not saved or not code or not secrets.compare_digest(saved["s"], state):
        return _oidc_fail("Sign-in expired. Please try again")
    issuer, client_id = config.OIDC_ISSUER, config.OIDC_CLIENT_ID
    try:
        tokens = await sso.exchange_code(code, saved["v"], _oidc_redirect_uri(request))
        id_token = tokens["id_token"]
        try:
            claims = sso.validate_id_token(id_token, await sso.jwks(), issuer, client_id, saved["n"])
        except sso.OIDCError:  # the provider may have rotated its signing keys
            claims = sso.validate_id_token(id_token, await sso.jwks(force=True), issuer, client_id, saved["n"])
    except (sso.OIDCError, KeyError) as exc:
        sso.log.warning("OIDC sign-in failed: %s", exc)
        return _oidc_fail("Sign-in failed")

    subject = str(claims["sub"])[:255]
    link = await db.scalar(select(OidcLink).where(OidcLink.issuer == issuer, OidcLink.subject == subject))
    user = await db.get(User, link.user_id) if link else None
    if not user:
        username = sso.username_from_claims(claims)
        if not username:
            return _oidc_fail("Your account has no usable username")
        user = await db.scalar(select(User).where(User.username == username))
        if user:
            other = await db.scalar(select(OidcLink).where(OidcLink.issuer == issuer, OidcLink.user_id == user.id))
            if other:  # that local account already belongs to a different identity
                return _oidc_fail("That account is linked to another identity")
        elif config.OIDC_AUTOCREATE:
            user = User(username=username, password_hash=hash_password(secrets.token_urlsafe(32)), role="user")
            db.add(user)
            await db.flush()
        else:
            return _oidc_fail(f"No DialDeck account for {username!r}. Ask an admin to create it")
        db.add(OidcLink(issuer=issuer, subject=subject, user_id=user.id))
    if user.is_disabled:
        return _oidc_fail("This account is disabled")
    if sso.claims_are_admin(claims) and user.role != "admin":
        user.role = "admin"
    user.last_login_at = datetime.now(timezone.utc)
    await db.commit()
    resp = RedirectResponse("/", status_code=303)
    set_session_cookie(resp, request, user)
    resp.delete_cookie(OIDC_COOKIE, path="/api/auth/oidc")
    return resp
