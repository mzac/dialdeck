"""Web Push (RFC 8030/8291/8292) without extra dependencies: VAPID keys, payload encryption, delivery.

Used to wake a phone for an incoming call when none of the user's browsers is connected.
"""

import asyncio
import base64
import json
import logging
import os
import struct
import time
from dataclasses import dataclass, field
from functools import lru_cache
from urllib.parse import unquote, urlparse

import jwt
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select, update

from . import config, database, netguard, settings
from .models import PushSubscription, SipProfile
from .i18n import localize
from .models_prefs import UserPrefs
from .models_sessions import PushHealth, UserSession, ua_summary

log = logging.getLogger("dialdeck.push")


def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def b64u_decode(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


# ---- VAPID keys -----------------------------------------------------------------------------


@lru_cache
def vapid_key() -> ec.EllipticCurvePrivateKey:
    """Generated once and kept in /data, so browser subscriptions survive restarts."""
    path = config.DATA_DIR / "vapid_private.pem"
    if path.exists():
        return serialization.load_pem_private_key(path.read_bytes(), password=None)
    key = ec.generate_private_key(ec.SECP256R1())
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    )
    path.chmod(0o600)
    return key


def _raw_public(key: ec.EllipticCurvePrivateKey | ec.EllipticCurvePublicKey) -> bytes:
    pub = key.public_key() if isinstance(key, ec.EllipticCurvePrivateKey) else key
    return pub.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def public_key_b64() -> str:
    """applicationServerKey for PushManager.subscribe()."""
    return b64u(_raw_public(vapid_key()))


def vapid_header(endpoint: str) -> str:
    u = urlparse(endpoint)
    token = jwt.encode(
        {"aud": f"{u.scheme}://{u.netloc}", "exp": int(time.time()) + 12 * 3600, "sub": config.VAPID_SUBJECT},
        vapid_key(),
        algorithm="ES256",
    )
    return f"vapid t={token}, k={public_key_b64()}"


# ---- RFC 8291 aes128gcm payload encryption ------------------------------------------------------


def _hkdf(salt: bytes, ikm: bytes, info: bytes, length: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(ikm)


def encrypt(payload: bytes, p256dh: str, auth: str, salt: bytes | None = None) -> bytes:
    ua_public = b64u_decode(p256dh)
    auth_secret = b64u_decode(auth)
    ua_key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_public)
    as_private = ec.generate_private_key(ec.SECP256R1())
    as_public = _raw_public(as_private)
    shared = as_private.exchange(ec.ECDH(), ua_key)

    ikm = _hkdf(auth_secret, shared, b"WebPush: info\x00" + ua_public + as_public, 32)
    salt = salt or os.urandom(16)
    cek = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    ciphertext = AESGCM(cek).encrypt(nonce, payload + b"\x02", None)  # \x02 = last (only) record
    header = salt + struct.pack("!IB", 4096, len(as_public)) + as_public
    return header + ciphertext


# ---- delivery -----------------------------------------------------------------------------------


def allowed_hosts() -> str:
    return (
        str(settings.get("PUSH_ALLOWED_HOSTS"))
        if "PUSH_ALLOWED_HOSTS" in settings.SPECS
        else netguard.PUSH_ALLOWED_DEFAULT
    )


def endpoint_allowed(endpoint: str) -> bool:
    """True for an https URL on a known push service (host list only; DNS is vetted again at delivery)."""
    u = urlparse(endpoint)
    try:
        port = u.port or 443
    except ValueError:
        return False
    return (
        u.scheme == "https" and bool(u.hostname) and not (u.username or u.password)
        and netguard.host_allowed(u.hostname, port, "https", allowed_hosts())
    )  # fmt: skip


