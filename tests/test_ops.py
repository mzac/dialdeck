import io
import json
import sqlite3
import tarfile
import time
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from httpx import ASGITransport, AsyncClient

from backend import backup, config, sso, totp

ADMIN_PW = "admin-pass-1"


def client_from(app, peer: str, base_url="http://test") -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app, client=(peer, 5000)), base_url=base_url)


# ---- health / headers ------------------------------------------------------------------


async def test_ready_with_asterisk_disabled(app):
    async with client_from(app, "127.0.0.1") as c:
        r = await c.get("/ready")
        assert r.status_code == 200
        assert r.json()["checks"] == {"db": "ok", "asterisk": "disabled"}
        assert (await c.get("/health")).json()["ok"] is True


async def test_ready_503_when_asterisk_down(app, monkeypatch):
    monkeypatch.setattr(config, "ASTERISK_ENABLED", True)
    async with client_from(app, "127.0.0.1") as c:
        r = await c.get("/ready")
        assert r.status_code == 503
        body = r.json()
        assert body["ok"] is False and body["checks"]["db"] == "ok" and body["checks"]["asterisk"].startswith("error")


async def test_csp_and_hsts(app):
    async with client_from(app, "127.0.0.1") as c:
        r = await c.get("/health")
        csp = r.headers["content-security-policy"]
        assert "default-src 'self'" in csp and "frame-ancestors 'none'" in csp and "script-src 'self'" in csp
        assert "strict-transport-security" not in r.headers
    async with client_from(app, "127.0.0.1", base_url="https://test") as c:
        r = await c.get("/health")
        assert r.headers["strict-transport-security"] == "max-age=31536000"


async def test_cookie_secure_flag_is_automatic(app):
    body = {"username": "admin", "password": "admin"}
    async with client_from(app, "127.0.0.1") as c:
        assert "secure" not in (await c.post("/api/auth/login", json=body)).headers["set-cookie"].lower()
    async with client_from(app, "127.0.0.1", base_url="https://test") as c:
        assert "secure" in (await c.post("/api/auth/login", json=body)).headers["set-cookie"].lower()


# ---- sign out other devices ------------------------------------------------------------


async def test_logout_others(app, admin):
    old = admin.cookies.get("dialdeck_session")
    async with client_from(app, "127.0.0.1") as other:
        other.cookies.set("dialdeck_session", old)
        assert (await other.get("/api/auth/me")).status_code == 200
        r = await admin.post("/api/auth/logout-others")
        assert r.status_code == 200
        assert admin.cookies.get("dialdeck_session") != old
        assert (await admin.get("/api/auth/me")).status_code == 200  # this device stays signed in
        assert (await other.get("/api/auth/me")).status_code == 401  # the old cookie is dead


# ---- backup / restore ------------------------------------------------------------------


async def test_backup_download_admin_only(app, admin, make_user, tmp_path):
    r = await admin.get("/api/admin/backup")
    assert r.status_code == 200
    assert "attachment" in r.headers["content-disposition"]
    assert "dialdeck-backup-" in r.headers["content-disposition"] and ".tar.gz" in r.headers["content-disposition"]
    with tarfile.open(fileobj=io.BytesIO(r.content), mode="r:gz") as tar:
        manifest = json.load(tar.extractfile("manifest.json"))
        assert manifest["app"] == "dialdeck" and "dialdeck.db" in manifest["files"] and manifest["created_at"]
        (tmp_path / "x.db").write_bytes(tar.extractfile("dialdeck.db").read())
    con = sqlite3.connect(tmp_path / "x.db")
    assert con.execute("SELECT username FROM users WHERE role='admin'").fetchone() == ("admin",)
    con.close()

    bob = await make_user("bob")
    assert (await bob.get("/api/admin/backup")).status_code == 403
    async with client_from(app, "127.0.0.1") as anon:
        assert (await anon.get("/api/admin/backup")).status_code == 401


def test_backup_restore_roundtrip(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(config, "DATA_DIR", data)
    con = sqlite3.connect(data / "dialdeck.db")
    con.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT)")
    con.execute("INSERT INTO users (username) VALUES ('alice')")
    con.commit()
    con.close()
    (data / "secret.key").write_text("k1")
    (data / "vapid_private.pem").write_text("pem")
    archive = tmp_path / "b.tar.gz"
    manifest = backup.create_backup(archive)
    assert manifest["files"] == ["dialdeck.db", "secret.key", "vapid_private.pem"] and not manifest["warnings"]

    (data / "secret.key").write_text("changed")
    (data / "dialdeck.db").write_bytes(b"garbage")
    backup.restore_backup(archive)
    assert (data / "secret.key").read_text() == "k1"
    con = sqlite3.connect(data / "dialdeck.db")
    assert con.execute("SELECT username FROM users").fetchall() == [("alice",)]
    con.close()
    assert not [p for p in data.iterdir() if p.name.startswith(".restore")]


