"""Passkeys (M1): a software authenticator builds real attestation / assertion objects with `cryptography` keys."""

import hashlib
import json
import os
import struct
import time

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, padding, rsa

from backend import config, models_passkeys, webauthn  # noqa: F401  (models import registers the tables)
from backend.api import passkeys as passkeys_api
from backend.main import app as _app

from .conftest import _client

if not any(getattr(r, "path", "").startswith("/api/passkeys") for r in _app.routes):  # the integrator adds it to main
    _app.include_router(passkeys_api.router)
    n = len(passkeys_api.router.routes)
    _app.router.routes[:0] = [_app.router.routes.pop() for _ in range(n)][::-1]  # ahead of the SPA catch-all

ORIGIN = "https://dd.example.com"
RP_ID = "dd.example.com"
b64u = webauthn.b64u


# ---- tiny CBOR encoder + software authenticator -------------------------------------------------------------------


def enc(v) -> bytes:
    def head(major, n):
        if n < 24:
            return bytes([major << 5 | n])
        for info, size in ((24, 1), (25, 2), (26, 4), (27, 8)):
            if n < 1 << (8 * size):
                return bytes([major << 5 | info]) + n.to_bytes(size, "big")
        raise ValueError

    if isinstance(v, bool):
        return b"\xf5" if v else b"\xf4"
    if isinstance(v, int):
        return head(0, v) if v >= 0 else head(1, -1 - v)
    if isinstance(v, bytes):
        return head(2, len(v)) + v
    if isinstance(v, str):
        return head(3, len(v.encode())) + v.encode()
    if isinstance(v, dict):
        return head(5, len(v)) + b"".join(enc(k) + enc(x) for k, x in v.items())
    raise TypeError(v)


class Authenticator:
    def __init__(self, alg=-7):
        self.alg = alg
        self.cred_id = os.urandom(32)
        self.counter = 0
        self.handle = None
        if alg == -7:
            self.key = ec.generate_private_key(ec.SECP256R1())
            n = self.key.public_key().public_numbers()
            self.cose = enc({1: 2, 3: -7, -1: 1, -2: n.x.to_bytes(32, "big"), -3: n.y.to_bytes(32, "big")})
        elif alg == -8:
            self.key = ed25519.Ed25519PrivateKey.generate()
            raw = self.key.public_key().public_bytes_raw()
            self.cose = enc({1: 1, 3: -8, -1: 6, -2: raw})
        else:
            self.key = rsa.generate_private_key(65537, 2048)
            n = self.key.public_key().public_numbers()
            self.cose = enc({1: 3, 3: -257, -1: n.n.to_bytes(256, "big"), -2: n.e.to_bytes(3, "big")})

    def _client_data(self, typ, challenge_b64, origin):
        return json.dumps({"type": typ, "challenge": challenge_b64, "origin": origin, "crossOrigin": False}).encode()

    def create(self, options, origin=ORIGIN, rp_id=RP_ID, flags=0x45, label="") -> dict:
        self.handle = options["user"]["id"]
        cd = self._client_data("webauthn.create", options["challenge"], origin)
        ad = (
            hashlib.sha256(rp_id.encode()).digest()
            + bytes([flags])
            + struct.pack(">I", self.counter)
            + b"\x00" * 16
            + struct.pack(">H", len(self.cred_id))
            + self.cred_id
            + self.cose
        )
        att = enc({"fmt": "none", "attStmt": {}, "authData": ad})
        return {
            "credential": {
                "id": b64u(self.cred_id),
                "response": {"clientDataJSON": b64u(cd), "attestationObject": b64u(att), "transports": ["internal"]},
            },
            "label": label,
        }

    def sign(self, data: bytes) -> bytes:
        if self.alg == -7:
            return self.key.sign(data, ec.ECDSA(hashes.SHA256()))
        if self.alg == -8:
            return self.key.sign(data)
        return self.key.sign(data, padding.PKCS1v15(), hashes.SHA256())

    def get(self, options, origin=ORIGIN, rp_id=RP_ID, flags=0x05, counter=None, handle="auto") -> dict:
        self.counter = self.counter + 1 if counter is None else counter
        cd = self._client_data("webauthn.get", options["challenge"], origin)
        ad = hashlib.sha256(rp_id.encode()).digest() + bytes([flags]) + struct.pack(">I", self.counter)
        sig = self.sign(ad + hashlib.sha256(cd).digest())
        return {
            "credential": {
                "id": b64u(self.cred_id),
                "response": {
                    "clientDataJSON": b64u(cd),
                    "authenticatorData": b64u(ad),
                    "signature": b64u(sig),
                    "userHandle": self.handle if handle == "auto" else handle,
                },
            }
        }


