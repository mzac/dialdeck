"""Passkeys: register, manage, sign in, and re-authenticate with WebAuthn (see backend/webauthn.py)."""

import logging
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .. import config, webauthn
from ..auth import LoginThrottle, cookie_secure, current_sid, issue_session
from ..database import get_db
from ..deps import current_user
from ..models import User
from ..models_passkeys import PasskeyCredential, PasskeyHandle
from ..models_sessions import UserSession, aware
from ..schemas import UserOut
from .auth import check_password, reauth

log = logging.getLogger("dialdeck.passkeys")
router = APIRouter(prefix="/api/passkeys", tags=["passkeys"])

LOGIN_COOKIE = "dialdeck_passkey"
MAX_PER_USER = 20
YOUNG_SESSION = timedelta(minutes=10)  # a sign-in this recent may add a passkey without re-typing the password
FAIL = "Passkey sign-in failed"

# Per source IP: every login/begin counts (the page asks on load for conditional UI), failed finishes count double-ish
# through their own, stricter budget.
begin_throttle = LoginThrottle(limit=60, window=300)
finish_throttle = LoginThrottle(limit=10, window=300)
# Per user: failed re-authentication / registration confirmations share the password re-entry budget in api/auth.


def _ip(request: Request) -> str:
    return request.client.host if request.client else "?"


def _rp(request: Request) -> webauthn.RelyingParty:
    if not webauthn.enabled():
        raise HTTPException(404, "Passkeys are turned off")
    try:
        return webauthn.relying_party(request)
    except webauthn.WebAuthnError:
        raise HTTPException(400, "Passkeys need HTTPS. Open DialDeck over https:// (or set the Public URL).") from None


# ---- helpers ------------------------------------------------------------------------------------------------------


class CredIn(BaseModel):
    """What PublicKeyCredential.toJSON() gives, for both ceremonies (unused fields are ignored)."""

    id: str = Field(max_length=2048)

    class Response(BaseModel):
        clientDataJSON: str = Field(max_length=8192)
        attestationObject: str | None = Field(default=None, max_length=16384)
        authenticatorData: str | None = Field(default=None, max_length=4096)
        signature: str | None = Field(default=None, max_length=2048)
        userHandle: str | None = Field(default=None, max_length=256)
        transports: list[str] | None = Field(default=None, max_length=10)

    response: Response


class PasswordOpt(BaseModel):
    password: str | None = Field(default=None, max_length=256)


class RegisterBeginIn(PasswordOpt):
    totp: str | None = Field(default=None, max_length=16)


class RegisterFinishIn(BaseModel):
    credential: CredIn
    label: str = Field(default="", max_length=64)


class RenameIn(BaseModel):
    label: str = Field(max_length=64)


class AssertionIn(BaseModel):
    credential: CredIn
    remember: bool = False  # sign-in only: "Keep me signed in"
    purpose: Literal["", "unlock"] = (
        ""  # reauth only: "unlock" (app lock) proves presence but is no password substitute
    )


def _label(raw: str, fallback: str = "Passkey") -> str:
    v = re.sub(r"[\x00-\x1f\x7f]", "", raw or "").strip()
    return v[:64] or fallback


async def _handle(db: AsyncSession, user_id: int) -> bytes:
    row = await db.get(PasskeyHandle, user_id)
    if row:
        return row.handle
    row = PasskeyHandle(user_id=user_id, handle=secrets.token_bytes(32))
    db.add(row)
    await db.commit()
    return row.handle


async def _own(db: AsyncSession, user: User, pk_id: int) -> PasskeyCredential:
    row = await db.get(PasskeyCredential, pk_id)
    if not row or row.user_id != user.id:  # someone else's passkey looks like a missing one
        raise HTTPException(404, "Passkey not found")
    return row


YOUNG_METHODS = ("password", "passkey", "oidc")


async def _young_session(db: AsyncSession, request: Request) -> bool:
    sid = current_sid(request)
    row = await db.get(UserSession, sid) if sid else None
    # only a real sign-in counts: a QR / invite redeem is minted without re-auth, so it must not unlock this
    return bool(
        row and row.method in YOUNG_METHODS and datetime.now(timezone.utc) - aware(row.created_at) < YOUNG_SESSION
    )


async def _confirm(
    user: User, db: AsyncSession, request: Request, password: str | None, totp: str | None, adding: bool
) -> None:
    """Proof that the person at the keyboard is the account owner.
    Adding a passkey (which will skip the second factor): a session signed in within the last ten minutes, or the full
    re-authentication (fresh passkey / SSO / proxy, else password plus the two-step code when it is on).
    Deleting one: the password or a fresh passkey assertion from this very session."""
    if not adding:
        if webauthn.consume_fresh(user.id, current_sid(request)):
            return
        if not password:
            raise HTTPException(401, "password_required")
        check_password(user, password)
        return
    if await _young_session(db, request):
        return
    await reauth(user, db, password, totp, request)


