import sqlite3

from backend import config, crypto

from .conftest import PROFILE


async def test_default_admin_must_change_password(app):
    from httpx import ASGITransport, AsyncClient

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        hint = (await c.get("/api/auth/hint")).json()
        assert hint["default_login"] == {"username": "admin", "password": "admin"}
        await c.post("/api/auth/login", json={"username": "admin", "password": "admin"})
        assert (await c.get("/api/profiles")).status_code == 403  # must change password first
        assert (await c.get("/api/auth/me")).json()["must_change_password"] is True


async def test_hint_disappears_after_change(admin):
    assert (await admin.get("/api/auth/hint")).json()["default_login"] is None


async def test_wrong_password_and_throttle(app):
    from httpx import ASGITransport, AsyncClient

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        codes = [
            (await c.post("/api/auth/login", json={"username": "admin", "password": "nope"})).status_code
            for _ in range(11)
        ]
    assert codes[:10] == [401] * 10
    assert codes[10] == 429


async def test_non_admin_cannot_reach_admin_endpoints(make_user):
    bob = await make_user("bob")
    assert (await bob.get("/api/users")).status_code == 403
    assert (await bob.post("/api/users", json={"username": "x1", "password": "12345678"})).status_code == 403
    assert (await bob.patch("/api/users/1", json={"role": "user"})).status_code == 403
    assert (await bob.delete("/api/users/1")).status_code == 403


async def test_user_cannot_touch_another_users_profile(make_user):
    alice = await make_user("alice")
    bob = await make_user("bob")
    r = await alice.post("/api/profiles", json=PROFILE)
    assert r.status_code == 201, r.text
    pid = r.json()["id"]

    assert (await bob.get(f"/api/profiles/{pid}")).status_code == 404
    assert (await bob.put(f"/api/profiles/{pid}", json=PROFILE)).status_code == 404
    assert (await bob.delete(f"/api/profiles/{pid}")).status_code == 404
    assert (await bob.get(f"/api/profiles/{pid}/webrtc")).status_code == 404
    assert (await bob.get("/api/profiles")).json() == []
    assert [p["id"] for p in (await bob.get("/api/status")).json()["profiles"]] == []
    # still intact for alice
    assert (await alice.get(f"/api/profiles/{pid}")).status_code == 200


async def test_sip_password_never_leaves_the_server(make_user, admin):
    alice = await make_user("alice")
    secret = PROFILE["password"]
    r = await alice.post("/api/profiles", json=PROFILE)
    pid = r.json()["id"]
    responses = [
        r.text,
        (await alice.get("/api/profiles")).text,
        (await alice.get(f"/api/profiles/{pid}")).text,
        (await alice.get(f"/api/profiles/{pid}/webrtc")).text,
        (await alice.get("/api/status")).text,
        (await admin.get("/api/status")).text,
    ]
    for body in responses:
        assert secret not in body
    assert r.json()["has_password"] is True

    # not in the database in plaintext, but decryptable with the key
    db = sqlite3.connect(str(_db_path()))
    dump = "\n".join(db.iterdump())
    assert secret not in dump
    ct, owner = db.execute("select secret_ciphertext, owner_id from sip_profiles where id=?", (pid,)).fetchone()
    assert ct.startswith("v2:") and crypto.decrypt(ct, crypto.ctx_profile(owner)) == secret


def _db_path():
    from backend import database

    return database.engine.url.database


async def test_update_without_password_keeps_it(make_user):
    alice = await make_user("alice")
    pid = (await alice.post("/api/profiles", json=PROFILE)).json()["id"]
    body = {**PROFILE, "label": "Renamed", "password": ""}
    r = await alice.put(f"/api/profiles/{pid}", json=body)
    assert r.status_code == 200 and r.json()["has_password"] is True and r.json()["label"] == "Renamed"


async def test_first_profile_becomes_default_and_only_one_default(make_user):
    alice = await make_user("alice")
    a = (await alice.post("/api/profiles", json=PROFILE)).json()
    assert a["is_default"] is True
    b = (await alice.post("/api/profiles", json={**PROFILE, "label": "Home", "is_default": True})).json()
    profiles = {p["id"]: p for p in (await alice.get("/api/profiles")).json()}
    assert profiles[b["id"]]["is_default"] and not profiles[a["id"]]["is_default"]


async def test_webrtc_session_gives_browser_leg_creds_only(make_user):
    alice = await make_user("alice")
    pid = (await alice.post("/api/profiles", json=PROFILE)).json()["id"]
    s = (await alice.get(f"/api/profiles/{pid}/webrtc")).json()
    assert s["username"] == f"p{pid}-web"
    assert s["ws_path"] == "/ws-sip"
    assert s["password"] and s["password"] != PROFILE["password"]


