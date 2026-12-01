import secrets
import time
import urllib.parse
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .. import config, sso, totp, webauthn
from ..auth import (
    COOKIE_NAME,
    cookie_secure,
    current_sid,
    hash_password,
    issue_session,
    claim_totp_step,
    close_user_sockets,
    device_known,
    reauth_throttle,
    token_sso_at,
    revoke_sessions,
    throttle,
    totp_throttle,
    user_throttle,
    verify_or_dummy,
    verify_password,
)
from ..crypto import ctx_totp, decrypt, encrypt
from ..database import get_db
from ..deps import current_user, current_user_any, user_from_cookie
from ..models_modes import RESTRICTED_MODES, UserMode
from ..models import User
from ..profiles import rotate_web_passwords
from ..models_ops import OidcLink, UserTotp
from ..schemas import ChangePasswordIn, LoginIn, UserOut

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginBody(LoginIn):
    totp: str | None = Field(default=None, max_length=16)
    remember: bool = False  # "Keep me signed in"; honoured only while REMEMBER_ME_ENABLED


@router.get("/hint")
async def login_hint(request: Request, db: AsyncSession = Depends(get_db)):
    """Tells the login page whether OIDC is on and whether this is a first run (the generated admin password is
    in the container log). Never returns a credential, except the long-public legacy default "admin/admin" of an
    upgraded install that nobody has signed in to yet."""
    out = {
        "first_run": False,
        "oidc": {"enabled": config.OIDC_ENABLED, "label": config.OIDC_LABEL},
        "passkeys": webauthn.availability(request)[0],
        "remember_me": {"enabled": config.REMEMBER_ME_ENABLED, "days": config.REMEMBER_ME_DAYS},
    }
    if config.ADMIN_PASSWORD:
        return out
    admin = await db.scalar(select(User).where(User.username == config.ADMIN_USERNAME))
    out["first_run"] = bool(admin and admin.must_change_password and admin.last_login_at is None)
    # An install upgraded from before generated passwords: its admin still has the old default and has never signed in,
    # so there is no generated password in any log. Keep telling the operator the (known, public) default.
    if out["first_run"] and admin and verify_password("admin", admin.password_hash):
        out["first_run"] = False
        out["default_login"] = {"username": admin.username, "password": "admin"}
    return out