def test_restore_rejects_foreign_archive(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    bad = tmp_path / "bad.tar.gz"
    with tarfile.open(bad, "w:gz") as tar:
        raw = b"{}"
        info = tarfile.TarInfo("manifest.json")
        info.size = len(raw)
        tar.addfile(info, io.BytesIO(raw))
    with pytest.raises(ValueError):
        backup.restore_backup(bad)
    with pytest.raises(ValueError):
        backup.restore_backup(tmp_path / "missing.tar.gz")


def test_backup_warns_when_key_only_in_env(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(config, "DATA_DIR", data)
    sqlite3.connect(data / "dialdeck.db").close()
    manifest = backup.create_backup(tmp_path / "b.tar.gz")  # conftest sets SECRET_KEY
    assert any("SECRET_KEY" in w for w in manifest["warnings"])


# ---- trusted proxy header --------------------------------------------------------------


@pytest.fixture
def proxy_cfg(monkeypatch):
    monkeypatch.setattr(config, "AUTH_PROXY_HEADER", "Remote-User")
    monkeypatch.setattr(config, "AUTH_PROXY_AUTOCREATE", True)
    monkeypatch.setattr(config, "AUTH_PROXY_GROUPS_HEADER", "Remote-Groups")
    monkeypatch.setattr(config, "AUTH_PROXY_ADMIN_GROUP", "dialdeck-admins")
    monkeypatch.setattr(config, "AUTH_PROXY_TRUSTED_IPS", "10.0.0.0/8, 127.0.0.1")


async def test_proxy_header_only_from_trusted_peer(app, proxy_cfg):
    async with client_from(app, "10.1.2.3") as c:
        r = await c.get("/api/auth/me", headers={"Remote-User": "Alice"})
        assert r.status_code == 200 and r.json()["username"] == "alice" and r.json()["role"] == "user"
        assert "dialdeck_session" in r.headers["set-cookie"]
        assert (await c.get("/api/auth/me")).json()["username"] == "alice"  # cookie now carries the session
    async with client_from(app, "203.0.113.9") as evil:
        r = await evil.get("/api/auth/me", headers={"Remote-User": "admin"})
        assert r.status_code == 401
        assert (await evil.get("/api/users", headers={"Remote-User": "admin"})).status_code == 401


async def test_proxy_header_groups_and_autocreate(app, proxy_cfg, monkeypatch):
    async with client_from(app, "127.0.0.1") as c:
        r = await c.get("/api/auth/me", headers={"Remote-User": "boss", "Remote-Groups": "staff,dialdeck-admins"})
        assert r.json()["role"] == "admin"
        monkeypatch.setattr(config, "AUTH_PROXY_AUTOCREATE", False)
        assert (await c.get("/api/auth/me", headers={"Remote-User": "nobody"})).status_code == 401
        assert (await c.get("/api/auth/me", headers={"Remote-User": "bad name!"})).status_code == 401


def test_peer_host_prefers_captured_peer():
    assert sso.peer_host({"client": ("203.0.113.1", 1), "dialdeck_peer": "10.0.0.2"}) == "10.0.0.2"
    assert sso.peer_host({"client": ("203.0.113.1", 1)}) == "203.0.113.1"
    assert sso.peer_host({}) is None


# ---- TOTP ------------------------------------------------------------------------------


def test_totp_rfc6238_vectors():
    import base64

    secret = base64.b32encode(b"12345678901234567890").decode()
    assert totp.code_at(secret, 59 // 30) == "287082"
    assert totp.verify(secret, "287082", now=59) == 1
    assert totp.verify(secret, "287082", after_step=1, now=59) is None  # replay
    assert totp.verify(secret, "287082", now=59 + 30) == 1  # one step of drift
    assert totp.verify(secret, "287082", now=59 + 90) is None


async def test_totp_flow(app, admin):
    r = await admin.post("/api/auth/totp/setup")
    assert r.status_code == 200
    secret = r.json()["secret"]
    assert r.json()["uri"].startswith("otpauth://totp/") and secret in r.json()["uri"]
    assert (await admin.get("/api/auth/totp")).json() == {"enabled": False}

    async with client_from(app, "127.0.0.1") as c:  # not enforced until verified
        assert (await c.post("/api/auth/login", json={"username": "admin", "password": ADMIN_PW})).status_code == 200

    step = int(time.time() // 30)
    assert (await admin.post("/api/auth/totp/enable", json={"code": "abcdef"})).status_code == 400
    assert (await admin.post("/api/auth/totp/enable", json={"code": totp.code_at(secret, step)})).status_code == 200
    assert (await admin.get("/api/auth/totp")).json() == {"enabled": True}

    async with client_from(app, "127.0.0.1") as c:
        body = {"username": "admin", "password": ADMIN_PW}
        r = await c.post("/api/auth/login", json=body)
        assert r.status_code == 401 and r.json()["detail"] == "totp_required"
        assert (await c.post("/api/auth/login", json={**body, "totp": "000000"})).status_code == 401
        good = totp.code_at(secret, step + 1)
        r = await c.post("/api/auth/login", json={**body, "totp": good})
        assert r.status_code == 200
        # the same code can't be used twice
        assert (await c.post("/api/auth/login", json={**body, "totp": good})).status_code == 401
        # wrong password never reveals that TOTP is on
        r = await c.post("/api/auth/login", json={"username": "admin", "password": "nope"})
        assert r.json()["detail"] == "Wrong username or password"

    assert (await admin.post("/api/auth/totp/disable", json={"password": "wrong"})).status_code == 400
    assert (await admin.post("/api/auth/totp/disable", json={"password": ADMIN_PW})).status_code == 200
    async with client_from(app, "127.0.0.1") as c:
        assert (await c.post("/api/auth/login", json={"username": "admin", "password": ADMIN_PW})).status_code == 200


# ---- OIDC ------------------------------------------------------------------------------

ISSUER, CLIENT = "https://idp.example.com", "dialdeck"


def _keypair(kid="k1"):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    jwk.update(kid=kid, alg="RS256", use="sig")
    return key, {"keys": [jwk]}


def _token(key, **over):
    claims = {
        "iss": ISSUER,
        "aud": CLIENT,
        "sub": "u1",
        "nonce": "n0nce",
        "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
        "preferred_username": "Alice",
    }
    claims.update(over)
    return jwt.encode({k: v for k, v in claims.items() if v is not None}, key, algorithm="RS256", headers={"kid": "k1"})


def test_validate_id_token():
    key, jwks = _keypair()
    claims = sso.validate_id_token(_token(key), jwks, ISSUER, CLIENT, "n0nce")
    assert claims["sub"] == "u1" and sso.username_from_claims(claims) == "alice"

    def bad(token, nonce="n0nce"):
        with pytest.raises(sso.OIDCError):
            sso.validate_id_token(token, jwks, ISSUER, CLIENT, nonce)

    bad(_token(key), nonce="other")
    bad(_token(key, nonce=None))
    bad(_token(key, aud="someone-else"))
    bad(_token(key, iss="https://evil.example.com"))
    bad(_token(key, exp=datetime.now(timezone.utc) - timedelta(hours=1)))
    bad(_token(_keypair()[0]))  # signed by a key that isn't in the JWKS
    bad(jwt.encode({"iss": ISSUER, "aud": CLIENT, "sub": "u", "nonce": "n0nce", "exp": 9999999999}, "x" * 40, "HS256"))


def test_username_mapping():
    assert sso.username_from_claims({"email": "Bob.Smith@example.com"}) == "bob.smith"
    assert sso.username_from_claims({"preferred_username": "x"}) is None  # too short
    assert sso.username_from_claims({"preferred_username": "a b c"}) is None


def test_pkce_and_state_cookie():
    verifier, challenge = sso.pkce_pair()
    assert len(verifier) >= 43 and "=" not in challenge
    packed = sso.pack_state("s", "n", verifier)
    assert sso.unpack_state(packed)["v"] == verifier
    assert sso.unpack_state(packed + "x") is None


async def test_hint_reports_oidc(app, monkeypatch):
    async with client_from(app, "127.0.0.1") as c:
        assert (await c.get("/api/auth/hint")).json()["oidc"] == {"enabled": False, "label": "SSO"}
        monkeypatch.setattr(config, "OIDC_ENABLED", True)
        monkeypatch.setattr(config, "OIDC_LABEL", "Authentik")
        assert (await c.get("/api/auth/hint")).json()["oidc"] == {"enabled": True, "label": "Authentik"}