# ---- fixtures / helpers -------------------------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _passkey_env(monkeypatch):
    monkeypatch.setattr(config, "PUBLIC_URL", ORIGIN, raising=False)
    for t in (passkeys_api.begin_throttle, passkeys_api.finish_throttle):
        t.failures.clear()
    webauthn._challenges.clear()
    webauthn._fresh.clear()


async def add_passkey(client, auth, password=None, label="Laptop"):
    r = await client.post("/api/passkeys/register/begin", json={"password": password} if password else {})
    assert r.status_code == 200, r.text
    r = await client.post("/api/passkeys/register/finish", json=auth.create(r.json(), label=label))
    assert r.status_code == 200, r.text
    return r.json()


async def passkey_login(app, auth, **kw):
    """Fresh browser: begin, then finish. Returns (client, response)."""
    c = await _client(app)
    opts = (await c.post("/api/passkeys/login/begin")).json()
    r = await c.post("/api/passkeys/login/finish", json=auth.get(opts, **kw))
    return c, r


# ---- happy paths --------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("alg", [-7, -8, -257])
async def test_register_and_sign_in_without_a_password(app, admin, make_user, alg):
    bob = await make_user("bob")
    auth = Authenticator(alg)
    item = await add_passkey(bob, auth)
    assert item["label"] == "Laptop" and item["transports"] == ["internal"]
    listing = (await bob.get("/api/passkeys")).json()
    assert listing["available"] is True and len(listing["items"]) == 1
    assert "public_key" not in json.dumps(listing) and "credential_id" not in json.dumps(listing)

    c, r = await passkey_login(app, auth)
    assert r.status_code == 200, r.text
    assert r.json()["username"] == "bob"
    assert (await c.get("/api/auth/me")).json()["username"] == "bob"  # a real session, set by the cookie
    stored = (await bob.get("/api/passkeys")).json()["items"][0]
    assert stored["last_used_at"] is not None
    assert stored["created_at"].endswith("+00:00") and stored["last_used_at"].endswith("+00:00")
    await c.aclose()


async def test_login_hint_and_begin_options(app, admin):
    c = await _client(app)
    assert (await c.get("/api/auth/hint")).json()["passkeys"] is True
    opts = (await c.post("/api/passkeys/login/begin")).json()
    assert opts["rpId"] == RP_ID and opts["userVerification"] == "required" and opts["allowCredentials"] == []
    assert len(webauthn.b64u_dec(opts["challenge"])) == 32
    await c.aclose()


async def test_registration_options(app, admin, make_user):
    bob = await make_user("bob")
    opts = (await bob.post("/api/passkeys/register/begin", json={})).json()  # fresh session: no password needed
    assert opts["rp"]["id"] == RP_ID and opts["attestation"] == "none"
    assert opts["authenticatorSelection"]["userVerification"] == "required"
    assert [p["alg"] for p in opts["pubKeyCredParams"]] == [-7, -8, -257]
    assert opts["user"]["name"] == "bob" and opts["user"]["id"] != "2"  # random handle, not the integer id
    again = (await bob.post("/api/passkeys/register/begin", json={})).json()
    assert again["user"]["id"] == opts["user"]["id"] and again["challenge"] != opts["challenge"]