async def _post(sub: PushSubscription, body: bytes, ttl: int) -> int:
    """POST to the push service through netguard: allowlisted host, vetted pinned IP, no redirects, no proxies."""
    r = await netguard.fetch(
        sub.endpoint,
        method="POST",
        body=encrypt(body, sub.p256dh, sub.auth),
        headers={
            "Authorization": vapid_header(sub.endpoint),
            "Content-Encoding": "aes128gcm",
            "Content-Type": "application/octet-stream",
            "TTL": str(ttl),
            "Urgency": "high",
        },
        max_bytes=65536,
        timeout=10,
        purpose="push",
        allowed=allowed_hosts(),
        allow_private=False,
        follow_redirects=False,
    )
    return r.status


async def _deliver(db, sub: PushSubscription, body: bytes, ttl: int) -> tuple[bool, int | None]:
    """Send one push and record the outcome in push_health. 404/410 delete the subscription (and mark its device).
    Returns (accepted, http status or None). The caller commits."""
    status: int | None = None
    error = ""
    try:
        status = await _post(sub, body, ttl)
    except Exception as exc:  # noqa: BLE001  (network error, bad keys...)
        log.warning("push to %s failed: %s", urlparse(sub.endpoint).netloc, exc)
        error = type(exc).__name__
    now = datetime.now(timezone.utc)
    health = await db.get(PushHealth, sub.id)
    if health is None:
        health = PushHealth(subscription_id=sub.id, fail_count=0)
        db.add(health)
    health.last_status = status
    if status is not None and 200 <= status < 300:
        health.last_ok_at, health.last_error, health.fail_count, health.failing_since = now, "", 0, None
        return True, status
    if status in (404, 410):  # browser unsubscribed / expired: forget it, but remember which device lost it
        if health.session_id:
            await db.execute(update(UserSession).where(UserSession.id == health.session_id).values(push_expired_at=now))
        await db.execute(delete(PushSubscription).where(PushSubscription.id == sub.id))
        db.expunge(health)
        return False, status
    if status is not None:
        log.warning("push to %s rejected: HTTP %s", urlparse(sub.endpoint).netloc, status)
    health.last_fail_at = now
    health.last_error = error or f"HTTP {status}"
    health.fail_count = (health.fail_count or 0) + 1
    health.failing_since = health.failing_since or now
    return False, status


def _session_cutoff() -> datetime:
    """Sessions idle longer than this are expired (same horizon auth._prune_sessions uses)."""
    from .auth import session_horizon

    return datetime.now(timezone.utc) - timedelta(hours=session_horizon() + 24)


async def send_to_user(user_id: int, message: dict, ttl: int = 30, exclude_session: str | None = None) -> int:
    """Push to all of a user's subscribed devices. Returns how many accepted it."""
    async with database.SessionLocal() as db:
        q = select(PushSubscription).where(PushSubscription.user_id == user_id)
        if exclude_session:
            skip = select(PushHealth.subscription_id).where(PushHealth.session_id == exclude_session)
            q = q.where(PushSubscription.id.not_in(skip))
        # Skip devices whose bound session is gone, revoked or long expired (a signed-out browser must not ring).
        live = select(PushHealth.subscription_id).join(UserSession, UserSession.id == PushHealth.session_id)
        live = live.where(UserSession.revoked.is_(False), UserSession.last_seen_at >= _session_cutoff())
        bound = select(PushHealth.subscription_id).where(PushHealth.session_id.is_not(None))
        q = q.where(PushSubscription.id.not_in(bound) | PushSubscription.id.in_(live))
        subs = (await db.scalars(q)).all()
        prefs = await db.get(UserPrefs, user_id)
        body = json.dumps(localize(message, prefs.language if prefs else ""), ensure_ascii=False).encode()
        delivered = 0
        for sub in subs:
            ok, _ = await _deliver(db, sub, body, ttl)
            delivered += ok
        await db.commit()
        return delivered


async def send_to_session(user_id: int, sid: str, message: dict, ttl: int = 60) -> tuple[bool, int | None] | None:
    """Push to one device (the subscription bound to its session). None if that device has no subscription."""
    async with database.SessionLocal() as db:
        sub = await db.scalar(
            select(PushSubscription)
            .join(PushHealth, PushHealth.subscription_id == PushSubscription.id)
            .where(PushSubscription.user_id == user_id, PushHealth.session_id == sid)
        )
        if sub is None:
            return None
        prefs = await db.get(UserPrefs, user_id)
        body = json.dumps(localize(message, prefs.language if prefs else ""), ensure_ascii=False).encode()
        result = await _deliver(db, sub, body, ttl)
        await db.commit()
        return result