async def test_rejects_config_injection(make_user):
    alice = await make_user("alice")
    bad = [
        {"server_host": "pbx.example.com\n[evil]"},
        {"server_host": "pbx;example"},
        {"username": "1001\ntype=endpoint"},
        {"username": "a;b"},
        {"display_name": 'x" <666>'},
        {"password": "abc\ndef"},
        {"domain": "a b"},
        {"transport": "tls; foo"},
        {"codecs": ["ulaw", "all"]},
        {"server_host": "10.0.0.5:5060"},
        {"server_host": "::::"},
    ]
    for patch in bad:
        r = await alice.post("/api/profiles", json={**PROFILE, **patch})
        assert r.status_code == 422, (patch, r.text)


async def test_ipv6_server_accepted(make_user):
    alice = await make_user("alice")
    r = await alice.post("/api/profiles", json={**PROFILE, "server_host": "[2001:db8::1]"})
    assert r.status_code == 201 and r.json()["server_host"] == "2001:db8::1"


async def test_short_passwords_allowed(admin):
    r = await admin.post("/api/users", json={"username": "kid", "password": "1"})
    assert r.status_code == 201
    r = await admin.post("/api/auth/change-password", json={"current_password": "admin-pass-1", "new_password": "x"})
    assert r.status_code == 200


async def test_login_throttle_per_username_ignores_ip(app):
    from httpx import ASGITransport, AsyncClient

    codes = []
    for i in range(31):
        # a different client IP every time
        t = ASGITransport(app=app, client=(f"10.0.{i // 250}.{i % 250}", 1234))
        async with AsyncClient(transport=t, base_url="http://test") as c:
            codes.append((await c.post("/api/auth/login", json={"username": "admin", "password": "x"})).status_code)
    assert codes[-1] == 429


async def test_hint_hidden_after_admin_reset_by_other_admin(admin):
    """Hint only shows while the admin password is literally still 'admin'."""
    r = await admin.post("/api/users", json={"username": "boss", "password": "boss1", "role": "admin"})
    assert r.status_code == 201
    assert (await admin.get("/api/auth/hint")).json()["default_login"] is None


async def test_new_user_not_forced_to_change_password_by_default(app, admin):
    from httpx import ASGITransport, AsyncClient

    assert (await admin.post("/api/users", json={"username": "carol", "password": "pw"})).status_code == 201
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        me = (await c.post("/api/auth/login", json={"username": "carol", "password": "pw"})).json()
        assert me["must_change_password"] is False
        assert (await c.get("/api/profiles")).status_code == 200


async def test_admin_manages_sip_accounts_for_a_user(make_user, admin):
    bob = await make_user("bob")
    bob_id = (await bob.get("/api/auth/me")).json()["id"]
    r = await admin.post(f"/api/users/{bob_id}/profiles", json=PROFILE)
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    assert PROFILE["password"] not in r.text
    # bob sees and can use it
    mine = (await bob.get("/api/profiles")).json()
    assert [p["id"] for p in mine] == [pid] and mine[0]["is_default"]
    assert (await bob.get(f"/api/profiles/{pid}/webrtc")).status_code == 200
    # admin edits and lists it, never sees the password
    r = await admin.put(f"/api/users/{bob_id}/profiles/{pid}", json={**PROFILE, "label": "Desk", "password": ""})
    assert r.status_code == 200 and r.json()["label"] == "Desk" and r.json()["has_password"]
    listed = await admin.get(f"/api/users/{bob_id}/profiles")
    assert PROFILE["password"] not in listed.text and listed.json()[0]["label"] == "Desk"
    # wrong owner in the path → 404
    me = (await admin.get("/api/auth/me")).json()
    assert (await admin.put(f"/api/users/{me['id']}/profiles/{pid}", json=PROFILE)).status_code == 404
    assert (await admin.delete(f"/api/users/{bob_id}/profiles/{pid}")).status_code == 204
    assert (await bob.get("/api/profiles")).json() == []


async def test_non_admin_cannot_manage_other_users_sip_accounts(make_user):
    alice = await make_user("alice")
    bob = await make_user("bob")
    bob_id = (await bob.get("/api/auth/me")).json()["id"]
    assert (await alice.get(f"/api/users/{bob_id}/profiles")).status_code == 403
    assert (await alice.post(f"/api/users/{bob_id}/profiles", json=PROFILE)).status_code == 403


async def test_disabled_user_is_signed_out(make_user, admin):
    bob = await make_user("bob")
    users = {u["username"]: u for u in (await admin.get("/api/users")).json()}
    r = await admin.patch(f"/api/users/{users['bob']['id']}", json={"is_disabled": True})
    assert r.status_code == 200
    assert (await bob.get("/api/auth/me")).status_code == 401


async def test_cannot_remove_last_admin(admin):
    me = (await admin.get("/api/auth/me")).json()
    assert (await admin.patch(f"/api/users/{me['id']}", json={"role": "user"})).status_code == 400
    assert (await admin.delete(f"/api/users/{me['id']}")).status_code == 400


async def test_config_key_is_from_env():
    assert config.secret_key() == b"test-secret-key-not-for-production"