async def test_passkey_login_skips_totp_but_password_login_still_asks(app, admin, make_user):
    bob = await make_user("bob")
    secret = (await bob.post("/api/auth/totp/setup", json={"password": "second-pass-1"})).json()["secret"]
    from backend import totp

    code = totp.code_at(secret, int(time.time() // 30))
    assert (await bob.post("/api/auth/totp/enable", json={"code": code})).status_code == 200
    auth = Authenticator()
    await add_passkey(bob, auth, password="second-pass-1")

    c = await _client(app)
    r = await c.post("/api/auth/login", json={"username": "bob", "password": "second-pass-1"})
    assert r.status_code == 401 and r.json()["detail"] == "totp_required"
    c2, r = await passkey_login(app, auth)
    assert r.status_code == 200  # no code asked
    assert (await c2.get("/api/auth/me")).status_code == 200


# ---- refusals -----------------------------------------------------------------------------------------------------


async def test_replayed_login_challenge_and_assertion_refused(app, admin, make_user):
    bob = await make_user("bob")
    auth = Authenticator()
    await add_passkey(bob, auth)
    c = await _client(app)
    opts = (await c.post("/api/passkeys/login/begin")).json()
    body = auth.get(opts)
    assert (await c.post("/api/passkeys/login/finish", json=body)).status_code == 200
    # the very same assertion again (challenge spent, cookie gone)
    c2 = await _client(app)
    assert (await c2.post("/api/passkeys/login/finish", json=body)).status_code == 401
    # even with the cookie of the first browser re-presented
    c.cookies.set(passkeys_api.LOGIN_COOKIE, "stolen")
    assert (await c.post("/api/passkeys/login/finish", json=body)).status_code == 401


async def test_login_challenge_is_bound_to_the_requesting_browser(app, admin, make_user):
    bob = await make_user("bob")
    auth = Authenticator()
    await add_passkey(bob, auth)
    victim = await _client(app)
    opts = (await victim.post("/api/passkeys/login/begin")).json()
    attacker = await _client(app)  # has no cookie for that challenge
    assert (await attacker.post("/api/passkeys/login/finish", json=auth.get(opts))).status_code == 401


async def test_replayed_registration_challenge_refused(app, admin, make_user):
    bob = await make_user("bob")
    auth = Authenticator()
    opts = (await bob.post("/api/passkeys/register/begin", json={})).json()
    body = auth.create(opts)
    assert (await bob.post("/api/passkeys/register/finish", json=body)).status_code == 200
    assert (await bob.post("/api/passkeys/register/finish", json=body)).status_code == 400
    assert len((await bob.get("/api/passkeys")).json()["items"]) == 1


async def test_registration_refuses_wrong_origin_rp_and_missing_uv(app, admin, make_user):
    bob = await make_user("bob")
    for kw in ({"origin": "https://evil.example"}, {"rp_id": "evil.example"}, {"flags": 0x41}, {"flags": 0x05}):
        opts = (await bob.post("/api/passkeys/register/begin", json={})).json()
        r = await bob.post("/api/passkeys/register/finish", json=Authenticator().create(opts, **kw))
        assert r.status_code == 400, kw
    assert (await bob.get("/api/passkeys")).json()["items"] == []


async def test_login_refuses_wrong_origin_rp_and_missing_uv(app, admin, make_user):
    bob = await make_user("bob")
    auth = Authenticator()
    await add_passkey(bob, auth)
    for kw in ({"origin": "https://evil.example"}, {"rp_id": "evil.example"}, {"flags": 0x01}, {"flags": 0x04}):
        _, r = await passkey_login(app, auth, **kw)
        assert r.status_code == 401, kw
    _, r = await passkey_login(app, auth)  # and the genuine one still works
    assert r.status_code == 200


async def test_forged_signature_refused(app, admin, make_user):
    bob = await make_user("bob")
    await add_passkey(bob, Authenticator())
    impostor = Authenticator()
    real = (await bob.get("/api/passkeys")).json()
    assert real["items"]
    # same credential id, different private key
    bob_auth = Authenticator()
    await add_passkey(bob, bob_auth)
    impostor.cred_id = bob_auth.cred_id
    impostor.handle = bob_auth.handle
    _, r = await passkey_login(app, impostor)
    assert r.status_code == 401


async def test_counter_regression_refused(app, admin, make_user):
    bob = await make_user("bob")
    auth = Authenticator()
    await add_passkey(bob, auth)
    assert (await passkey_login(app, auth, counter=5))[1].status_code == 200
    assert (await passkey_login(app, auth, counter=5))[1].status_code == 401  # not above the stored 5
    assert (await passkey_login(app, auth, counter=3))[1].status_code == 401  # went backwards
    assert (await passkey_login(app, auth, counter=0))[1].status_code == 401  # reset to zero after counting
    assert (await passkey_login(app, auth, counter=6))[1].status_code == 200


async def test_authenticators_without_a_counter_are_fine(app, admin, make_user):
    bob = await make_user("bob")
    auth = Authenticator()
    await add_passkey(bob, auth)
    assert (await passkey_login(app, auth, counter=0))[1].status_code == 200
    assert (await passkey_login(app, auth, counter=0))[1].status_code == 200


async def test_disabled_user_cannot_sign_in(app, admin, make_user):
    bob = await make_user("bob")
    auth = Authenticator()
    await add_passkey(bob, auth)
    uid = next(u["id"] for u in (await admin.get("/api/users")).json() if u["username"] == "bob")
    assert (await admin.patch(f"/api/users/{uid}", json={"is_disabled": True})).status_code == 200
    c, r = await passkey_login(app, auth)
    assert r.status_code == 401
    assert (await c.get("/api/auth/me")).status_code == 401
    assert (await admin.patch(f"/api/users/{uid}", json={"is_disabled": False})).status_code == 200
    assert (await passkey_login(app, auth))[1].status_code == 200


async def test_token_version_bump_still_signs_out_passkey_sessions(app, admin, make_user):
    bob = await make_user("bob")
    auth = Authenticator()
    await add_passkey(bob, auth)
    c, r = await passkey_login(app, auth)
    assert r.status_code == 200
    assert (await bob.post("/api/auth/logout-others")).status_code == 200
    assert (await c.get("/api/auth/me")).status_code == 401


async def test_throttle_on_repeated_failures(app, admin, make_user):
    bob = await make_user("bob")
    auth = Authenticator()
    await add_passkey(bob, auth)
    for _ in range(10):
        assert (await passkey_login(app, auth, origin="https://evil.example"))[1].status_code == 401
    assert (await passkey_login(app, auth))[1].status_code == 429


# ---- ownership ----------------------------------------------------------------------------------------------------


async def test_other_users_passkey_is_not_visible_or_deletable(app, admin, make_user):
    bob = await make_user("bob")
    carol = await make_user("carol")
    item = await add_passkey(bob, Authenticator())
    assert (await carol.get("/api/passkeys")).json()["items"] == []
    assert (await carol.patch(f"/api/passkeys/{item['id']}", json={"label": "mine now"})).status_code == 404
    r = await carol.post(f"/api/passkeys/{item['id']}/delete", json={"password": "second-pass-1"})
    assert r.status_code == 404
    assert len((await bob.get("/api/passkeys")).json()["items"]) == 1


async def test_user_handle_must_match_the_credentials_owner(app, admin, make_user):
    bob = await make_user("bob")
    carol = await make_user("carol")
    bob_auth, carol_auth = Authenticator(), Authenticator()
    await add_passkey(bob, bob_auth)
    await add_passkey(carol, carol_auth)
    _, r = await passkey_login(app, bob_auth, handle=carol_auth.handle)  # bob's key claiming to be carol
    assert r.status_code == 401


async def test_reauth_with_someone_elses_passkey_refused(app, admin, make_user):
    bob = await make_user("bob")
    carol = await make_user("carol")
    bob_auth = Authenticator()
    await add_passkey(bob, bob_auth)
    await add_passkey(carol, Authenticator())
    opts = (await carol.post("/api/passkeys/reauth/begin")).json()
    r = await carol.post("/api/passkeys/reauth/finish", json=bob_auth.get(opts))
    assert r.status_code == 401


async def test_same_credential_cannot_be_registered_twice(app, admin, make_user):
    bob = await make_user("bob")
    carol = await make_user("carol")
    auth = Authenticator()
    await add_passkey(bob, auth)
    r = await carol.post("/api/passkeys/register/begin", json={})
    r = await carol.post("/api/passkeys/register/finish", json=auth.create(r.json()))
    assert r.status_code == 409


# ---- delete / rename / re-auth ------------------------------------------------------------------------------------


async def test_delete_needs_password_or_a_fresh_passkey(app, admin, make_user):
    bob = await make_user("bob")
    auth = Authenticator()
    item = await add_passkey(bob, auth)
    url = f"/api/passkeys/{item['id']}/delete"
    assert (await bob.post(url, json={})).status_code == 401  # a young session is not enough to delete
    assert (await bob.post(url, json={"password": "wrong-password"})).status_code == 400
    # with a fresh passkey assertion instead of the password
    opts = (await bob.post("/api/passkeys/reauth/begin")).json()
    assert opts["allowCredentials"][0]["id"] == b64u(auth.cred_id)
    assert (await bob.post("/api/passkeys/reauth/finish", json=auth.get(opts))).status_code == 200
    assert (await bob.post(url, json={})).status_code == 200
    assert (await bob.get("/api/passkeys")).json()["items"] == []
    assert (await passkey_login(app, auth))[1].status_code == 401  # gone for good


async def test_delete_with_password_and_rename(app, admin, make_user):
    bob = await make_user("bob")
    item = await add_passkey(bob, Authenticator())
    r = await bob.patch(f"/api/passkeys/{item['id']}", json={"label": "Phone"})
    assert r.json()["label"] == "Phone"
    assert (await bob.post(f"/api/passkeys/{item['id']}/delete", json={"password": "second-pass-1"})).status_code == 200


async def test_fresh_passkey_is_single_use(app, admin, make_user):
    bob = await make_user("bob")
    auth = Authenticator()
    a, b = await add_passkey(bob, auth), await add_passkey(bob, Authenticator())
    opts = (await bob.post("/api/passkeys/reauth/begin")).json()
    assert (await bob.post("/api/passkeys/reauth/finish", json=auth.get(opts))).status_code == 200
    assert (await bob.post(f"/api/passkeys/{a['id']}/delete", json={})).status_code == 200
    assert (await bob.post(f"/api/passkeys/{b['id']}/delete", json={})).status_code == 401  # mark was spent


async def test_admin_reauth_accepts_a_fresh_passkey_instead_of_the_password(app, admin):
    auth = Authenticator()
    await add_passkey(admin, auth, password="admin-pass-1")
    admin.reauth_pw = None
    body = {"username": "dave", "password": "first-pass-1", "must_change_password": True}
    assert (await admin.post("/api/users", json=body)).status_code == 401  # password_required
    opts = (await admin.post("/api/passkeys/reauth/begin")).json()
    assert (await admin.post("/api/passkeys/reauth/finish", json=auth.get(opts))).status_code == 200
    assert (await admin.post("/api/users", json=body)).status_code == 201
    body["username"] = "erin"
    assert (await admin.post("/api/users", json=body)).status_code == 401  # one use only
    admin.reauth_pw = "admin-pass-1"  # the password path is unchanged
    assert (await admin.post("/api/users", json=body)).status_code == 201


async def test_registering_later_needs_the_password(app, admin, make_user):
    bob = await make_user("bob")
    from sqlalchemy import update

    from backend import database
    from backend.models_sessions import UserSession

    async with database.SessionLocal() as db:  # age bob's session past ten minutes
        from datetime import datetime, timedelta, timezone

        await db.execute(update(UserSession).values(created_at=datetime.now(timezone.utc) - timedelta(hours=1)))
        await db.commit()
    assert (await bob.post("/api/passkeys/register/begin", json={})).status_code == 401
    assert (await bob.post("/api/passkeys/register/begin", json={"password": "nope-nope-1"})).status_code == 400
    assert (await bob.post("/api/passkeys/register/begin", json={"password": "second-pass-1"})).status_code == 200


async def test_a_qr_redeemed_session_is_not_young(app, admin, make_user):
    """A stolen cookie can mint a QR for its own account without re-auth; the session it redeems must still need the
    password to add a passkey."""
    bob = await make_user("bob")
    tok = (await bob.post("/api/provision/qr", json={})).json()["token"]
    dev = await _client(app)
    assert (await dev.post("/api/provision/redeem", json={"token": tok})).status_code == 200
    r = await dev.post("/api/passkeys/register/begin", json={})
    assert r.status_code == 401 and "password_required" in r.text
    assert (await bob.post("/api/passkeys/register/begin", json={})).status_code == 200  # a real sign-in still counts
    await dev.aclose()


async def test_unlock_assertion_is_not_a_password_substitute(app, admin, make_user):
    """Unlocking the app lock with a passkey proves presence only: it must not leave the two-minute fresh mark."""
    bob = await make_user("bob")
    auth = Authenticator()
    item = await add_passkey(bob, auth)
    opts = (await bob.post("/api/passkeys/reauth/begin")).json()
    r = await bob.post("/api/passkeys/reauth/finish", json={**auth.get(opts), "purpose": "unlock"})
    assert r.status_code == 200
    assert (await bob.post(f"/api/passkeys/{item['id']}/delete", json={})).status_code == 401  # no mark was left
    assert (await bob.post("/api/passkeys/reauth/finish", json={"credential": {}, "purpose": "x"})).status_code == 422


# ---- relying party logic ------------------------------------------------------------------------------------------


async def test_plain_http_refused_except_localhost(app, admin, monkeypatch):
    monkeypatch.setattr(config, "PUBLIC_URL", "", raising=False)
    c = await _client(app)  # base_url http://test
    assert (await c.get("/api/auth/hint")).json()["passkeys"] is False
    assert (await c.post("/api/passkeys/login/begin")).status_code == 400
    r = await c.post("/api/passkeys/login/begin", headers={"Host": "localhost:8080"})
    assert r.status_code == 200 and r.json()["rpId"] == "localhost"
    monkeypatch.setattr(config, "PUBLIC_URL", "http://phone.example.com", raising=False)
    assert (await c.post("/api/passkeys/login/begin")).status_code == 400


class _Req:
    def __init__(self, scheme, headers, peer="127.0.0.1"):
        from starlette.datastructures import Headers, URL

        self.url = URL(f"{scheme}://x/")
        self.headers = Headers(headers)
        self.scope = {"client": (peer, 1), "headers": []}


def test_relying_party_from_the_request(monkeypatch):
    monkeypatch.setattr(config, "PUBLIC_URL", "", raising=False)
    monkeypatch.setenv("FORWARDED_ALLOW_IPS", "127.0.0.1")
    rp = webauthn.relying_party(_Req("https", {"host": "Phone.Example.com:8443"}))
    assert (rp.origin, rp.rp_id) == ("https://phone.example.com:8443", "phone.example.com")
    # X-Forwarded-Host only from a trusted proxy
    hdrs = {"host": "app:8080", "x-forwarded-host": "phone.example.com"}
    assert webauthn.relying_party(_Req("https", hdrs)).rp_id == "phone.example.com"
    with pytest.raises(webauthn.WebAuthnError):  # untrusted peer: the forged header is ignored; http://app refused
        webauthn.relying_party(_Req("http", hdrs, peer="203.0.113.9"))
    assert webauthn.relying_party(_Req("https", hdrs, peer="203.0.113.9")).rp_id == "app"
    monkeypatch.setattr(config, "PUBLIC_URL", "https://example.com/dialdeck", raising=False)  # BASE_PATH is no origin
    rp = webauthn.relying_party(_Req("http", {"host": "whatever"}))
    assert (rp.origin, rp.rp_id) == ("https://example.com", "example.com")


async def test_passkeys_can_be_turned_off(app, admin, make_user, monkeypatch):
    bob = await make_user("bob")
    monkeypatch.setattr(config, "PASSKEYS_ENABLED", False, raising=False)
    assert (await bob.post("/api/passkeys/register/begin", json={})).status_code == 404
    c = await _client(app)
    assert (await c.post("/api/passkeys/login/begin")).status_code == 404
    assert (await c.get("/api/auth/hint")).json()["passkeys"] is False
    assert (await bob.get("/api/passkeys")).json()["available"] is False


# ---- review fixes -------------------------------------------------------------------------------------------------


async def _age_sessions():
    from datetime import datetime, timedelta, timezone

    from sqlalchemy import update

    from backend import database
    from backend.models_sessions import UserSession

    async with database.SessionLocal() as db:
        await db.execute(update(UserSession).values(created_at=datetime.now(timezone.utc) - timedelta(hours=1)))
        await db.commit()


async def _login_pw(app, user="bob", pw="second-pass-1"):
    c = await _client(app)
    assert (await c.post("/api/auth/login", json={"username": user, "password": pw})).status_code == 200
    return c


async def test_fresh_mark_is_bound_to_the_session_that_made_it(app, admin, make_user):
    bob = await make_user("bob")  # session A
    auth = Authenticator()
    a, b_item = await add_passkey(bob, auth), await add_passkey(bob, Authenticator())
    other = await _login_pw(app)  # session B, same user (an old or stolen session)
    opts = (await bob.post("/api/passkeys/reauth/begin")).json()
    assert (await bob.post("/api/passkeys/reauth/finish", json=auth.get(opts))).status_code == 200
    assert (await other.post(f"/api/passkeys/{a['id']}/delete", json={})).status_code == 401  # B can't spend A's mark
    assert (await bob.post(f"/api/passkeys/{a['id']}/delete", json={})).status_code == 200  # A still can
    assert b_item["id"]


async def test_fresh_mark_dies_on_logout_others_and_without_a_session(app, admin, make_user):
    bob = await make_user("bob")
    auth = Authenticator()
    item = await add_passkey(bob, auth)
    opts = (await bob.post("/api/passkeys/reauth/begin")).json()
    assert (await bob.post("/api/passkeys/reauth/finish", json=auth.get(opts))).status_code == 200
    assert (await bob.post("/api/auth/logout-others")).status_code == 200  # credential-level change
    assert (await bob.post(f"/api/passkeys/{item['id']}/delete", json={})).status_code == 401
    assert webauthn.consume_fresh(2, None) is False
    webauthn.mark_fresh(2, None)
    assert webauthn._fresh == {}


async def test_adding_a_passkey_later_needs_the_totp_code_too(app, admin, make_user):
    from backend import totp

    bob = await make_user("bob")
    secret = (await bob.post("/api/auth/totp/setup", json={"password": "second-pass-1"})).json()["secret"]
    step = int(time.time() // 30)
    assert (await bob.post("/api/auth/totp/enable", json={"code": totp.code_at(secret, step)})).status_code == 200
    await _age_sessions()
    r = await bob.post("/api/passkeys/register/begin", json={"password": "second-pass-1"})
    assert r.status_code == 401 and r.json()["detail"] == "totp_required"
    r = await bob.post("/api/passkeys/register/begin", json={"password": "second-pass-1", "totp": "000000"})
    assert r.status_code == 401
    good = totp.code_at(secret, step + 1)
    r = await bob.post("/api/passkeys/register/begin", json={"password": "second-pass-1", "totp": good})
    assert r.status_code == 200, r.text


async def test_admin_totp_reset_removes_passkeys_and_list_counts_them(app, admin, make_user):
    bob = await make_user("bob")
    await add_passkey(bob, Authenticator())
    users = {u["username"]: u for u in (await admin.get("/api/users")).json()}
    assert users["bob"]["passkey_count"] == 1 and users["admin"]["passkey_count"] == 0
    r = await admin.post(f"/api/users/{users['bob']['id']}/totp/reset")
    assert r.status_code == 200, r.text
    users = {u["username"]: u for u in (await admin.get("/api/users")).json()}
    assert users["bob"]["passkey_count"] == 0


def test_login_challenge_flood_cannot_evict_signed_in_challenges(monkeypatch):
    monkeypatch.setattr(webauthn, "MAX_CHALLENGES", 5)
    reg = webauthn.new_challenge(("reg", 7))
    auth = webauthn.new_challenge(("auth", 7))
    for i in range(50):
        webauthn.new_challenge(("login", f"t{i}"))
    assert len(webauthn._login_challenges) <= 5
    assert webauthn.take_challenge(("reg", 7)) == reg and webauthn.take_challenge(("auth", 7)) == auth
    with pytest.raises(webauthn.WebAuthnError):
        webauthn.take_challenge(("login", "t0"))  # the oldest were evicted
    webauthn.take_challenge(("login", "t49"))  # the newest is intact


def test_default_ports_are_dropped_from_the_origin(monkeypatch):
    monkeypatch.setattr(config, "PUBLIC_URL", "https://dd.example.com:443", raising=False)
    assert webauthn.relying_party(_Req("https", {"host": "x"})).origin == "https://dd.example.com"
    monkeypatch.setattr(config, "PUBLIC_URL", "https://dd.example.com:8443", raising=False)
    assert webauthn.relying_party(_Req("https", {"host": "x"})).origin == "https://dd.example.com:8443"
    monkeypatch.setattr(config, "PUBLIC_URL", "", raising=False)
    assert webauthn.relying_party(_Req("https", {"host": "dd.example.com:443"})).origin == "https://dd.example.com"
    assert webauthn.relying_party(_Req("http", {"host": "localhost:80"})).origin == "http://localhost"


@pytest.mark.parametrize("host", ["192.0.2.10", "192.0.2.10:8443", "[2001:db8::1]", "127.0.0.1"])
def test_ip_literals_are_refused_as_rp_ids(monkeypatch, host):
    monkeypatch.setattr(config, "PUBLIC_URL", "", raising=False)
    with pytest.raises(webauthn.WebAuthnError) as e:
        webauthn.relying_party(_Req("https", {"host": host}))
    assert e.value.reason == "hostname_required"
    with pytest.raises(webauthn.WebAuthnError):
        webauthn.relying_party(_Req("http", {"host": host}))


async def test_availability_reasons_are_reported(app, admin, make_user, monkeypatch):
    bob = await make_user("bob")
    monkeypatch.setattr(config, "PUBLIC_URL", "", raising=False)
    got = (await bob.get("/api/passkeys")).json()  # http://test
    assert got["available"] is False and got["reason"] == "https_required"
    monkeypatch.setattr(config, "PUBLIC_URL", "https://192.0.2.1", raising=False)
    got = (await bob.get("/api/passkeys")).json()
    assert got["reason"] == "hostname_required"
    c = await _client(app)
    assert (await c.get("/api/auth/hint")).json()["passkeys"] is False


def test_cose_bools_are_not_ints():
    from backend import cbor

    ec_key = Authenticator().cose
    webauthn.load_public_key(ec_key)
    good = cbor.decode(ec_key)
    for field in (1, -1):  # kty / crv written as `true` (== 1 in Python)
        bad = dict(good)
        bad[field] = True
        with pytest.raises(webauthn.WebAuthnError):
            webauthn.load_public_key(enc(bad))
    bad = dict(cbor.decode(Authenticator(-8).cose))
    bad[-1] = True
    with pytest.raises(webauthn.WebAuthnError):
        webauthn.load_public_key(enc(bad))


# ---- "Keep me signed in" (#91): the passkey path; password and SSO are in test_remember_me.py ------------------------


def _max_age(r) -> int:
    import re

    return int(re.search(r"dialdeck_session=[^,]*?max-age=(\d+)", r.headers["set-cookie"], re.I).group(1))


async def test_passkey_sign_in_honours_remember_within_the_admin_cap(app, admin, make_user, monkeypatch):
    monkeypatch.setattr(config, "SESSION_HOURS", 168)
    monkeypatch.setattr(config, "REMEMBER_ME_ENABLED", True)
    monkeypatch.setattr(config, "REMEMBER_ME_DAYS", 30)
    bob = await make_user("bob")
    auth = Authenticator(-7)
    await add_passkey(bob, auth)
    _, r = await passkey_login(app, auth)
    assert _max_age(r) == 168 * 3600  # not remembered: SESSION_HOURS as before

    async def finish(remember):
        c = await _client(app)
        body = auth.get((await c.post("/api/passkeys/login/begin")).json())
        body["remember"] = remember
        return await c.post("/api/passkeys/login/finish", json=body)

    r = await finish(True)
    assert r.status_code == 200 and _max_age(r) == 30 * 24 * 3600
    monkeypatch.setattr(config, "REMEMBER_ME_ENABLED", False)  # the admin turned it off: the flag is ignored
    r = await finish(True)
    assert r.status_code == 200 and _max_age(r) == 168 * 3600