async def notify_signin(user_id: int, new_sid: str, user_agent: str) -> None:
    """A new device signed in: tell the user's other devices. Coarse browser/OS and time only, never an IP."""
    try:
        await send_to_user(
            user_id,
            {
                "type": "signin",
                "device": ua_summary(user_agent),
                "title": "New sign-in",
                "body": f"New sign-in: {ua_summary(user_agent)}",
                "tk": "push.signin.title",
                "bk": "push.signin.body",
                "bp": {"device": ua_summary(user_agent)},
                "ts": int(time.time() * 1000),
            },
            ttl=3600,
            exclude_session=new_sid,
        )
    except Exception:  # noqa: BLE001  an alert must never break a login
        log.exception("sign-in alert failed")


_ringing: dict[str, asyncio.Event] = {}  # uid -> set once the "ringing" push for that call has been delivered


def begin_ringing(uid: str) -> None:
    """Called synchronously when the offline call is seen: later missed/ended pushes wait for the ringing push."""
    if uid:
        _ringing.setdefault(uid, asyncio.Event())


async def _after_ringing(uid: str, pop: bool = False) -> None:
    ev = _ringing.pop(uid, None) if pop else _ringing.get(uid)
    if ev is not None and not ev.is_set():
        try:
            await asyncio.wait_for(ev.wait(), 15)
        except asyncio.TimeoutError:
            pass


async def send_to_line(profile: SipProfile, message: dict, ttl: int = 30) -> int:
    """Push to everyone who has this line: its owner and, for a shared line, every member."""
    from .profiles import audience

    async with database.SessionLocal() as db:
        users = await audience(db, profile)
    return sum([await send_to_user(uid, message, ttl=ttl) for uid in users])


async def notify_incoming(profile_id: int, caller_num: str, caller_name: str, uid: str = "") -> None:
    """Called (via AMI UserEvent) when a call arrives and no browser is online for the profile."""
    try:
        await _notify_incoming(profile_id, caller_num, caller_name, uid)
    finally:
        if uid in _ringing:
            _ringing[uid].set()


async def _notify_incoming(profile_id: int, caller_num: str, caller_name: str, uid: str) -> None:
    async with database.SessionLocal() as db:
        profile = await db.get(SipProfile, profile_id)
    if not profile:
        return
    n = await send_to_line(
        profile,
        {
            "type": "call",
            "uid": uid,
            "profile": profile_id,
            "label": profile.label,
            "caller": caller_num,
            "name": caller_name if caller_name and caller_name != caller_num else "",
            "ts": int(time.time() * 1000),
        },
    )
    log.info("incoming call on profile %s while offline: pushed to %d device(s)", profile_id, n)


# ---- clearing / replacing the ringing notification -------------------------------------------------------------

OFFLINE_WAIT_MAX_AGE = 300  # seconds; a lost End event must not leave an entry (and its channel name) around forever


@dataclass
class OfflineWait:
    """An inbound call that triggered a "wake up" push and is still alive (waiting, ringing or talking)."""

    profile_id: int
    channel: str
    caller: str
    name: str
    started: float = field(default_factory=time.monotonic)
    declined: bool = False
    answered: bool = False  # bridged to a device: too late to decline, and the ringing notification is already cleared


# Active offline-wait calls: channel uniqueid -> wait. Filled from DialDeckIncomingOffline, drained by DialDeckCallEnd.
offline_waits: dict[str, OfflineWait] = {}


def _prune_waits() -> None:
    cutoff = time.monotonic() - OFFLINE_WAIT_MAX_AGE
    for uid in [u for u, w in offline_waits.items() if w.started < cutoff]:
        del offline_waits[uid]


def _field(v: str | None, limit: int = 128) -> str:
    return "".join(c for c in unquote(v or "") if ord(c) >= 32)[:limit]


