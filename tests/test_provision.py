import hashlib
import time
from datetime import datetime, timedelta, timezone

from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from backend import database, totp
from backend.crypto import ctx_totp, encrypt
from backend.models import User
from backend.models_ops import UserTotp
from backend.models_provision import ProvisionToken


async def anon(app) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def uid(c: AsyncClient) -> int:
    return (await c.get("/api/auth/me")).json()["id"]


async def test_qr_single_use_signs_in(app, make_user):
    alice = await make_user("alice")
    r = await alice.post("/api/provision/qr", json={})
    assert r.status_code == 201
    tok = r.json()["token"]
    assert r.json()["path"] == f"/#/provision/{tok}"
    async with await anon(app) as dev:
        assert (await dev.get("/api/auth/me")).status_code == 401
        r = await dev.post("/api/provision/redeem", json={"token": tok})
        assert r.status_code == 200 and r.json()["username"] == "alice"
        assert (await dev.get("/api/auth/me")).json()["username"] == "alice"
        # the link is dead now
        async with await anon(app) as dev2:
            assert (await dev2.post("/api/provision/redeem", json={"token": tok})).status_code == 410
            assert (await dev2.post("/api/provision/info", json={"token": tok})).status_code == 410


async def test_hashed_at_rest(app, make_user):
    alice = await make_user("alice")
    tok = (await alice.post("/api/provision/qr", json={})).json()["token"]
    async with database.SessionLocal() as db:
        row = await db.scalar(select(ProvisionToken))
        assert row.token_hash == hashlib.sha256(tok.encode()).hexdigest()
        assert tok not in row.token_hash and len(tok) >= 40


async def _expire(row_id: int):
    async with database.SessionLocal() as db:
        row = await db.get(ProvisionToken, row_id)
        row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        await db.commit()


async def test_expiry_and_ttls(app, make_user, admin):
    alice = await make_user("alice")
    r = (await alice.post("/api/provision/qr", json={})).json()
    exp = datetime.fromisoformat(r["expires_at"])
    assert timedelta(minutes=9) < exp - datetime.now(timezone.utc) <= timedelta(minutes=10)
    inv = (await admin.post("/api/provision/invite", json={"username": "newbie"})).json()
    assert (
        timedelta(days=6) < datetime.fromisoformat(inv["expires_at"]) - datetime.now(timezone.utc) <= timedelta(days=7)
    )
    await _expire(r["id"])
    async with await anon(app) as dev:
        assert (await dev.post("/api/provision/redeem", json={"token": r["token"]})).status_code == 410
    assert (await alice.get("/api/provision")).json() == []  # expired ones are not outstanding


async def test_revoke_and_permissions(app, make_user, admin):
    alice = await make_user("alice")
    bob = await make_user("bob")
    a = (await alice.post("/api/provision/qr", json={})).json()
    # bob can't list or revoke alice's token, nor mint one for her
    assert (await bob.get("/api/provision")).json() == []
    assert (await bob.delete(f"/api/provision/{a['id']}")).status_code == 404
    assert (await bob.post("/api/provision/qr", json={"user_id": a["user_id"]})).status_code == 404
    # admin sees and can revoke it
    listed = (await admin.get("/api/provision")).json()
    assert [t["id"] for t in listed] == [a["id"]]
    assert "token" not in listed[0]
    assert (await admin.delete(f"/api/provision/{a['id']}")).status_code == 200
    async with await anon(app) as dev:
        assert (await dev.post("/api/provision/redeem", json={"token": a["token"]})).status_code == 410
    # an admin can mint a QR for any user; the token signs in as that user
    b = (await admin.post("/api/provision/qr", json={"user_id": await uid(bob)})).json()
    async with await anon(app) as dev:
        assert (await dev.post("/api/provision/redeem", json={"token": b["token"]})).status_code == 200
        assert (await dev.get("/api/auth/me")).json()["username"] == "bob"
    # users can't create invites
    assert (await alice.post("/api/provision/invite", json={"username": "zed"})).status_code == 403