async def test_favorites_are_private_and_validated(make_user):
    alice = await make_user("alice")
    bob = await make_user("bob")
    r = await alice.post("/api/favorites", json={"name": "Mum", "number": "(555) 123-4567"})
    assert r.status_code == 201 and r.json()["number"] == "5551234567"
    fid = r.json()["id"]
    assert [f["name"] for f in (await alice.get("/api/favorites")).json()] == ["Mum"]
    assert (await bob.get("/api/favorites")).json() == []
    assert (await bob.delete(f"/api/favorites/{fid}")).status_code == 404
    assert (await bob.put(f"/api/favorites/{fid}", json={"name": "x", "number": "1"})).status_code == 404
    assert (await alice.post("/api/favorites", json={"name": "Bad", "number": "12&PJSIP/9"})).status_code == 422
    r = await alice.put(f"/api/favorites/{fid}", json={"name": "Mom", "number": "600"})
    assert r.json() == {"id": fid, "name": "Mom", "number": "600"}
    assert (await alice.delete(f"/api/favorites/{fid}")).status_code == 204


async def test_registration_endpoint_is_private_and_secret_free(make_user, admin):
    alice = await make_user("alice")
    bob = await make_user("bob")
    pid = (await alice.post("/api/profiles", json=PROFILE)).json()["id"]
    r = await alice.get(f"/api/profiles/{pid}/registration")
    assert r.status_code == 200 and "upstream" in r.json()
    assert (await bob.get(f"/api/profiles/{pid}/registration")).status_code == 404
    uid = next(u["id"] for u in (await admin.get("/api/users")).json() if u["username"] == "alice")
    ra = await admin.get(f"/api/users/{uid}/profiles/{pid}/registration")
    assert ra.status_code == 200
    assert (await alice.get(f"/api/users/{uid}/profiles/{pid}/registration")).status_code in (401, 403)
    for body in (r.text, ra.text, (await admin.get("/api/users")).text):
        assert PROFILE["password"] not in body


async def test_needs_password_flag(make_user):
    alice = await make_user("alice")
    r = await alice.post("/api/profiles", json=PROFILE)
    pid = r.json()["id"]
    assert r.json()["needs_password"] is False
    db = sqlite3.connect(str(_db_path()))
    db.execute("update sip_profiles set secret_ciphertext='garbage' where id=?", (pid,))
    db.commit()
    db.close()
    got = (await alice.get(f"/api/profiles/{pid}")).json()
    assert got["needs_password"] is True and got["has_password"] is True
    saved = await alice.put(f"/api/profiles/{pid}", json={**PROFILE, "password": "newpass1"})
    assert saved.json()["needs_password"] is False


async def test_users_list_has_last_login_and_lines(admin, make_user):
    await make_user("alice")
    users = {u["username"]: u for u in (await admin.get("/api/users")).json()}
    assert users["alice"]["last_login_at"] is not None
    assert users["alice"]["lines_registered"] == 0 and users["alice"]["lines_total"] == 0


async def test_favorites_reorder_is_per_user(make_user):
    alice = await make_user("alice")
    bob = await make_user("bob")
    ids = [
        (await alice.post("/api/favorites", json={"name": n, "number": str(i)})).json()["id"]
        for i, n in enumerate("ABC")
    ]
    bob_id = (await bob.post("/api/favorites", json={"name": "B1", "number": "9"})).json()["id"]
    r = await alice.put("/api/favorites/order", json={"ids": [ids[2], bob_id, ids[0]]})
    assert [f["name"] for f in r.json()] == ["C", "A", "B"]
    assert [f["name"] for f in (await alice.get("/api/favorites")).json()] == ["C", "A", "B"]
    assert [f["name"] for f in (await bob.get("/api/favorites")).json()] == ["B1"]


async def test_users_list_totp_enabled_and_admin_only_reset(app, admin, make_user):
    import time

    from backend import totp

    bob = await make_user("bob")
    users = {u["username"]: u for u in (await admin.get("/api/users")).json()}
    assert users["bob"]["totp_enabled"] is False
    secret = (await bob.post("/api/auth/totp/setup", json={"password": "second-pass-1"})).json()["secret"]
    code = totp.code_at(secret, int(time.time() // 30))
    assert (await bob.post("/api/auth/totp/enable", json={"code": code})).status_code == 200
    users = {u["username"]: u for u in (await admin.get("/api/users")).json()}
    assert users["bob"]["totp_enabled"] is True and users["admin"]["totp_enabled"] is False
    bob_id = users["bob"]["id"]

    assert (await bob.post(f"/api/users/{bob_id}/totp/reset")).status_code == 403
    assert (await admin.post("/api/users/9999/totp/reset")).status_code == 404
    assert (await admin.post(f"/api/users/{bob_id}/totp/reset")).status_code == 200
    users = {u["username"]: u for u in (await admin.get("/api/users")).json()}
    assert users["bob"]["totp_enabled"] is False
