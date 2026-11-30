"""WebAuthn level 2 relying party, server side, on top of `cryptography` (no extra dependency).

Scope (documented in docs/security.md): ES256 (-7), EdDSA/Ed25519 (-8) and RS256 (-257) credentials; attestation
"none" model (the statement is ignored, so authenticator provenance is not established); user verification is required
for both registration and sign-in, which is why a passkey counts as MFA.
"""

import base64
import hashlib
import hmac
import ipaddress
import json
import secrets
import time
from dataclasses import dataclass
from urllib.parse import urlparse

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, padding, rsa

from . import cbor, config, sso

CHALLENGE_TTL = 300
FLAG_UP, FLAG_UV, FLAG_BE, FLAG_AT, FLAG_ED = 0x01, 0x04, 0x08, 0x40, 0x80
ALGS = (-7, -8, -257)
MAX_CRED_ID = 1023


class WebAuthnError(ValueError):
    """Verification failed. The message is for the log; the API never echoes it. `reason` is a code for the UI."""

    def __init__(self, msg: str, reason: str = ""):
        super().__init__(msg)
        self.reason = reason


def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def b64u_dec(s: str) -> bytes:
    if not isinstance(s, str) or len(s) > 4096:
        raise WebAuthnError("bad base64url")
    try:
        return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))
    except Exception as e:  # noqa: BLE001
        raise WebAuthnError("bad base64url") from e


# ---- relying party identity ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class RelyingParty:
    origin: str  # https://host[:port]
    rp_id: str  # the host, no port


DEFAULT_PORTS = {"http": 80, "https": 443}


def _from_origin(scheme: str, netloc: str) -> RelyingParty:
    """RelyingParty for scheme://netloc. The origin is serialised the way browsers do: default ports dropped."""
    scheme, netloc = scheme.lower(), netloc.strip().lower()
    try:
        u = urlparse(f"{scheme}://{netloc}")
        host, port = u.hostname or "", u.port
    except ValueError as e:
        raise WebAuthnError("unusable host") from e
    if not host or scheme not in ("http", "https") or u.username or u.password or u.path:
        raise WebAuthnError("unusable host")
    try:
        ipaddress.ip_address(host)
        is_ip = True
    except ValueError:
        is_ip = False
    if is_ip:  # (WebAuthnError is a ValueError: raise outside the try)
        raise WebAuthnError("browsers refuse IP addresses as a passkey RP ID: use a host name", "hostname_required")
    if scheme == "http" and host != "localhost":
        raise WebAuthnError("passkeys need HTTPS (plain http works only on localhost)", "https_required")
    origin = f"{scheme}://{host}" + (f":{port}" if port and port != DEFAULT_PORTS[scheme] else "")
    return RelyingParty(origin=origin, rp_id=host)


def relying_party(request) -> RelyingParty:
    """PUBLIC_URL's origin when the admin set it; otherwise the origin the browser used, as the app sees it: the Host
    header (X-Forwarded-Host only from a peer in FORWARDED_ALLOW_IPS) and the scheme uvicorn resolved from
    X-Forwarded-Proto (same trust rule). A forged Host can't help an attacker: the browser compares the RP ID with
    the page's real origin, and clientDataJSON.origin must equal what we derive here. The path (BASE_PATH) is not part
    of an origin."""
    public = config.PUBLIC_URL
    if public:
        u = urlparse(public)
        return _from_origin(u.scheme, u.netloc)
    headers = request.headers
    host = headers.get("host", "")
    fwd = headers.get("x-forwarded-host")
    if fwd and sso.forwarded_peer_trusted(request.scope):
        host = fwd.split(",")[0].strip()
    return _from_origin(request.url.scheme, host)


def enabled() -> bool:
    return bool(getattr(config, "PASSKEYS_ENABLED", True))


def availability(request) -> tuple[bool, str]:
    """(usable, reason code) for the UI: "" | "disabled" | "https_required" | "hostname_required" | "unusable_host"."""
    if not enabled():
        return False, "disabled"
    try:
        relying_party(request)
    except WebAuthnError as e:
        return False, e.reason or "unusable_host"
    return True, ""


# ---- single-use challenges ----------------------------------------------------------------------------------------

MAX_CHALLENGES = 5000
# Anonymous sign-in challenges live apart from the signed-in ones, so a flood of login/begin can only push out other
# anonymous challenges (oldest first), never a pending registration or re-authentication.
_challenges: dict[tuple, tuple[float, bytes]] = {}
_login_challenges: dict[tuple, tuple[float, bytes]] = {}


