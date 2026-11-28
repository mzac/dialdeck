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
import urllib.error
import urllib.request
from functools import lru_cache
from urllib.parse import urlparse

import jwt
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from sqlalchemy import delete, select

from . import config, database
from .models import PushSubscription, SipProfile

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


def _post(sub: PushSubscription, body: bytes, ttl: int) -> int:
    req = urllib.request.Request(
        sub.endpoint,
        data=encrypt(body, sub.p256dh, sub.auth),
        method="POST",
        headers={
            "Authorization": vapid_header(sub.endpoint),
            "Content-Encoding": "aes128gcm",
            "Content-Type": "application/octet-stream",
            "TTL": str(ttl),
            "Urgency": "high",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status
    except urllib.error.HTTPError as e:
        return e.code


async def send_to_user(user_id: int, message: dict, ttl: int = 30) -> int:
    """Push to all of a user's subscribed devices. Returns how many accepted it."""
    async with database.SessionLocal() as db:
        subs = (await db.scalars(select(PushSubscription).where(PushSubscription.user_id == user_id))).all()
        body = json.dumps(message).encode()
        delivered, gone = 0, []
        for sub in subs:
            try:
                status = await asyncio.to_thread(_post, sub, body, ttl)
            except OSError as exc:
                log.warning("push to %s failed: %s", urlparse(sub.endpoint).netloc, exc)
                continue
            if status in (404, 410):  # browser unsubscribed / expired
                gone.append(sub.id)
            elif 200 <= status < 300:
                delivered += 1
            else:
                log.warning("push to %s rejected: HTTP %s", urlparse(sub.endpoint).netloc, status)
        if gone:
            await db.execute(delete(PushSubscription).where(PushSubscription.id.in_(gone)))
            await db.commit()
        return delivered


async def notify_incoming(profile_id: int, caller_num: str, caller_name: str) -> None:
    """Called (via AMI UserEvent) when a call arrives and no browser is online for the profile."""
    async with database.SessionLocal() as db:
        profile = await db.get(SipProfile, profile_id)
    if not profile:
        return
    n = await send_to_user(
        profile.owner_id,
        {
            "type": "call",
            "profile": profile_id,
            "label": profile.label,
            "caller": caller_num,
            "name": caller_name if caller_name and caller_name != caller_num else "",
            "ts": int(time.time() * 1000),
        },
    )
    log.info("incoming call on profile %s while offline: pushed to %d device(s)", profile_id, n)