def _out(row: PasskeyCredential) -> dict:
    return {
        "id": row.id,
        "label": row.label,
        "created_at": aware(row.created_at).isoformat(),
        "last_used_at": aware(row.last_used_at).isoformat() if row.last_used_at else None,
        "backup_eligible": row.backup_eligible,
        "transports": [t for t in row.transports.split(",") if t],
    }


def _request_options(rp: webauthn.RelyingParty, challenge: bytes, allow: list[str] | None = None) -> dict:
    return {
        "challenge": webauthn.b64u(challenge),
        "rpId": rp.rp_id,
        "timeout": webauthn.CHALLENGE_TTL * 1000,
        "userVerification": "required",
        "allowCredentials": [{"type": "public-key", "id": c} for c in (allow or [])],
    }


# ---- management (signed in) ---------------------------------------------------------------------------------------


@router.get("")
async def list_passkeys(request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    ok, reason = webauthn.availability(request)
    rows = (
        await db.scalars(
            select(PasskeyCredential).where(PasskeyCredential.user_id == user.id).order_by(PasskeyCredential.id)
        )
    ).all()
    return {"available": ok, "reason": reason, "items": [_out(r) for r in rows]}


@router.post("/register/begin")
async def register_begin(
    body: RegisterBeginIn,
    request: Request,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    rp = _rp(request)
    await _confirm(user, db, request, body.password, body.totp, adding=True)
    rows = (await db.scalars(select(PasskeyCredential.credential_id).where(PasskeyCredential.user_id == user.id))).all()
    if len(rows) >= MAX_PER_USER:
        raise HTTPException(409, f"At most {MAX_PER_USER} passkeys per account")
    challenge = webauthn.new_challenge(("reg", user.id))
    return {
        "challenge": webauthn.b64u(challenge),
        "rp": {"name": "DialDeck", "id": rp.rp_id},
        "user": {
            "id": webauthn.b64u(await _handle(db, user.id)),
            "name": user.username,
            "displayName": getattr(user, "display_name", "") or user.username,
        },
        "pubKeyCredParams": [{"type": "public-key", "alg": a} for a in webauthn.ALGS],
        "timeout": webauthn.CHALLENGE_TTL * 1000,
        "authenticatorSelection": {"residentKey": "preferred", "userVerification": "required"},
        "attestation": "none",
        "excludeCredentials": [{"type": "public-key", "id": c} for c in rows],
    }


@router.post("/register/finish")
async def register_finish(
    body: RegisterFinishIn,
    request: Request,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    rp = _rp(request)
    uid = user.id
    try:  # taken first, so the challenge is spent whatever happens next
        challenge = webauthn.take_challenge(("reg", uid))
        r = body.credential.response
        if not r.attestationObject:
            raise webauthn.WebAuthnError("no attestationObject")
        new = webauthn.verify_registration(
            webauthn.b64u_dec(r.clientDataJSON), webauthn.b64u_dec(r.attestationObject), challenge, rp
        )
        if webauthn.b64u(new.credential_id) != body.credential.id:
            raise webauthn.WebAuthnError("credential id mismatch")
    except webauthn.WebAuthnError as e:
        log.info("passkey registration refused for user %s: %s", uid, e)
        raise HTTPException(400, "That passkey could not be verified. Try again.") from None
    transports = ",".join(t for t in (r.transports or []) if re.fullmatch(r"[a-z-]{2,16}", t))[:100]
    row = PasskeyCredential(
        user_id=uid,
        credential_id=webauthn.b64u(new.credential_id),
        public_key=new.public_key,
        sign_count=new.sign_count,
        transports=transports,
        label=_label(body.label),
        backup_eligible=new.backup_eligible,
    )
    db.add(row)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "That passkey is already registered") from None
    return _out(row)


@router.patch("/{pk_id}")
async def rename_passkey(
    pk_id: int, body: RenameIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    row = await _own(db, user, pk_id)
    row.label = _label(body.label, row.label)
    await db.commit()
    return _out(row)


@router.post("/{pk_id}/delete")
async def delete_passkey(
    pk_id: int,
    body: PasswordOpt,
    request: Request,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    """Needs the password or a fresh passkey assertion (a stolen session must not strip the owner's passkeys)."""
    row = await _own(db, user, pk_id)
    await _confirm(user, db, request, body.password, None, adding=False)
    await db.delete(row)
    await db.commit()
    return {"ok": True}


# ---- assertion ceremonies -----------------------------------------------------------------------------------------


async def _verify_assertion(
    db: AsyncSession, request: Request, challenge_key: tuple, body: AssertionIn
) -> tuple[PasskeyCredential, User]:
    """Common core of sign-in and re-authentication. Raises WebAuthnError for anything wrong."""
    rp = _rp(request)
    challenge = webauthn.take_challenge(challenge_key)
    r = body.credential.response
    if not (r.authenticatorData and r.signature):
        raise webauthn.WebAuthnError("incomplete assertion")
    cred = await db.scalar(select(PasskeyCredential).where(PasskeyCredential.credential_id == body.credential.id))
    if not cred:
        raise webauthn.WebAuthnError("unknown credential")
    user = await db.get(User, cred.user_id)
    if not user or user.is_disabled:
        raise webauthn.WebAuthnError("user disabled or gone")
    if r.userHandle:  # discoverable credentials return it: it must be this credential's owner
        row = await db.get(PasskeyHandle, cred.user_id)
        if not row or webauthn.b64u(row.handle) != r.userHandle:
            raise webauthn.WebAuthnError("user handle mismatch")
    new_count = webauthn.verify_assertion(
        webauthn.b64u_dec(r.clientDataJSON),
        webauthn.b64u_dec(r.authenticatorData),
        webauthn.b64u_dec(r.signature),
        challenge,
        rp,
        cred.public_key,
        cred.sign_count,
    )
    cred.sign_count = new_count
    cred.last_used_at = datetime.now(timezone.utc)
    return cred, user


@router.post("/reauth/begin")
async def reauth_begin(request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    rp = _rp(request)
    ids = (await db.scalars(select(PasskeyCredential.credential_id).where(PasskeyCredential.user_id == user.id))).all()
    if not ids:
        raise HTTPException(404, "No passkeys on this account")
    return _request_options(rp, webauthn.new_challenge(("auth", user.id)), list(ids))


@router.post("/reauth/finish")
async def reauth_finish(
    body: AssertionIn, request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    """A fresh assertion by one of the signed-in user's own passkeys counts as re-authentication for the next two
    minutes (one use): it replaces the password in the admin re-auth prompt and in passkey deletion."""
    uid = user.id
    key = f"reauth|{uid}"
    if finish_throttle.blocked(key):
        raise HTTPException(429, "Too many failed attempts. Try again in a few minutes.")
    try:
        cred, owner = await _verify_assertion(db, request, ("auth", uid), body)
        if owner.id != uid:
            raise webauthn.WebAuthnError("credential belongs to someone else")
    except webauthn.WebAuthnError as e:
        await db.rollback()
        finish_throttle.fail(key)
        log.info("passkey re-authentication refused for user %s: %s", uid, e)
        raise HTTPException(401, "That passkey could not be verified") from None
    await db.commit()
    finish_throttle.reset(key)
    if body.purpose != "unlock":  # unlocking the app lock must not leave a two-minute stand-in for the password
        webauthn.mark_fresh(uid, current_sid(request))
    return {"ok": True}


@router.post("/login/begin")
async def login_begin(request: Request, response: Response):
    """Usernameless: no allowCredentials, the authenticator offers its discoverable passkeys. The challenge is tied to
    a short-lived httpOnly cookie, so only the browser that asked can finish."""
    rp = _rp(request)
    key = _ip(request)
    if begin_throttle.blocked(key):
        raise HTTPException(429, "Too many requests. Try again in a few minutes.")
    begin_throttle.fail(key)  # counts every call
    token = secrets.token_urlsafe(24)
    challenge = webauthn.new_challenge(("login", token))
    response.set_cookie(
        LOGIN_COOKIE,
        token,
        max_age=webauthn.CHALLENGE_TTL,
        httponly=True,
        secure=cookie_secure(request),
        samesite="strict",
        path=config.BASE_PATH,
    )
    return _request_options(rp, challenge)


@router.post("/login/finish", response_model=UserOut)
async def login_finish(body: AssertionIn, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    """A verified passkey (user verification required) is the whole sign-in and counts as MFA: no password, no TOTP.
    Disabled users are refused; the session is the normal one (token_version, device session, push alert)."""
    key = f"{_ip(request)}|passkey"
    if finish_throttle.blocked(key):
        raise HTTPException(429, "Too many failed sign-ins. Try again in a few minutes.")
    token = request.cookies.get(LOGIN_COOKIE) or ""
    response.delete_cookie(LOGIN_COOKIE, path=config.BASE_PATH)
    try:
        if not token:
            raise webauthn.WebAuthnError("no challenge cookie")
        _, user = await _verify_assertion(db, request, ("login", token), body)
    except webauthn.WebAuthnError as e:
        await db.rollback()
        finish_throttle.fail(key)
        log.info("passkey sign-in refused from %s: %s", _ip(request), e)
        raise HTTPException(401, FAIL) from None
    finish_throttle.reset(key)
    user.last_login_at = datetime.now(timezone.utc)
    await db.commit()
    await issue_session(db, request, response, user, remember=body.remember, method="passkey")
    return user


async def delete_user_passkeys(db: AsyncSession, user_id: int) -> None:
    """For the admin's "reset two-step" action (caller commits): a lost device must not keep a way in."""
    await db.execute(delete(PasskeyCredential).where(PasskeyCredential.user_id == user_id))