def _store(key: tuple) -> dict:
    return _login_challenges if key and key[0] == "login" else _challenges


def new_challenge(key: tuple) -> bytes:
    """A fresh random challenge for `key` (e.g. ("reg", user_id)); replaces any earlier one for the key."""
    now = time.monotonic()
    store = _store(key)
    store.pop(key, None)
    if len(store) >= MAX_CHALLENGES:
        for k in [k for k, (exp, _) in store.items() if exp < now]:
            store.pop(k, None)
        while len(store) >= MAX_CHALLENGES:
            store.pop(next(iter(store)))  # oldest first (dicts keep insertion order)
    ch = secrets.token_bytes(32)
    store[key] = (now + CHALLENGE_TTL, ch)
    return ch


def take_challenge(key: tuple) -> bytes:
    """Remove and return the challenge: it can be used once, whatever the outcome."""
    entry = _store(key).pop(key, None)
    if not entry or entry[0] < time.monotonic():
        raise WebAuthnError("no live challenge")
    return entry[1]


# ---- COSE keys ----------------------------------------------------------------------------------------------------


def load_public_key(cose: bytes):
    """COSE_Key -> (cryptography public key, alg). Checks kty/crv/alg agree and the key is valid."""
    try:
        k = cbor.decode(cose)
    except cbor.CborError as e:
        raise WebAuthnError("bad COSE key") from e
    if not isinstance(k, dict):
        raise WebAuthnError("bad COSE key")

    def i(v):  # a bool is an int to Python (True == 1): not to COSE
        return v if type(v) is int else None

    kty, alg = i(k.get(1)), i(k.get(3))
    try:
        if kty == 2 and alg == -7:  # EC2 / P-256 / ES256
            x, y = k.get(-2), k.get(-3)
            if i(k.get(-1)) != 1 or not (isinstance(x, bytes) and isinstance(y, bytes) and len(x) == len(y) == 32):
                raise WebAuthnError("bad EC key")
            nums = ec.EllipticCurvePublicNumbers(int.from_bytes(x, "big"), int.from_bytes(y, "big"), ec.SECP256R1())
            return nums.public_key(), -7
        if kty == 1 and alg == -8:  # OKP / Ed25519
            x = k.get(-2)
            if i(k.get(-1)) != 6 or not isinstance(x, bytes) or len(x) != 32:
                raise WebAuthnError("bad OKP key")
            return ed25519.Ed25519PublicKey.from_public_bytes(x), -8
        if kty == 3 and alg == -257:  # RSA / RS256
            n, e = k.get(-1), k.get(-2)
            if not (isinstance(n, bytes) and isinstance(e, bytes)) or not 0 < len(e) <= 4:
                raise WebAuthnError("bad RSA key")
            nn, ee = int.from_bytes(n, "big"), int.from_bytes(e, "big")
            if nn.bit_length() < 2048 or nn.bit_length() > 8192 or ee < 65537 or ee % 2 == 0:
                raise WebAuthnError("weak RSA key")
            return rsa.RSAPublicNumbers(ee, nn).public_key(), -257
    except WebAuthnError:
        raise
    except (ValueError, TypeError) as e:  # a point not on the curve, malformed numbers
        raise WebAuthnError("invalid public key") from e
    raise WebAuthnError("unsupported key type")


def _check_signature(key, alg: int, signature: bytes, data: bytes) -> None:
    try:
        if alg == -7:
            key.verify(signature, data, ec.ECDSA(hashes.SHA256()))
        elif alg == -8:
            key.verify(signature, data)
        else:
            key.verify(signature, data, padding.PKCS1v15(), hashes.SHA256())
    except InvalidSignature as e:
        raise WebAuthnError("bad signature") from e


# ---- clientDataJSON and authenticatorData -------------------------------------------------------------------------


def _check_client_data(raw: bytes, typ: str, challenge: bytes, rp: RelyingParty) -> None:
    if len(raw) > 4096:
        raise WebAuthnError("clientDataJSON too large")
    try:
        cd = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as e:
        raise WebAuthnError("bad clientDataJSON") from e
    if not isinstance(cd, dict) or cd.get("type") != typ:
        raise WebAuthnError("wrong ceremony type")
    got = cd.get("challenge")
    if not isinstance(got, str) or not hmac.compare_digest(got.encode(), b64u(challenge).encode()):
        raise WebAuthnError("challenge mismatch")
    if cd.get("origin") != rp.origin:
        raise WebAuthnError("origin mismatch")
    if cd.get("crossOrigin") not in (None, False):
        raise WebAuthnError("cross-origin")


