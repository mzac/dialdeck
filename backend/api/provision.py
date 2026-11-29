"""One-time links: "sign in another device" QR (10 min) and admin invite links (7 days).

The token is 32 random bytes, stored only as a sha256 hash (lookup by hash = no timing oracle), single use, bound to
one user. Neither the link nor the QR ever contains SIP credentials or a session.
"""

import hashlib
import logging
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .. import config, totp
from ..auth import (
    claim_totp_step,
    hash_password,
    issue_session as core_issue_session,
    throttle,
    totp_throttle,
)
from ..crypto import ctx_totp, decrypt
from ..database import get_db
from ..deps import current_user, require_admin
from ..models import User
from ..models_ops import UserTotp
from ..models_provision import ProvisionToken
from ..schemas import USERNAME_RE
from .auth import reauth

log = logging.getLogger("dialdeck.provision")
router = APIRouter(prefix="/api/provision", tags=["provision"])

TTL = {"qr": timedelta(minutes=10), "invite": timedelta(days=7)}


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def start_session(
    db: AsyncSession, response: Response, request: Request, user: User, via: str = "provision"
) -> None:
    """Start a normal session (sessions table + sid, so it shows under Devices and raises the new-sign-in alert)."""
    user.last_login_at = _now()
    await core_issue_session(db, request, response, user, via=via)


def _out(row: ProvisionToken, username: str, token: str | None = None) -> dict:
    out = {
        "id": row.id,
        "purpose": row.purpose,
        "user_id": row.user_id,
        "username": username,
        "created_at": row.created_at,
        "expires_at": _utc(row.expires_at),
    }
    if token:
        out["token"] = token
        out["path"] = config.under_base(f"/#/provision/{token}")
    return out


async def _mint(db: AsyncSession, purpose: str, user: User, creator: User) -> dict:
    token = secrets.token_urlsafe(32)
    row = ProvisionToken(
        token_hash=_hash(token),
        purpose=purpose,
        user_id=user.id,
        created_by=creator.id,
        expires_at=_now() + TTL[purpose],
    )
    db.add(row)
    await db.commit()
    log.info("provision: %s token %s created for user %s by %s", purpose, row.id, user.username, creator.username)
    return _out(row, user.username, token)


class QrIn(BaseModel):
    user_id: int | None = None
    admin_password: str | None = Field(default=None, max_length=256)  # needed to mint a code for someone else
    admin_totp: str | None = Field(default=None, max_length=16)