async def test_wrong_purpose_and_unknown(app, make_user, admin):
    alice = await make_user("alice")
    inv = (await admin.post("/api/provision/invite", json={"user_id": await uid(alice)})).json()
    async with await anon(app) as dev:
        # an invite needs a password: it is not a QR sign-in
        r = await dev.post("/api/provision/redeem", json={"token": inv["token"]})
        assert r.status_code == 400
        assert (await dev.get("/api/auth/me")).status_code == 401
        assert (await dev.post("/api/provision/redeem", json={"token": "x" * 43})).status_code == 410
    # a non-admin cannot revoke or list an invite even for themselves
    assert (await alice.get("/api/provision")).json() == []
    assert (await alice.delete(f"/api/provision/{inv['id']}")).status_code == 404


async def test_totp_required_on_redeem(app, make_user):
    alice = await make_user("alice")
    secret = totp.new_secret()
    user_id = await uid(alice)
    async with database.SessionLocal() as db:
        db.add(UserTotp(user_id=user_id, secret_encrypted=encrypt(secret, ctx_totp(user_id)), enabled=True))
        await db.commit()
    tok = (await alice.post("/api/provision/qr", json={})).json()["token"]
    async with await anon(app) as dev:
        info = (await dev.post("/api/provision/info", json={"token": tok})).json()
        assert info["totp_required"] is True
        r = await dev.post("/api/provision/redeem", json={"token": tok})
        assert r.status_code == 401 and r.json()["detail"] == "totp_required"
        r = await dev.post("/api/provision/redeem", json={"token": tok, "totp": "000000"})
        assert r.status_code == 401
        assert (await dev.get("/api/auth/me")).status_code == 401
        code = totp.code_at(secret, int(time.time() // 30))
        r = await dev.post("/api/provision/redeem", json={"token": tok, "totp": code})
        assert r.status_code == 200  # wrong attempts did not burn the token
        assert (await dev.get("/api/auth/me")).status_code == 200


async def test_invite_sets_password_new_user(app, admin):
    r = await admin.post("/api/provision/invite", json={"username": "Newbie"})
    assert r.status_code == 201 and r.json()["username"] == "newbie"
    tok = r.json()["token"]
    assert (await admin.post("/api/provision/invite", json={"username": "newbie"})).status_code == 409
    async with await anon(app) as dev:
        info = (await dev.post("/api/provision/info", json={"token": tok})).json()
        assert info == {"purpose": "invite", "username": "newbie", "totp_required": False}
        r = await dev.post("/api/provision/redeem", json={"token": tok, "password": "brand-new-pw-1"})
        assert r.status_code == 200
        me = (await dev.get("/api/auth/me")).json()
        assert me["username"] == "newbie" and me["must_change_password"] is False
    async with await anon(app) as dev3:
        r = await dev3.post("/api/auth/login", json={"username": "newbie", "password": "brand-new-pw-1"})
        assert r.status_code == 200
    async with database.SessionLocal() as db:
        assert (await db.scalar(select(User).where(User.username == "newbie"))).role == "user"


async def test_invite_existing_user_resets_password(app, make_user, admin):
    alice = await make_user("alice")
    tok = (await admin.post("/api/provision/invite", json={"user_id": await uid(alice)})).json()["token"]
    async with await anon(app) as dev:
        assert (
            await dev.post("/api/provision/redeem", json={"token": tok, "password": "reset-pw-123"})
        ).status_code == 200
    assert (await alice.get("/api/auth/me")).status_code == 401  # old sessions dropped
    async with await anon(app) as dev:
        r = await dev.post("/api/auth/login", json={"username": "alice", "password": "reset-pw-123"})
        assert r.status_code == 200


async def test_redeem_throttled(app):
    async with await anon(app) as dev:
        codes = [(await dev.post("/api/provision/redeem", json={"token": "y" * 43})).status_code for _ in range(12)]
    assert codes[0] == 410 and codes[-1] == 429
