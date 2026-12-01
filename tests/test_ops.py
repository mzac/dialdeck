import io
import json
import sqlite3
import tarfile
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from httpx import ASGITransport, AsyncClient

from backend.auth import COOKIE_NAME
from backend import backup, config, database, sso, totp
from backend.models import User
from sqlalchemy import select
from backend.models_ops import OidcLink, UserTotp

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


async def test_backup_http_is_off_by_default(app, admin):
    r = await admin.get("/api/admin/backup")
    assert r.status_code == 404 and "CLI" in r.json()["detail"]
    r = await admin.post("/api/admin/backup", json={"password": ADMIN_PW, "passphrase": "correct horse battery"})
    assert r.status_code == 404 and "ADMIN_BACKUP_HTTP" in r.json()["detail"]


async def test_backup_http_needs_reauth_and_is_encrypted(app, admin, make_user, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ADMIN_BACKUP_HTTP", True)
    body = {"password": ADMIN_PW, "passphrase": "correct horse battery"}
    assert (await admin.post("/api/admin/backup", json={**body, "password": "nope"})).status_code == 400
    assert (await admin.post("/api/admin/backup", json={**body, "passphrase": "short"})).status_code == 422
    r = await admin.post("/api/admin/backup", json=body)
    assert r.status_code == 200
    assert ".tar.gz.enc" in r.headers["content-disposition"]
    assert r.content.startswith(backup.ENC_MAGIC)
    assert b"SQLite format" not in r.content and r.content[:2] != b"\x1f\x8b"  # neither plain DB nor gzip
    enc = tmp_path / "b.enc"
    enc.write_bytes(r.content)
    with pytest.raises(ValueError):
        backup.decrypt_archive(enc, tmp_path / "x", "wrong passphrase!!")
    backup.decrypt_archive(enc, tmp_path / "plain.tar.gz", body["passphrase"])
    with tarfile.open(tmp_path / "plain.tar.gz", "r:gz") as tar:
        manifest = json.load(tar.extractfile("manifest.json"))
        assert manifest["app"] == "dialdeck" and "dialdeck.db" in manifest["files"]
        (tmp_path / "x.db").write_bytes(tar.extractfile("dialdeck.db").read())
    con = sqlite3.connect(tmp_path / "x.db")
    assert con.execute("SELECT username FROM users WHERE role='admin'").fetchone() == ("admin",)
    con.close()

    # restorable with the passphrase, not without
    data = tmp_path / "data"
    monkeypatch.setattr(config, "DATA_DIR", data)
    with pytest.raises(ValueError, match="passphrase"):
        backup.restore_backup(enc)
    with pytest.raises(ValueError, match="wrong passphrase"):
        backup.restore_backup(enc, "not the passphrase")
    assert backup.restore_backup(enc, body["passphrase"])["app"] == "dialdeck"
    assert (data / "dialdeck.db").exists()

    bob = await make_user("bob")
    assert (await bob.post("/api/admin/backup", json=body)).status_code == 403
    async with client_from(app, "127.0.0.1") as anon:
        assert (await anon.post("/api/admin/backup", json=body)).status_code == 401


async def test_backup_http_asks_for_totp(app, admin, monkeypatch):
    monkeypatch.setattr(config, "ADMIN_BACKUP_HTTP", True)
    secret = await _enable_totp(admin)
    body = {"password": ADMIN_PW, "passphrase": "correct horse battery"}
    r = await admin.post("/api/admin/backup", json=body)
    assert r.status_code == 401 and r.json()["detail"] == "totp_required"
    assert (await admin.post("/api/admin/backup", json={**body, "totp": "000000"})).status_code == 401
    code = totp.code_at(secret, int(time.time() // 30) + 1)
    assert (await admin.post("/api/admin/backup", json={**body, "totp": code})).status_code == 200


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


def _db_bytes(tmp_path) -> bytes:
    p = tmp_path / "src.db"
    con = sqlite3.connect(p)
    con.execute("CREATE TABLE users (id INTEGER PRIMARY KEY)")
    con.commit()
    con.close()
    return p.read_bytes()


def _archive(tmp_path, members):
    """members: list of (name, bytes | ("link", target))."""
    out = tmp_path / "evil.tar.gz"
    manifest = json.dumps({"app": "dialdeck", "format": 1, "files": ["dialdeck.db", "secret.key"]}).encode()
    with tarfile.open(out, "w:gz") as tar:
        info = tarfile.TarInfo("manifest.json")
        info.size = len(manifest)
        tar.addfile(info, io.BytesIO(manifest))
        for name, content in members:
            info = tarfile.TarInfo(name)
            if isinstance(content, tuple):
                info.type, info.linkname = tarfile.SYMTYPE, content[1]
                tar.addfile(info)
            else:
                info.size = len(content)
                tar.addfile(info, io.BytesIO(content))
    return out


def test_restore_rejects_symlink_and_odd_members(tmp_path, monkeypatch):
    data = tmp_path / "data"
    monkeypatch.setattr(config, "DATA_DIR", data)
    db = _db_bytes(tmp_path)
    with pytest.raises(ValueError, match="not a regular file"):
        backup.restore_backup(_archive(tmp_path, [("dialdeck.db", db), ("secret.key", ("link", "/etc/passwd"))]))
    with pytest.raises(ValueError, match="unexpected member"):
        backup.restore_backup(_archive(tmp_path, [("dialdeck.db", db), ("../evil", b"x")]))
    with pytest.raises(ValueError, match="missing"):  # manifest lists secret.key but the archive lacks it
        backup.restore_backup(_archive(tmp_path, [("dialdeck.db", db)]))
    monkeypatch.setattr(backup, "MAX_RESTORE_BYTES", 10)
    with pytest.raises(ValueError, match="too large"):
        backup.restore_backup(_archive(tmp_path, [("dialdeck.db", db), ("secret.key", b"k")]))
    assert not (data / "dialdeck.db").exists()
    assert not [p for p in data.iterdir() if p.name.startswith(".restore")]


def test_restore_rolls_back_and_refuses_when_running(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(config, "DATA_DIR", data)
    (data / "secret.key").write_text("old")
    archive = _archive(tmp_path, [("dialdeck.db", _db_bytes(tmp_path)), ("secret.key", b"new")])
    real = backup.os.replace
    calls = []

    def flaky(src, dst):  # fail while swapping the database (the last file)
        calls.append(dst)
        if str(dst).endswith("dialdeck.db") and not str(src).startswith(str(data / ".restore-old")):
            raise OSError("disk full")
        return real(src, dst)

    monkeypatch.setattr(backup.os, "replace", flaky)
    with pytest.raises(OSError):
        backup.restore_backup(archive)
    monkeypatch.undo()
    monkeypatch.setattr(config, "DATA_DIR", data)
    assert (data / "secret.key").read_text() == "old"  # rolled back
    assert not (data / "dialdeck.db").exists()

    assert backup.acquire_app_lock()  # "the app is up"
    try:
        with pytest.raises(ValueError, match="running"):
            backup.restore_backup(archive)
    finally:
        backup.release_app_lock()
    backup.restore_backup(archive)
    assert (data / "secret.key").read_text() == "new"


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
        # the proxy is the authority: without its header the header-minted cookie no longer counts
        assert (await c.get("/api/auth/me")).status_code == 401
    async with client_from(app, "10.1.2.3") as c:  # ...but a normal password session through the proxy still works
        assert (await c.post("/api/auth/login", json={"username": "admin", "password": "admin"})).status_code == 200
        assert (await c.get("/api/auth/me")).json()["username"] == "admin"
    async with client_from(app, "203.0.113.9") as evil:
        r = await evil.get("/api/auth/me", headers={"Remote-User": "admin"})
        assert r.status_code == 401
        assert (await evil.get("/api/users", headers={"Remote-User": "admin"})).status_code == 401


@pytest.mark.parametrize("trusted", ["*", "", "0.0.0.0/0", "::/0", "10.0.0.0/8, *", "not-an-ip"])
async def test_proxy_header_disabled_without_explicit_trusted_ips(app, proxy_cfg, monkeypatch, caplog, trusted):
    monkeypatch.setattr(config, "AUTH_PROXY_TRUSTED_IPS", trusted)
    for peer in ("127.0.0.1", "10.1.2.3", "203.0.113.9"):
        async with client_from(app, peer) as c:
            assert (await c.get("/api/auth/me", headers={"Remote-User": "admin"})).status_code == 401
    with caplog.at_level("ERROR", logger="dialdeck.sso"):
        sso.validate_startup()
    assert "DISABLED" in caplog.text


async def test_proxy_header_not_inherited_from_forwarded_allow_ips(monkeypatch):
    monkeypatch.setenv("FORWARDED_ALLOW_IPS", "*")
    import importlib

    try:
        importlib.reload(config)
        assert config.AUTH_PROXY_TRUSTED_IPS == ""
    finally:
        monkeypatch.undo()
        importlib.reload(config)


async def test_proxy_header_cidr_list(app, proxy_cfg, monkeypatch):
    monkeypatch.setattr(config, "AUTH_PROXY_TRUSTED_IPS", "192.168.1.5, 172.16.0.0/12")
    async with client_from(app, "172.20.1.1") as c:
        assert (await c.get("/api/auth/me", headers={"Remote-User": "zed"})).status_code == 200
    async with client_from(app, "192.168.1.6") as c:
        assert (await c.get("/api/auth/me", headers={"Remote-User": "zed"})).status_code == 401


async def test_proxy_group_demotes_but_not_last_admin(app, admin, proxy_cfg):
    r = await admin.post("/api/users", json={"username": "boss", "password": "first-pass-1", "role": "admin"})
    assert r.status_code == 201
    async with client_from(app, "127.0.0.1") as c:
        r = await c.get("/api/auth/me", headers={"Remote-User": "boss", "Remote-Groups": "dialdeck-admins"})
        assert r.json()["role"] == "admin"
        r = await c.get("/api/auth/me", headers={"Remote-User": "boss", "Remote-Groups": "staff"})
        assert r.json()["role"] == "user"  # demoted: boss left the group (admin is still an active admin)
    async with client_from(app, "127.0.0.1") as c:
        r = await c.get("/api/auth/me", headers={"Remote-User": "admin", "Remote-Groups": "staff"})
        assert r.json()["role"] == "admin"  # now the last active admin: never demoted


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


async def _enable_totp(client, password=ADMIN_PW) -> str:
    secret = (await client.post("/api/auth/totp/setup", json={"password": password})).json()["secret"]
    code = totp.code_at(secret, int(time.time() // 30))
    assert (await client.post("/api/auth/totp/enable", json={"code": code})).status_code == 200
    return secret


async def test_totp_flow(app, admin):
    assert (await admin.post("/api/auth/totp/setup", json={"password": "wrong"})).status_code == 400
    assert (await admin.post("/api/auth/totp/setup", json={})).status_code == 422
    r = await admin.post("/api/auth/totp/setup", json={"password": ADMIN_PW})
    assert r.status_code == 200
    secret = r.json()["secret"]
    assert r.json()["uri"].startswith("otpauth://totp/") and secret in r.json()["uri"]
    assert (await admin.get("/api/auth/totp")).json() == {"enabled": False}

    async with client_from(app, "127.0.0.1") as c:  # not enforced until verified
        assert (await c.post("/api/auth/login", json={"username": "admin", "password": ADMIN_PW})).status_code == 200

    step = int(time.time() // 30)
    assert (await admin.post("/api/auth/totp/enable", json={"code": "abcdef"})).status_code == 400
    old = admin.cookies.get("dialdeck_session")
    assert (await admin.post("/api/auth/totp/enable", json={"code": totp.code_at(secret, step)})).status_code == 200
    assert admin.cookies.get("dialdeck_session") != old  # token_version bumped, caller re-issued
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
        other_session = c.cookies.get("dialdeck_session")

    # disabling needs the password AND a current code
    assert (await admin.post("/api/auth/totp/disable", json={"password": ADMIN_PW})).status_code == 422
    assert (await admin.post("/api/auth/totp/disable", json={"password": "wrong", "code": "000000"})).status_code == 400
    assert (
        await admin.post("/api/auth/totp/disable", json={"password": ADMIN_PW, "code": "000000"})
    ).status_code == 400
    assert (await admin.get("/api/auth/totp")).json() == {"enabled": True}
    async with database.SessionLocal() as db:  # (replay protection is covered above; allow the current code again)
        (await db.get(UserTotp, 1)).last_step = 0
        await db.commit()
    code = totp.code_at(secret, int(time.time() // 30))
    before = admin.cookies.get("dialdeck_session")
    r = await admin.post("/api/auth/totp/disable", json={"password": ADMIN_PW, "code": code})
    assert r.status_code == 200
    assert admin.cookies.get("dialdeck_session") != before
    assert (await admin.get("/api/auth/me")).status_code == 200
    async with client_from(app, "127.0.0.1") as stale:  # sessions from before the change are signed out
        stale.cookies.set("dialdeck_session", other_session)
        assert (await stale.get("/api/auth/me")).status_code == 401
    async with client_from(app, "127.0.0.1") as c:
        assert (await c.post("/api/auth/login", json={"username": "admin", "password": ADMIN_PW})).status_code == 200


async def test_totp_guess_budget(app, admin):
    secret = await _enable_totp(admin)
    async with client_from(app, "127.0.0.1") as c:
        body = {"username": "admin", "password": ADMIN_PW}
        for _ in range(12):  # a missing code is not a guess
            assert (await c.post("/api/auth/login", json=body)).json()["detail"] == "totp_required"
        for _ in range(5):
            assert (await c.post("/api/auth/login", json={**body, "totp": "000000"})).status_code == 401
        good = totp.code_at(secret, int(time.time() // 30) + 1)
        assert (await c.post("/api/auth/login", json={**body, "totp": good})).status_code == 429
        assert (await c.post("/api/auth/login", json=body)).status_code == 429
        from backend.auth import totp_throttle

        totp_throttle.failures.clear()
        assert (await c.post("/api/auth/login", json={**body, "totp": good})).status_code == 200


async def test_admin_totp_reset(app, admin, make_user):
    bob = await make_user("bob")
    secret = await _enable_totp(bob, "second-pass-1")
    uid = (await bob.get("/api/auth/me")).json()["id"]
    assert (await bob.post(f"/api/users/{uid}/totp/reset")).status_code == 403
    assert (await admin.post("/api/users/9999/totp/reset")).status_code == 404
    assert (await admin.post(f"/api/users/{uid}/totp/reset")).status_code == 200
    assert (await bob.get("/api/auth/me")).status_code == 401  # their sessions are signed out
    async with client_from(app, "127.0.0.1") as c:
        r = await c.post("/api/auth/login", json={"username": "bob", "password": "second-pass-1"})
        assert r.status_code == 200 and secret


async def test_delete_user_auth_data(app, admin):
    from backend.sso import delete_user_auth_data

    u1 = (await admin.post("/api/users", json={"username": "u77", "password": "pw"})).json()["id"]
    u2 = (await admin.post("/api/users", json={"username": "u78", "password": "pw"})).json()["id"]
    async with database.SessionLocal() as db:
        db.add(UserTotp(user_id=u1, secret_encrypted="x", enabled=True))
        db.add(OidcLink(issuer=ISSUER, subject="s", user_id=u1))
        db.add(OidcLink(issuer=ISSUER, subject="t", user_id=u2))
        await db.commit()
        await delete_user_auth_data(db, u1)
        await db.commit()
        assert await db.get(UserTotp, u1) is None
        left = (await db.scalars(select(OidcLink))).all()
        assert [x.subject for x in left] == ["t"]


async def test_csp_names_own_websocket_origin(app):
    async with client_from(app, "127.0.0.1") as c:
        csp = (await c.get("/health")).headers["content-security-policy"]
        assert "connect-src 'self' ws://test;" in csp and " ws: " not in csp and " wss: " not in csp
    async with client_from(app, "127.0.0.1", base_url="https://phone.example.com") as c:
        assert (
            "connect-src 'self' wss://phone.example.com;" in (await c.get("/health")).headers["content-security-policy"]
        )


# ---- OIDC ------------------------------------------------------------------------------

ISSUER, CLIENT = "https://idp.example.com", "dialdeck"


def _keypair(kid="k1"):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    jwk.update(kid=kid, alg="RS256", use="sig")
    return key, {"keys": [jwk]}


def _token(key, kid="k1", **over):
    claims = {
        "iss": ISSUER,
        "aud": CLIENT,
        "sub": "u1",
        "nonce": "n0nce",
        "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
        "preferred_username": "Alice",
    }
    claims.update(over)
    return jwt.encode(
        {k: v for k, v in claims.items() if v is not None}, key, algorithm="RS256", headers={"kid": kid} if kid else {}
    )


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


def test_id_token_azp_and_audiences():
    key, jwks = _keypair()

    def check(token):
        return sso.validate_id_token(token, jwks, ISSUER, CLIENT, "n0nce")

    with pytest.raises(sso.OIDCError):
        check(_token(key, azp="other-client"))
    with pytest.raises(sso.OIDCError):
        check(_token(key, aud=[CLIENT, "api"]))  # several audiences need azp
    with pytest.raises(sso.OIDCError):
        check(_token(key, aud=[CLIENT, "api"], azp="api"))
    assert check(_token(key, aud=[CLIENT, "api"], azp=CLIENT))["sub"] == "u1"
    assert check(_token(key, azp=CLIENT))["sub"] == "u1"
    assert check(_token(key, aud=[CLIENT]))["sub"] == "u1"


def test_id_token_without_kid_tries_every_key():
    key1, jwks1 = _keypair("k1")
    key2, jwks2 = _keypair("k2")
    both = {"keys": jwks1["keys"] + jwks2["keys"]}
    assert sso.validate_id_token(_token(key2, kid=None), both, ISSUER, CLIENT, "n0nce")["sub"] == "u1"
    assert sso.validate_id_token(_token(key1, kid=None), both, ISSUER, CLIENT, "n0nce")["sub"] == "u1"
    with pytest.raises(sso.OIDCError):
        sso.validate_id_token(_token(_keypair()[0], kid=None), both, ISSUER, CLIENT, "n0nce")
    with pytest.raises(sso.OIDCError):
        sso.validate_id_token(_token(key1, kid="nope"), both, ISSUER, CLIENT, "n0nce")


def test_username_mapping():
    assert sso.username_from_claims({"email": "Bob.Smith@example.com", "email_verified": True}) == "bob.smith"
    assert sso.username_from_claims({"email": "Bob.Smith@example.com"}) is None  # unverified email: never used
    assert sso.username_from_claims({"email": "bob@example.com", "email_verified": "false"}) is None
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


# ---- OIDC callback: linking rules --------------------------------------------------------


@pytest.fixture
def oidc(monkeypatch):
    key, key_set = _keypair()
    monkeypatch.setattr(config, "OIDC_ENABLED", True)
    monkeypatch.setattr(config, "OIDC_ISSUER", ISSUER)
    monkeypatch.setattr(config, "OIDC_CLIENT_ID", CLIENT)
    monkeypatch.setattr(config, "OIDC_ADMIN_GROUP", "")
    monkeypatch.setattr(config, "OIDC_AUTOCREATE", False)
    monkeypatch.setattr(config, "OIDC_LINK_BY_USERNAME", False)
    current = {}

    async def exchange_code(code, verifier, redirect_uri):
        return {"id_token": _token(key, **current)}

    async def jwks(force=False):
        return key_set

    async def discovery():
        return {"authorization_endpoint": "https://idp.example.com/auth"}

    monkeypatch.setattr(sso, "exchange_code", exchange_code)
    monkeypatch.setattr(sso, "jwks", jwks)
    monkeypatch.setattr(sso, "discovery", discovery)
    return current


async def _callback(client, connect_user=None):
    """Run the callback as the IdP would: with a valid state cookie (the id_token comes from the `oidc` fixture)."""
    state_cookie = sso.pack_state("st", "n0nce", "verifier", connect_user)
    return await client.get(
        "/api/auth/oidc/callback",
        params={"code": "c", "state": "st"},
        headers={"Cookie": f"dialdeck_oidc={state_cookie}"},
    )


async def _signed_in_as(client) -> str | None:
    r = await client.get("/api/auth/me")
    return r.json()["username"] if r.status_code == 200 else None


async def _links():
    async with database.SessionLocal() as db:
        return (await db.scalars(select(OidcLink))).all()


async def test_oidc_never_links_existing_local_account_by_name(app, admin, oidc):
    oidc.update(sub="evil", preferred_username="Admin")
    async with client_from(app, "127.0.0.1") as c:
        r = await _callback(c)
        assert r.status_code == 303 and "sso_error=local_exists" in r.headers["location"]
        assert "dialdeck_session" not in r.headers.get("set-cookie", "")
        assert await _signed_in_as(c) is None
    assert await _links() == []
    # unverified email can't pose as a username either
    oidc.update(preferred_username=None, email="admin@example.com", email_verified=False)
    async with client_from(app, "127.0.0.1") as c:
        r = await _callback(c)
        assert "sso_error" in r.headers["location"] and await _signed_in_as(c) is None


async def test_oidc_autocreate_collision_is_refused_not_linked(app, admin, make_user, oidc, monkeypatch):
    monkeypatch.setattr(config, "OIDC_AUTOCREATE", True)
    await make_user("bob")
    oidc.update(sub="s-bob", preferred_username="bob")
    async with client_from(app, "127.0.0.1") as c:
        assert "sso_error" in (await _callback(c)).headers["location"]
    assert await _links() == []
    oidc.update(sub="s-carol", preferred_username="carol")
    async with client_from(app, "127.0.0.1") as c:
        r = await _callback(c)
        assert r.headers["location"] == "/" and "max-age=86400" in r.headers["set-cookie"].lower()  # OIDC_SESSION_HOURS
        assert await _signed_in_as(c) == "carol"
    assert [x.subject for x in await _links()] == ["s-carol"]


async def test_oidc_link_by_username_opt_in_never_admins(app, admin, make_user, oidc, monkeypatch):
    monkeypatch.setattr(config, "OIDC_LINK_BY_USERNAME", True)
    oidc.update(sub="evil", preferred_username="admin")
    async with client_from(app, "127.0.0.1") as c:
        assert "sso_error" in (await _callback(c)).headers["location"]
    await make_user("bob")
    oidc.update(sub="s-bob", preferred_username="bob")
    async with client_from(app, "127.0.0.1") as c:
        assert (await _callback(c)).headers["location"] == "/"
        assert await _signed_in_as(c) == "bob"
    oidc.update(sub="s-other", preferred_username="bob")  # bob already has an identity
    async with client_from(app, "127.0.0.1") as c:
        assert "sso_error" in (await _callback(c)).headers["location"]


async def test_oidc_connect_flow_links_signed_in_user(app, admin, oidc):
    r = await admin.get("/api/auth/oidc/connect")
    assert r.status_code == 302 and r.headers["location"].startswith("https://idp.example.com/auth")
    query = parse_qs(urlparse(r.headers["location"]).query)
    state = query["state"][0]
    assert sso.unpack_state(admin.cookies.get("dialdeck_oidc"))["c"] == (await admin.get("/api/auth/me")).json()["id"]
    oidc.update(sub="s-admin", preferred_username="whatever-the-idp-says", nonce=query["nonce"][0])
    r = await admin.get("/api/auth/oidc/callback", params={"code": "c", "state": state})
    assert r.status_code == 303 and "sso_connected" in r.headers["location"]
    assert [(x.subject, x.user_id) for x in await _links()] == [(("s-admin"), 1)]
    oidc.update(nonce="n0nce")
    async with client_from(app, "127.0.0.1") as c:  # now that identity signs in as admin, whatever its username
        assert (await _callback(c)).headers["location"] == "/"
        assert await _signed_in_as(c) == "admin"
    async with client_from(app, "127.0.0.1") as anon:  # connect needs a session
        assert (await anon.get("/api/auth/oidc/connect")).status_code == 401
        # a connect state is bound to the user who started it
        r = await _callback(anon, connect_user=1)
        assert "sso_error" in r.headers["location"]


async def _link_admin():
    async with database.SessionLocal() as db:
        db.add(OidcLink(issuer=ISSUER, subject="s-admin", user_id=1))
        await db.commit()


async def test_sso_session_counts_as_reauthentication(app, admin, oidc, monkeypatch):
    """An admin who signs in through SSO has no password to type: a recent SSO sign-in confirms sensitive actions."""
    from backend.api import auth as auth_api

    await _link_admin()
    oidc.update(sub="s-admin", preferred_username="whatever", nonce="n0nce")
    new = {"username": "sso-made", "password": "x"}
    async with client_from(app, "127.0.0.1") as c:
        assert (await _callback(c)).headers["location"] == "/"
        assert (await c.post("/api/users", json=new)).status_code == 201  # no password sent
        assert (await c.post("/api/users", json={**new, "username": "two"})).status_code == 201
        monkeypatch.setattr(auth_api, "SSO_REAUTH_SECONDS", 0)  # "issued more than 10 minutes ago"
        r = await c.post("/api/users", json={**new, "username": "three"})
        assert r.status_code == 401 and r.json()["detail"] == "password_required"
    # a local password session never gets this shortcut
    monkeypatch.undo()
    async with client_from(app, "127.0.0.1") as c:
        await c.post("/api/auth/login", json={"username": "admin", "password": "admin-pass-1"})
        assert (await c.post("/api/users", json={**new, "username": "four"})).status_code == 401


async def test_sso_reauth_round_trip(app, admin, oidc):
    await _link_admin()
    r = await admin.get("/api/auth/oidc/reauth", params={"next": "/users"})
    assert r.status_code == 302 and "prompt=login" in r.headers["location"]
    state = parse_qs(urlparse(r.headers["location"]).query)
    saved = sso.unpack_state(admin.cookies.get("dialdeck_oidc"))
    assert saved["r"] == "/users" and "c" not in saved
    oidc.update(sub="s-admin", preferred_username="x", nonce=state["nonce"][0])
    r = await admin.get("/api/auth/oidc/callback", params={"code": "c", "state": state["state"][0]})
    assert r.status_code == 303 and r.headers["location"] == "/users"
    admin.reauth_pw = None
    assert (await admin.post("/api/users", json={"username": "after-sso", "password": "x"})).status_code == 201
    # a different identity cannot re-confirm this session
    r = await admin.get("/api/auth/oidc/reauth")
    state = parse_qs(urlparse(r.headers["location"]).query)
    oidc.update(sub="someone-else", nonce=state["nonce"][0])
    r = await admin.get("/api/auth/oidc/callback", params={"code": "c", "state": state["state"][0]})
    assert "sso_error=signin_required" in r.headers["location"]
    async with client_from(app, "127.0.0.1") as anon:
        assert (await anon.get("/api/auth/oidc/reauth")).status_code == 401


def test_reauth_next_is_a_local_path():
    assert sso.safe_next("/users") == "/users"
    for bad in ("https://evil.example/", "//evil.example", "users", "/\\evil", "/" + "a" * 300):
        assert sso.safe_next(bad) == "/"


async def test_proxy_session_counts_as_reauthentication(app, proxy_cfg):
    hdr = {"Remote-User": "boss", "Remote-Groups": "dialdeck-admins"}
    async with client_from(app, "10.1.2.3") as c:
        assert (await c.get("/api/auth/me", headers=hdr)).json()["role"] == "admin"
        r = await c.post("/api/users", json={"username": "viaproxy", "password": "x"}, headers=hdr)
        assert r.status_code == 201  # the trusted proxy vouches for the admin: no password prompt
    async with client_from(app, "10.1.2.3") as c:  # a password session through the same proxy still has to type it
        await c.post("/api/auth/login", json={"username": "admin", "password": "admin"})
        r = await c.post("/api/users", json={"username": "nope", "password": "x"})
        assert r.status_code == 401


async def test_oidc_dangling_link_does_not_500(app, admin, oidc):
    # Foreign keys normally make a dangling link impossible; simulate a pre-FK database row.
    from sqlalchemy import insert

    async with database.engine.connect() as conn:
        await conn.exec_driver_sql("PRAGMA foreign_keys=OFF")
        await conn.execute(insert(OidcLink).values(issuer=ISSUER, subject="ghost", user_id=4242))
        await conn.commit()
        await conn.exec_driver_sql("PRAGMA foreign_keys=ON")
    oidc.update(sub="ghost", preferred_username="ghost")
    async with client_from(app, "127.0.0.1") as c:
        r = await _callback(c)
        assert r.status_code == 303 and "sso_error" in r.headers["location"]
    assert await _links() == []  # the stale link was dropped


async def test_oidc_disabled_user_refused(app, admin, make_user, oidc):
    await make_user("bob")
    async with database.SessionLocal() as db:
        bob = await db.scalar(select(User).where(User.username == "bob"))
        bob.is_disabled = True
        db.add(OidcLink(issuer=ISSUER, subject="s-bob", user_id=bob.id))
        await db.commit()
    oidc.update(sub="s-bob")
    async with client_from(app, "127.0.0.1") as c:
        assert "sso_error" in (await _callback(c)).headers["location"]


async def test_oidc_group_sync_promotes_and_demotes(app, admin, oidc, monkeypatch):
    monkeypatch.setattr(config, "OIDC_ADMIN_GROUP", "dd-admins")
    r = await admin.post("/api/users", json={"username": "boss", "password": "first-pass-1", "role": "admin"})
    uid = r.json()["id"]
    async with database.SessionLocal() as db:
        db.add(OidcLink(issuer=ISSUER, subject="s-boss", user_id=uid))
        db.add(OidcLink(issuer=ISSUER, subject="s-admin", user_id=1))
        await db.commit()

    async def role_of(user_id):
        async with database.SessionLocal() as db:
            return (await db.get(User, user_id)).role

    oidc.update(sub="s-boss", groups=["staff"])
    async with client_from(app, "127.0.0.1") as c:
        await _callback(c)
    assert await role_of(uid) == "user"  # demoted
    oidc.update(sub="s-boss", groups=["dd-admins"])
    async with client_from(app, "127.0.0.1") as c:
        await _callback(c)
    assert await role_of(uid) == "admin"  # promoted again
    oidc.update(sub="s-admin", groups=[])
    async with client_from(app, "127.0.0.1") as c:
        await _callback(c)
    assert await role_of(1) == "user"  # boss is an active admin, so admin may be demoted
    oidc.update(sub="s-boss", groups=[])
    async with client_from(app, "127.0.0.1") as c:
        await _callback(c)
    assert await role_of(uid) == "admin"  # but the last active admin is never demoted


async def test_deleted_user_totp_and_sso_not_inherited(app, admin):
    """A new user who gets a deleted user's id must not inherit their TOTP secret or SSO link."""
    from sqlalchemy import select

    from backend import database
    from backend.models_ops import OidcLink, UserTotp

    r = await admin.post("/api/users", json={"username": "gone", "password": "pw"})
    uid = r.json()["id"]
    async with database.SessionLocal() as db:
        db.add(UserTotp(user_id=uid, secret_encrypted="x", enabled=True))
        db.add(OidcLink(user_id=uid, issuer="https://idp", subject="sub-1"))
        await db.commit()
    assert (await admin.delete(f"/api/users/{uid}")).status_code == 204
    r = await admin.post("/api/users", json={"username": "newbie", "password": "pw"})
    new_id = r.json()["id"]
    async with database.SessionLocal() as db:
        assert (await db.scalars(select(UserTotp).where(UserTotp.user_id == new_id))).first() is None
        assert (await db.scalars(select(OidcLink).where(OidcLink.user_id == new_id))).first() is None


async def test_oidc_connect_refused_for_kiosk_and_guest(app, admin, make_user, oidc):
    from backend.models_modes import UserMode
    from backend.modes import blocked

    assert blocked("kiosk", "GET", "/api/auth/oidc/connect") and blocked("guest", "GET", "/api/auth/oidc/reauth")
    bob = await make_user("bob")
    bid = (await bob.get("/api/auth/me")).json()["id"]
    async with database.SessionLocal() as db:
        db.add(UserMode(user_id=bid, mode="kiosk"))
        await db.commit()
    assert (await bob.get("/api/auth/oidc/connect")).status_code == 403
    # the callback of a flow started before the mode was set must not link either
    oidc.update(sub="s-bob", preferred_username="bob")
    state_cookie = sso.pack_state("st", "n0nce", "verifier", bid)
    session = bob.cookies.get(COOKIE_NAME)
    r = await bob.get(
        "/api/auth/oidc/callback",
        params={"code": "c", "state": "st"},
        headers={"Cookie": f"dialdeck_oidc={state_cookie}; {COOKIE_NAME}={session}"},
    )
    assert "sso_error=not_allowed" in r.headers["location"]
    assert await _links() == []