def _check_auth_data_head(ad: bytes, rp: RelyingParty) -> tuple[int, int]:
    """(flags, counter) after checking length, RP ID hash, user presence and user verification."""
    if len(ad) < 37:
        raise WebAuthnError("authData too short")
    if not hmac.compare_digest(ad[:32], hashlib.sha256(rp.rp_id.encode()).digest()):
        raise WebAuthnError("rpIdHash mismatch")
    flags = ad[32]
    if not flags & FLAG_UP or not flags & FLAG_UV:
        raise WebAuthnError("user presence and verification are required")
    return flags, int.from_bytes(ad[33:37], "big")


@dataclass
class NewCredential:
    credential_id: bytes
    public_key: bytes  # COSE_Key bytes
    sign_count: int
    backup_eligible: bool


def verify_registration(
    client_data_json: bytes, attestation_object: bytes, challenge: bytes, rp: RelyingParty
) -> NewCredential:
    _check_client_data(client_data_json, "webauthn.create", challenge, rp)
    try:
        att = cbor.decode(attestation_object)
    except cbor.CborError as e:
        raise WebAuthnError("bad attestationObject") from e
    ad = att.get("authData") if isinstance(att, dict) else None
    if not isinstance(ad, bytes):
        raise WebAuthnError("no authData")
    flags, counter = _check_auth_data_head(ad, rp)
    if not flags & FLAG_AT:
        raise WebAuthnError("no attested credential data")
    if len(ad) < 55:
        raise WebAuthnError("authData too short")
    cid_len = int.from_bytes(ad[53:55], "big")
    if not 16 <= cid_len <= MAX_CRED_ID or len(ad) < 55 + cid_len:
        raise WebAuthnError("bad credential id length")
    cid = ad[55 : 55 + cid_len]
    try:
        _, used = cbor.decode_prefix(ad[55 + cid_len :])
    except cbor.CborError as e:
        raise WebAuthnError("bad COSE key") from e
    cose = ad[55 + cid_len : 55 + cid_len + used]
    if not flags & FLAG_ED and 55 + cid_len + used != len(ad):
        raise WebAuthnError("trailing authData bytes")
    load_public_key(cose)  # must be a key we can verify with
    # The attestation statement (fmt/attStmt) is deliberately ignored: the "none" attestation model.
    return NewCredential(cid, cose, counter, bool(flags & FLAG_BE))


def verify_assertion(
    client_data_json: bytes,
    authenticator_data: bytes,
    signature: bytes,
    challenge: bytes,
    rp: RelyingParty,
    public_key_cose: bytes,
    stored_count: int,
) -> int:
    """Check an authentication response; returns the new signature counter to store. Raises WebAuthnError."""
    _check_client_data(client_data_json, "webauthn.get", challenge, rp)
    _, counter = _check_auth_data_head(authenticator_data, rp)
    key, alg = load_public_key(public_key_cose)
    _check_signature(key, alg, signature, authenticator_data + hashlib.sha256(client_data_json).digest())
    # An authenticator with a counter must only go up; if it doesn't, the credential may have been cloned.
    if (counter or stored_count) and counter <= stored_count:
        raise WebAuthnError("signature counter did not increase (cloned authenticator?)")
    return counter


# ---- fresh-assertion marks (re-authentication) --------------------------------------------------------------------

FRESH_SECONDS = 120
_fresh: dict[tuple[int, str], float] = {}


def mark_fresh(user_id: int, sid: str | None) -> None:
    """The user just proved possession of a passkey (with user verification) in session `sid`."""
    if not sid:
        return
    now = time.monotonic()
    if len(_fresh) > MAX_CHALLENGES:
        for k in [k for k, exp in _fresh.items() if exp < now]:
            _fresh.pop(k, None)
        while len(_fresh) > MAX_CHALLENGES:
            _fresh.pop(next(iter(_fresh)))
    _fresh[(user_id, sid)] = now + FRESH_SECONDS


def consume_fresh(user_id: int, sid: str | None) -> bool:
    """True once per mark, within FRESH_SECONDS, and only from the very session that made it."""
    if not sid:
        return False
    return _fresh.pop((user_id, sid), 0.0) > time.monotonic()


def clear_fresh(user_id: int) -> None:
    """Sign-out, session revocation, token_version bump: forget the user's marks."""
    for k in [k for k in _fresh if k[0] == user_id]:
        _fresh.pop(k, None)