def forget_profile(profile_id: int) -> None:
    """The account was deleted: drop its waiting calls."""
    for uid in [u for u, w in offline_waits.items() if w.profile_id == profile_id]:
        del offline_waits[uid]
        _ringing.pop(uid, None)


def waits_for_profile(profile_id: int) -> list[OfflineWait]:
    _prune_waits()
    return [w for w in offline_waits.values() if w.profile_id == profile_id and not w.declined]


async def handle_event(ev: dict[str, str]) -> None:
    """AMI UserEvents: remember offline-wait calls; when one ends, replace/close the ringing notification."""
    kind = ev.get("UserEvent")
    if ev.get("Event") == "BridgeEnter":  # the waiting call was picked up: stop offering Decline everywhere
        uid = _field(ev.get("Uniqueid"), 64)
        w = offline_waits.get(uid)
        if w is not None and not w.answered and not w.declined:
            w.answered = True
            await _after_ringing(uid)
            async with database.SessionLocal() as db:
                profile = await db.get(SipProfile, w.profile_id)
            if profile:
                await send_to_line(profile, {"type": "call-ended", "profile": w.profile_id}, ttl=60)
        return
    if kind == "DialDeckIncomingOffline":
        try:
            pid = int(ev.get("Profile", ""))
        except ValueError:
            return
        uid, channel = _field(ev.get("Uniqueid"), 64), _field(ev.get("Channel"), 128)
        if uid and channel:
            _prune_waits()
            offline_waits[uid] = OfflineWait(pid, channel, _field(ev.get("CallerNum")), _field(ev.get("CallerName")))
            if len(_ringing) > 200:
                _ringing.clear()
        return
    if kind != "DialDeckCallEnd":
        return
    uid = _field(ev.get("Uniqueid"), 64)
    wait = offline_waits.pop(uid, None)
    if wait is None:
        return
    await _after_ringing(uid, pop=True)
    if wait.answered:  # already told every device when it was picked up
        return
    from .api.history import disposition_for

    try:
        answered = max(int(ev.get("Answered", "0") or 0), 0)
    except ValueError:
        answered = 0
    try:
        cause: int | None = int(ev.get("Cause", ""))
    except ValueError:
        cause = None
    disposition = disposition_for("in", ev.get("Status", ""), answered, cause)
    async with database.SessionLocal() as db:
        profile = await db.get(SipProfile, wait.profile_id)
    if not profile:
        return
    if disposition == "missed" and not wait.declined:
        from . import historyjobs

        from .profiles import audience

        async with database.SessionLocal() as db:
            users = await audience(db, profile)
        rest = []
        for uid in users:
            if await historyjobs.wants_digest(uid):  # J3: batched into one push after 15 min quiet
                historyjobs.add_missed(uid, wait.profile_id, profile.label, wait.caller, wait.name)
            else:
                rest.append(uid)
        if not rest:
            return
        message = {
            "type": "missed",
            "profile": wait.profile_id,
            "label": profile.label,
            "caller": wait.caller,
            "name": wait.name if wait.name and wait.name != wait.caller else "",
            "ts": int(time.time() * 1000),
        }
        for uid in rest:
            await send_to_user(uid, message, ttl=300)
    else:  # answered here/elsewhere or declined: just take the ringing notification away
        await send_to_line(profile, {"type": "call-ended", "profile": wait.profile_id}, ttl=60)


async def decline(profile_id: int, uid: str) -> bool:
    """Hang up one caller still waiting for this profile's phone (AMI Hangup, cause 21 = call rejected).

    Only the call named by `uid`, only if it belongs to the profile and nobody has answered it yet.
    """
    from .asterisk.manager import asterisk

    _prune_waits()
    w = offline_waits.get(uid)
    if not w or w.profile_id != profile_id or w.declined or w.answered:
        return False
    try:
        if await asterisk.hangup_channel(w.channel, 21):
            w.declined = True
            return True
    except Exception as exc:  # noqa: BLE001
        log.warning("could not hang up %s: %s", w.channel, exc)
    return False
