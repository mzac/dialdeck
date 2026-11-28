"""Key derivation and AES-256-GCM encryption for SIP passwords at rest."""

import base64
import os
from functools import lru_cache

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from . import config


@lru_cache
def derive(purpose: str) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=b"dialdeck", info=purpose.encode()).derive(
        config.secret_key()
    )


def encrypt(plaintext: str) -> str:
    nonce = os.urandom(12)
    ct = AESGCM(derive("sip-secrets")).encrypt(nonce, plaintext.encode(), b"dialdeck-v1")
    return "v1:" + base64.b64encode(nonce + ct).decode()


def decrypt(token: str) -> str:
    if not token.startswith("v1:"):
        raise ValueError("unknown ciphertext version")
    raw = base64.b64decode(token[3:])
    return AESGCM(derive("sip-secrets")).decrypt(raw[:12], raw[12:], b"dialdeck-v1").decode()