@router.post("/qr", status_code=201)
async def create_qr(body: QrIn, request: Request, me: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Your own account, or (admin) any user's."""
    target = me
    if body.user_id is not None and body.user_id != me.id:
        if me.role != "admin":
            raise HTTPException(404, "User not found")
        await reauth(me, db, body.admin_password, body.admin_totp, request)
        target = await db.get(User, body.user_id)
    if not target or target.is_disabled:
        raise HTTPException(404, "User not found")
    return await _mint(db, "qr", target, me)


class InviteIn(BaseModel):
    user_id: int | None = None
    username: str | None = None  # create a new user with this name
    role: str = "user"
    admin_password: str | None = Field(default=None, max_length=256)
    admin_totp: str | None = Field(default=None, max_length=16)

    @field_validator("username")
    @classmethod
    def _u(cls, v):
        if v is None:
            return v
        v = v.strip().lower()
        if not USERNAME_RE.match(v):
            raise ValueError("2-32 characters: a-z, 0-9, dot, dash, underscore")
        return v


@router.post("/invite", status_code=201)
async def create_invite(
    body: InviteIn, request: Request, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    await reauth(admin, db, body.admin_password, body.admin_totp, request)
    if (body.user_id is None) == (body.username is None):
        raise HTTPException(400, "Give either user_id or username")
    if body.user_id is not None:
        user = await db.get(User, body.user_id)
        if not user:
            raise HTTPException(404, "User not found")
    else:
        if body.role not in ("admin", "user"):
            raise HTTPException(400, "Bad role")
        if await db.scalar(select(User).where(User.username == body.username)):
            raise HTTPException(409, "That username is taken")
        # nobody knows this password; the invite is the only way in
        user = User(
            username=body.username,
            password_hash=hash_password(secrets.token_urlsafe(32)),
            role=body.role,
            must_change_password=True,
        )
        db.add(user)
        await db.flush()
    return await _mint(db, "invite", user, admin)


@router.get("")
async def list_tokens(me: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Outstanding (unused, unrevoked, unexpired) tokens. Admins see everyone's; users only their own QR codes."""
    q = (
        select(ProvisionToken, User.username)
        .join(User, User.id == ProvisionToken.user_id)
        .where(
            ProvisionToken.used_at.is_(None),
            ProvisionToken.revoked_at.is_(None),
            ProvisionToken.expires_at > _now(),
        )
        .order_by(ProvisionToken.created_at.desc())
    )
    if me.role != "admin":
        q = q.where(ProvisionToken.user_id == me.id, ProvisionToken.purpose == "qr")
    return [_out(r, name) for r, name in (await db.execute(q)).all()]


@router.delete("/{token_id}")
async def revoke(token_id: int, me: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    row = await db.get(ProvisionToken, token_id)
    if not row or (me.role != "admin" and (row.user_id != me.id or row.purpose != "qr")):
        raise HTTPException(404, "Not found")
    if row.revoked_at is None and row.used_at is None:
        row.revoked_at = _now()
        await db.commit()
        log.info("provision: token %s revoked by %s", row.id, me.username)
    return {"ok": True}


# ---- redeem (unauthenticated) ---------------------------------------------------------------


class TokenIn(BaseModel):
    token: str = Field(min_length=20, max_length=128)


class RedeemIn(TokenIn):
    password: str | None = Field(default=None, min_length=1, max_length=256)
    totp: str | None = Field(default=None, max_length=16)


def _throttle_key(request: Request) -> str:
    return f"{request.client.host if request.client else '?'}|provision"


async def _find(token: str, request: Request, db: AsyncSession) -> tuple[ProvisionToken, User]:
    key = _throttle_key(request)
    if throttle.blocked(key):
        raise HTTPException(429, "Too many attempts. Try again in a few minutes.")
    row = await db.scalar(select(ProvisionToken).where(ProvisionToken.token_hash == _hash(token)))
    user = await db.get(User, row.user_id) if row else None
    if (
        not row
        or not user
        or user.is_disabled
        or row.used_at is not None
        or row.revoked_at is not None
        or _utc(row.expires_at) <= _now()
    ):
        throttle.fail(key)
        raise HTTPException(410, "This link is invalid, expired or already used")
    return row, user


@router.post("/info")
async def info(body: TokenIn, request: Request, db: AsyncSession = Depends(get_db)):
    """Lets the page decide what to ask for. Does not consume the token."""
    row, user = await _find(body.token, request, db)
    t = await db.get(UserTotp, user.id)
    return {"purpose": row.purpose, "username": user.username, "totp_required": bool(t and t.enabled)}


@router.post("/redeem")
async def redeem(body: RedeemIn, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    row, user = await _find(body.token, request, db)
    key = _throttle_key(request)
    purpose, row_id = row.purpose, row.id
    if purpose == "invite" and not body.password:
        raise HTTPException(400, "Choose a password")
    t = await db.get(UserTotp, user.id)
    if t and t.enabled:
        if totp_throttle.blocked(str(user.id)):
            raise HTTPException(429, "Too many wrong codes. Try again in a few minutes.")
        if not body.totp:
            raise HTTPException(401, "totp_required")
        step = totp.verify(decrypt(t.secret_encrypted, ctx_totp(t.user_id)), body.totp, t.last_step)
        if step is None or not await claim_totp_step(db, user.id, step):
            throttle.fail(key)
            totp_throttle.fail(str(user.id))
            raise HTTPException(401, "Wrong code")
        totp_throttle.reset(str(user.id))
    # Claim atomically: of two concurrent redeems exactly one updates a row.
    claimed = await db.execute(
        update(ProvisionToken)
        .where(
            ProvisionToken.id == row_id,
            ProvisionToken.used_at.is_(None),
            ProvisionToken.revoked_at.is_(None),
            ProvisionToken.expires_at > _now(),
        )
        .values(used_at=_now())
        .execution_options(synchronize_session=False)
    )
    if claimed.rowcount != 1:
        await db.rollback()
        throttle.fail(key)
        raise HTTPException(410, "This link is invalid, expired or already used")
    if purpose == "invite":
        user.password_hash = hash_password(body.password)
        user.must_change_password = False
        user.token_version += 1  # an invite also resets a forgotten password: drop older sessions
    await db.commit()
    await db.refresh(user)
    throttle.reset(key)
    log.info("provision: %s token %s redeemed for user %s", purpose, row_id, user.username)
    await start_session(db, response, request, user)
    await db.commit()
    return {"id": user.id, "username": user.username, "role": user.role, "purpose": purpose}
