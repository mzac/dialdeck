"""Key derivation and AES-256-GCM encryption for secrets at rest (SIP/CardDAV passwords, TOTP seeds, settings).

Formats:
  v2:<b64(nonce+ct)>  AAD = "dialdeck-v2:<context>". The context names the table, column and owner/row the value
                      belongs to, so a ciphertext copied into another row, column or user's record fails to decrypt.
  v1:<b64(nonce+ct)>  legacy, AAD = "dialdeck-v1" (no binding). Still readable; it is rewritten as v2 the next time the
                      value is saved (or all at once with `python -m backend.cli rekey`).
"""

import base64
import os
from functools import lru_cache

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from . import config


def _hkdf(purpose: str, secret: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=b"dialdeck", info=purpose.encode()).derive(secret)


@lru_cache
def derive(purpose: str) -> bytes:
    return _hkdf(purpose, config.secret_key())


def _key(secret: bytes | None) -> bytes:
    return derive("sip-secrets") if secret is None else _hkdf("sip-secrets", secret)


# Contexts: one helper per encrypted column, so call sites can't drift apart.
def ctx_profile(owner_id: int) -> str:
    return f"sip_profiles.secret_ciphertext:{owner_id}"


def ctx_carddav(owner_id: int) -> str:
    return f"carddav_accounts.secret_ciphertext:{owner_id}"


def ctx_totp(user_id: int) -> str:
    return f"user_totp.secret_encrypted:{user_id}"


def ctx_setting(key: str) -> str:
    return f"app_settings.value_json:{key}"


def encrypt(plaintext: str, context: str = "", secret: bytes | None = None) -> str:
    nonce = os.urandom(12)
    ct = AESGCM(_key(secret)).encrypt(nonce, plaintext.encode(), f"dialdeck-v2:{context}".encode())
    return "v2:" + base64.b64encode(nonce + ct).decode()


def decrypt(token: str, context: str = "", secret: bytes | None = None) -> str:
    if token.startswith("v2:"):
        aad = f"dialdeck-v2:{context}".encode()
    elif token.startswith("v1:"):
        aad = b"dialdeck-v1"
    else:
        raise ValueError("unknown ciphertext version")
    raw = base64.b64decode(token[3:])
    return AESGCM(_key(secret)).decrypt(raw[:12], raw[12:], aad).decode()


def is_current(token: str) -> bool:
    return token.startswith("v2:")
