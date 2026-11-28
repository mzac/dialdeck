"""Web Push: our RFC 8291 encryption must decrypt with the receiver's keys; API stores subscriptions per user."""

import struct

from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from backend import push


def _receiver():
    key = ec.generate_private_key(ec.SECP256R1())
    raw = push._raw_public(key)
    auth = b"0123456789abcdef"
    return key, push.b64u(raw), push.b64u(auth), raw, auth


def _decrypt(body: bytes, key, ua_public: bytes, auth: bytes) -> bytes:
    salt, (rs, idlen) = body[:16], struct.unpack("!IB", body[16:21])
    as_public = body[21 : 21 + idlen]
    shared = key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_public))
    ikm = push._hkdf(auth, shared, b"WebPush: info\x00" + ua_public + as_public, 32)
    cek = push._hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = push._hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    assert rs == 4096
    plain = AESGCM(cek).decrypt(nonce, body[21 + idlen :], None)
    assert plain.endswith(b"\x02")
    return plain[:-1]


def test_encrypt_roundtrip():
    key, p256dh, auth_b64, raw, auth = _receiver()
    body = push.encrypt(b'{"type":"call"}', p256dh, auth_b64)
    assert _decrypt(body, key, raw, auth) == b'{"type":"call"}'


def test_vapid_header_is_es256_for_endpoint_origin():
    import jwt

    h = push.vapid_header("https://fcm.googleapis.com/fcm/send/abc")
    token = h.split("t=")[1].split(",")[0]
    pub = push.vapid_key().public_key()
    claims = jwt.decode(token, pub, algorithms=["ES256"], audience="https://fcm.googleapis.com")
    assert claims["sub"].startswith(("https://", "mailto:"))
    assert h.endswith(f"k={push.public_key_b64()}")


async def test_subscribe_is_per_user(make_user):
    alice = await make_user("alice")
    bob = await make_user("bob")
    _, p256dh, auth, _, _ = _receiver()
    sub = {"endpoint": "https://push.example.com/abc", "keys": {"p256dh": p256dh, "auth": auth}}
    assert (await alice.get("/api/push/key")).json()["public_key"] == push.public_key_b64()
    assert (await alice.post("/api/push/subscribe", json=sub)).status_code == 200
    # bob can't unsubscribe alice's device
    await bob.post("/api/push/unsubscribe", json={"endpoint": sub["endpoint"]})
    from backend import database
    from backend.models import PushSubscription
    from sqlalchemy import select

    async with database.SessionLocal() as db:
        rows = (await db.scalars(select(PushSubscription))).all()
    assert len(rows) == 1
    assert (await alice.post("/api/push/subscribe", json={**sub, "endpoint": "http://insecure"})).status_code == 422
    bad = {**sub, "endpoint": "https://push.example.com/x", "keys": {"p256dh": "nope", "auth": auth}}
    assert (await alice.post("/api/push/subscribe", json=bad)).status_code == 422


async def test_ami_parser_keeps_first_duplicate_header():
    import asyncio

    from backend.asterisk.ami import _read_message

    r = asyncio.StreamReader()
    r.feed_data(b"Event: UserEvent\r\nProfile: 1\r\nCallerName: x\r\nProfile: 2\r\n\r\n")
    msg = await _read_message(r)
    assert msg["Profile"] == "1"
