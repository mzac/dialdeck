"""Ciphertext formats: v2 is bound to its context (AAD), legacy v1 still decrypts; rekey moves everything."""

import base64
import json
import os

import pytest
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import select

from backend import crypto, database
from backend.cli import rekey_all
from backend.models import SipProfile
from backend.models_ops import UserTotp
from backend.models_settings import AppSetting


def _v1(plain: str) -> str:
    nonce = os.urandom(12)
    return (
        "v1:"
        + base64.b64encode(
            nonce + AESGCM(crypto.derive("sip-secrets")).encrypt(nonce, plain.encode(), b"dialdeck-v1")
        ).decode()
    )


def test_v2_roundtrip_and_context_binding():
    ct = crypto.encrypt("hunter2", crypto.ctx_profile(7))
    assert ct.startswith("v2:") and "hunter2" not in ct
    assert crypto.decrypt(ct, crypto.ctx_profile(7)) == "hunter2"
    for wrong in (crypto.ctx_profile(8), crypto.ctx_carddav(7), crypto.ctx_totp(7), ""):
        with pytest.raises(InvalidTag):
            crypto.decrypt(ct, wrong)


def test_legacy_v1_still_decrypts_with_any_context():
    ct = _v1("old-secret")
    assert crypto.decrypt(ct, crypto.ctx_profile(3)) == "old-secret"
    assert not crypto.is_current(ct) and crypto.is_current(crypto.encrypt("x", "c"))


def test_unknown_version_and_other_key_rejected():
    with pytest.raises(ValueError):
        crypto.decrypt("v9:AAAA")
    ct = crypto.encrypt("x", "c", secret=b"k" * 40)
    with pytest.raises(InvalidTag):
        crypto.decrypt(ct, "c")
    assert crypto.decrypt(ct, "c", secret=b"k" * 40) == "x"


async def test_rekey_moves_v1_and_v2_to_new_key(app, make_user):
    alice = await make_user("alice")
    me = (await alice.get("/api/auth/me")).json()
    uid = me["id"]
    new = b"n" * 40
    async with database.SessionLocal() as db:
        db.add(SipProfile(owner_id=uid, label="a", server_host="pbx.example.com", username="1001",
                          secret_ciphertext=_v1("sip-pw")))  # fmt: skip
        db.add(UserTotp(user_id=uid, secret_encrypted=crypto.encrypt("TOTPSEED", crypto.ctx_totp(uid)), enabled=False))
        db.add(
            AppSetting(
                key="TURN_PASSWORD", value_json=json.dumps(crypto.encrypt("turn", crypto.ctx_setting("TURN_PASSWORD")))
            )
        )
        await db.commit()
        counts = await rekey_all(db, crypto.config.secret_key(), new)
        assert counts["profiles"] == 1 and counts["totp"] == 1 and counts["settings"] == 1
        p = (await db.scalars(select(SipProfile).where(SipProfile.owner_id == uid))).first()
        assert p.secret_ciphertext.startswith("v2:")
        assert crypto.decrypt(p.secret_ciphertext, crypto.ctx_profile(uid), new) == "sip-pw"
        with pytest.raises(InvalidTag):
            crypto.decrypt(p.secret_ciphertext, crypto.ctx_profile(uid))
        t = await db.get(UserTotp, uid)
        assert crypto.decrypt(t.secret_encrypted, crypto.ctx_totp(uid), new) == "TOTPSEED"