@router.post("/login", response_model=UserOut)
async def login(body: LoginBody, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    username = body.username.strip().lower()
    key = f"{request.client.host if request.client else '?'}|{username}"
    user = await db.scalar(select(User).where(User.username == username))
    # The per-username budget (any source IP) exists to stop IP-rotating guessers, but strangers must not be able to
    # lock a person out of their own browser: a cookie genuinely issued to this user bypasses it (the per-IP budget
    # still applies).
    known_device = bool(user) and device_known(request.cookies.get(COOKIE_NAME), user.id)
    if throttle.blocked(key) or (user_throttle.blocked(username) and not known_device):
        raise HTTPException(429, "Too many failed sign-ins. Try again in a few minutes.")
    pw_ok = verify_or_dummy(body.password, user.password_hash if user else None)  # same cost for unknown users
    if not user or user.is_disabled or not pw_ok:
        throttle.fail(key)
        user_throttle.fail(username)
        raise HTTPException(401, "Wrong username or password")
    row = await db.get(UserTotp, user.id)
    if row and row.enabled:
        # Separate, stricter budget for codes (only reachable with the right password). A missing code isn't a guess.
        if totp_throttle.blocked(str(user.id)):
            raise HTTPException(429, "Too many wrong codes. Try again in a few minutes.")
        if not body.totp:
            raise HTTPException(401, "totp_required")
        step = totp.verify(decrypt(row.secret_encrypted, ctx_totp(row.user_id)), body.totp, row.last_step)
        if step is None or not await claim_totp_step(db, user.id, step):  # the claim also stops a replay race
            throttle.fail(key)
            user_throttle.fail(username)
            totp_throttle.fail(str(user.id))
            raise HTTPException(401, "Wrong code")
        totp_throttle.reset(str(user.id))
    throttle.reset(key)
    user.last_login_at = datetime.now(timezone.utc)
    await db.commit()
    await issue_session(db, request, response, user, remember=body.remember, method="password")
    return user


@router.post("/logout")
async def logout(request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    """Sign out. An optional JSON body {"push_endpoint": "..."} also drops that device's push subscription
    (only the signed-in user's own; a missing/expired session is fine and just signs out)."""
    try:
        body = await request.json()
        endpoint = body.get("push_endpoint") if isinstance(body, dict) else None
    except Exception:  # noqa: BLE001  (no body, or not JSON)
        endpoint = None
    if isinstance(endpoint, str) and 0 < len(endpoint) <= 1000:
        try:
            user = await current_user_any(request, db)
        except HTTPException:
            user = None
        if user:
            from sqlalchemy import delete

            from ..models import PushSubscription

            await db.execute(
                delete(PushSubscription).where(
                    PushSubscription.endpoint == endpoint, PushSubscription.user_id == user.id
                )
            )
            await db.commit()
    sid = current_sid(request)
    if sid:  # the cookie is signed, so it is safe to revoke what it names even when the session already lapsed
        from sqlalchemy import update

        from ..auth import forget_session
        from ..models_sessions import UserSession

        owner = await db.scalar(select(UserSession.user_id).where(UserSession.id == sid))
        if owner is not None:
            webauthn.clear_fresh(owner)
        await db.execute(update(UserSession).where(UserSession.id == sid).values(revoked=True))
        await db.commit()
        forget_session(sid)
        if owner is not None:
            close_user_sockets(owner, only_sid=sid)
    response.delete_cookie(COOKIE_NAME, path=config.BASE_PATH)
    if config.BASE_PATH != "/":  # a leftover Path=/ cookie from before the move would shadow this one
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
    if sso.proxy_header_active(request):  # current_user_any already resolved `user` from the header
        current = await user_from_cookie(request.cookies.get(COOKIE_NAME), db)
        if not current or current.id != user.id:
            await issue_session(db, request, response, user, via="proxy")
    linked = config.OIDC_ENABLED and bool(await db.scalar(select(OidcLink.id).where(OidcLink.user_id == user.id)))
    return UserOut.model_validate(user).model_copy(update={"sso_linked": linked})


@router.post("/change-password", response_model=UserOut)
async def change_password(
    body: ChangePasswordIn,
    request: Request,
    response: Response,
    user: User = Depends(current_user_any),
    db: AsyncSession = Depends(get_db),
):
    check_password(user, body.current_password, "Current password is wrong")
    if body.new_password == body.current_password:
        raise HTTPException(400, "Choose a different password")
    user.password_hash = hash_password(body.new_password)
    user.must_change_password = False
    user.token_version += 1  # sign out other sessions
    await db.commit()
    keep = await issue_session(db, request, response, user, reuse=True)
    await revoke_sessions(db, user.id, keep=keep)
    await db.commit()
    await rotate_web_passwords(db, user.id)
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
    keep = await issue_session(db, request, response, user, reuse=True)
    await revoke_sessions(db, user.id, keep=keep)
    await db.commit()
    await rotate_web_passwords(db, user.id)
    return {"ok": True}


# ---- TOTP (second factor for built-in logins) -----------------------------------------------


class CodeIn(BaseModel):
    code: str = Field(max_length=16)


class PasswordIn(BaseModel):
    password: str = Field(max_length=256)


class TotpDisableIn(BaseModel):
    code: str = Field(max_length=16)
    password: str = Field(max_length=256)


def _totp_guard(user: User) -> str:
    key = str(user.id)
    if totp_throttle.blocked(key):
        raise HTTPException(429, "Too many wrong codes. Try again in a few minutes.")
    return key


def check_password(user: User, password: str, wrong: str = "Wrong password") -> None:
    """Re-authentication for sensitive actions: right password or 400, throttled per user."""
    key = str(user.id)
    if reauth_throttle.blocked(key):
        raise HTTPException(429, "Too many wrong passwords. Try again in a few minutes.")
    if not verify_password(password, user.password_hash):
        reauth_throttle.fail(key)
        raise HTTPException(400, wrong)
    reauth_throttle.reset(key)


SSO_REAUTH_SECONDS = 600  # a sign-in at the identity provider this recent counts as re-authentication


async def reauth(
    user: User, db: AsyncSession, password: str | None, code: str | None, request: Request | None = None
) -> None:
    """Full re-authentication for admin actions that could mint or take over access: the current password and, when
    two-step sign-in is on, a fresh code. 401 `password_required` / `totp_required` tell the UI what to ask for.
    Without a local password to type, two other proofs are accepted when `request` is given: a session signed in through
    OIDC less than 10 minutes ago (the provider did the authentication, MFA included), and a session vouched for by the
    trusted reverse proxy (the proxy is the authority for who this is)."""
    if webauthn.consume_fresh(
        user.id, current_sid(request) if request is not None else None
    ):  # a passkey assertion (user-verified) in the last two minutes: MFA, no password
        return
    if request is not None:
        if sso.proxy_header_active(request):
            return
        at = token_sso_at(request.cookies.get(COOKIE_NAME))
        if at is not None and 0 <= time.time() - at < SSO_REAUTH_SECONDS:
            return
    if not password:
        raise HTTPException(401, "password_required")
    check_password(user, password)
    row = await db.get(UserTotp, user.id)
    if row and row.enabled:
        key = str(user.id)
        if totp_throttle.blocked(key):
            raise HTTPException(429, "Too many wrong codes. Try again in a few minutes.")
        if not code:
            raise HTTPException(401, "totp_required")
        step = totp.verify(decrypt(row.secret_encrypted, ctx_totp(row.user_id)), code, row.last_step)
        if step is None or not await claim_totp_step(db, user.id, step):
            totp_throttle.fail(key)
            raise HTTPException(401, "Wrong code")
        totp_throttle.reset(key)
        await db.commit()


@router.get("/totp")
async def totp_status(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    row = await db.get(UserTotp, user.id)
    return {"enabled": bool(row and row.enabled)}


@router.post("/totp/setup")
async def totp_setup(body: PasswordIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Start enrolling (needs the current password): returns a new secret, not active until /totp/enable."""
    check_password(user, body.password)
    row = await db.get(UserTotp, user.id)
    if row and row.enabled:
        raise HTTPException(409, "Two-step sign-in is already on")
    secret = totp.new_secret()
    if row:
        row.secret_encrypted = encrypt(secret, ctx_totp(user.id))
    else:
        db.add(UserTotp(user_id=user.id, secret_encrypted=encrypt(secret, ctx_totp(user.id)), enabled=False))
    await db.commit()
    return {"secret": secret, "uri": totp.otpauth_uri(secret, user.username)}


@router.post("/totp/enable")
async def totp_enable(
    body: CodeIn,
    request: Request,
    response: Response,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    key = _totp_guard(user)
    row = await db.get(UserTotp, user.id)
    if not row:
        raise HTTPException(400, "Start setup first")
    step = totp.verify(decrypt(row.secret_encrypted, ctx_totp(row.user_id)), body.code)
    if step is None:
        totp_throttle.fail(key)
        raise HTTPException(400, "That code is wrong. Check the time on your phone and try again.")
    totp_throttle.reset(key)
    row.enabled, row.last_step = True, step
    user.token_version += 1  # every other session was created without the second factor: sign them out
    await db.commit()
    keep = await issue_session(db, request, response, user, reuse=True)
    await revoke_sessions(db, user.id, keep=keep)
    await db.commit()
    await rotate_web_passwords(db, user.id)
    return {"enabled": True}


@router.post("/totp/disable")
async def totp_disable(
    body: TotpDisableIn,
    request: Request,
    response: Response,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    """Turning it off needs the password AND a current code."""
    key = _totp_guard(user)
    check_password(user, body.password)
    row = await db.get(UserTotp, user.id)
    if not row:
        return {"enabled": False}
    step = (
        totp.verify(decrypt(row.secret_encrypted, ctx_totp(row.user_id)), body.code, row.last_step)
        if row.enabled
        else 0
    )
    if step is None or (row.enabled and not await claim_totp_step(db, user.id, step)):
        totp_throttle.fail(key)
        raise HTTPException(400, "Wrong code")
    totp_throttle.reset(key)
    await db.delete(row)
    user.token_version += 1
    await db.commit()
    keep = await issue_session(db, request, response, user, reuse=True)
    await revoke_sessions(db, user.id, keep=keep)
    await db.commit()
    return {"enabled": False}


# ---- OpenID Connect -----------------------------------------------------------------------

OIDC_COOKIE = "dialdeck_oidc"


def _oidc_redirect_uri(request: Request) -> str:
    return config.OIDC_REDIRECT_URL or str(request.base_url).rstrip("/") + config.under_base("/api/auth/oidc/callback")


# The login page maps these short codes to translated messages (Login.tsx); never put free text or names here.
def _oidc_fail(code: str) -> RedirectResponse:
    resp = RedirectResponse(config.under_base("/?") + urllib.parse.urlencode({"sso_error": code}), status_code=303)
    resp.delete_cookie(OIDC_COOKIE, path=config.under_base("/api/auth/oidc"))
    return resp


async def _oidc_redirect(
    request: Request, connect_user: int | None, reauth_next: str | None = None, prompt: str = "", remember: bool = False
):
    try:
        endpoint = (await sso.discovery())["authorization_endpoint"]
    except (sso.OIDCError, KeyError) as exc:
        sso.log.warning("OIDC discovery failed: %s", exc)
        return _oidc_fail("unreachable")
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
    if prompt:
        params["prompt"] = prompt
    sep = "&" if "?" in endpoint else "?"
    resp = RedirectResponse(endpoint + sep + urllib.parse.urlencode(params), status_code=302)
    resp.set_cookie(
        OIDC_COOKIE,
        sso.pack_state(state, nonce, verifier, connect_user, reauth_next, remember),
        max_age=600,
        httponly=True,
        secure=cookie_secure(request),
        samesite="lax",
        path=config.under_base("/api/auth/oidc"),
    )
    return resp


@router.get("/oidc/start")
async def oidc_start(request: Request, remember: bool = False):
    """`?remember=1` is the sign-in page's "Keep me signed in" box: the session then lasts at least REMEMBER_ME_DAYS."""
    if not config.OIDC_ENABLED:
        raise HTTPException(404, "OIDC is not configured")
    return await _oidc_redirect(request, None, remember=remember)


@router.get("/oidc/connect")
async def oidc_connect(request: Request, user: User = Depends(current_user)):
    """ "Connect SSO": start the OIDC flow from a signed-in session; the callback links that identity to this user."""
    if not config.OIDC_ENABLED:
        raise HTTPException(404, "OIDC is not configured")
    return await _oidc_redirect(request, user.id)


@router.get("/oidc/reauth")
async def oidc_reauth(request: Request, next: str = "/", user: User = Depends(current_user)):
    """Sign in again at the identity provider (forced login prompt) to confirm a sensitive admin action, then come back
    to `next`. For accounts that have no local password to type."""
    if not config.OIDC_ENABLED:
        raise HTTPException(404, "OIDC is not configured")
    return await _oidc_redirect(request, None, reauth_next=sso.safe_next(next), prompt="login")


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
        return _oidc_fail("refused")
    if not saved or not code or not secrets.compare_digest(saved["s"], state):
        return _oidc_fail("expired")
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
        return _oidc_fail("failed")

    subject = str(claims["sub"])[:255]
    link = await db.scalar(select(OidcLink).where(OidcLink.issuer == issuer, OidcLink.subject == subject))

    # "Connect SSO": link this identity to the user who started the flow while signed in locally.
    if saved.get("c") is not None:
        me_user = await user_from_cookie(request.cookies.get(COOKIE_NAME), db)
        if not me_user or me_user.id != saved["c"]:
            return _oidc_fail("signin_required")
        mode_row = await db.get(UserMode, me_user.id)
        if me_user.role != "admin" and mode_row and mode_row.mode in RESTRICTED_MODES:
            return _oidc_fail("not_allowed")  # a kiosk/guest account cannot add a way to sign in
        if link and link.user_id != me_user.id:
            return _oidc_fail("identity_taken")
        if not link:
            if await db.scalar(select(OidcLink).where(OidcLink.issuer == issuer, OidcLink.user_id == me_user.id)):
                return _oidc_fail("account_linked")
            db.add(OidcLink(issuer=issuer, subject=subject, user_id=me_user.id))
            try:
                await db.commit()
            except IntegrityError:
                await db.rollback()
                return _oidc_fail("identity_connected")
        resp = RedirectResponse(config.under_base("/?sso_connected=1"), status_code=303)
        resp.delete_cookie(OIDC_COOKIE, path=config.under_base("/api/auth/oidc"))
        return resp

    if saved.get("r") is not None:  # re-confirmation for a signed-in session: must be this very person
        me_user = await user_from_cookie(request.cookies.get(COOKIE_NAME), db)
        if not me_user or not link or link.user_id != me_user.id:
            return _oidc_fail("signin_required")
        resp = RedirectResponse(config.under_base(saved["r"]), status_code=303)
        await issue_session(db, request, resp, me_user, hours=config.OIDC_SESSION_HOURS, reuse=True, sso=True)
        resp.delete_cookie(OIDC_COOKIE, path=config.under_base("/api/auth/oidc"))
        return resp

    user = await db.get(User, link.user_id) if link else None
    if link and not user:  # dangling link (user deleted): forget it and treat this identity as new
        await db.delete(link)
        await db.commit()
        link = None
    if not user:
        username = sso.username_from_claims(claims)
        if not username:
            return _oidc_fail("no_username")
        existing = await db.scalar(select(User).where(User.username == username))
        if existing:
            # Never link by name by default: whoever controls a username at the provider must not get that local
            # account. Opt-in only, never for admins, never if the account already has an identity.
            linkable = (
                config.OIDC_LINK_BY_USERNAME
                and existing.role != "admin"
                and not await db.scalar(
                    select(OidcLink).where(OidcLink.issuer == issuer, OidcLink.user_id == existing.id)
                )
            )
            if not linkable:
                sso.log.warning("OIDC sign-in refused: a local account %r exists and is not linked", username)
                return _oidc_fail("local_exists")
            user = existing
        elif config.OIDC_AUTOCREATE:
            user = User(username=username, password_hash=hash_password(secrets.token_urlsafe(32)), role="user")
            db.add(user)
            try:
                await db.flush()
            except IntegrityError:  # a concurrent sign-in created it first
                await db.rollback()
                link = await db.scalar(select(OidcLink).where(OidcLink.issuer == issuer, OidcLink.subject == subject))
                user = await db.get(User, link.user_id) if link else None
                if not user:
                    return _oidc_fail("conflict")
        else:
            return _oidc_fail("no_account")
        if not link:
            db.add(OidcLink(issuer=issuer, subject=subject, user_id=user.id))
    if user.is_disabled:
        await db.rollback()
        return _oidc_fail("disabled")
    await sso.sync_admin_role(db, user, sso.claims_are_admin(claims), bool(config.OIDC_ADMIN_GROUP), "OIDC")
    user.last_login_at = datetime.now(timezone.utc)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        return _oidc_fail("conflict")
    resp = RedirectResponse(config.under_base("/"), status_code=303)
    await issue_session(
        db, request, resp, user, hours=config.OIDC_SESSION_HOURS, sso=True, remember=bool(saved.get("m")), method="oidc"
    )
    resp.delete_cookie(OIDC_COOKIE, path=config.under_base("/api/auth/oidc"))
    return resp
