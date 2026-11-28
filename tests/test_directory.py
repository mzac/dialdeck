"""Household directory, opt-in user directory, duplicate merge."""

import pytest

from backend import models_directory  # noqa: F401  (register tables before the app creates them)
from backend.api import directory as directory_api
from tests.conftest import PROFILE


@pytest.fixture(autouse=True)
def _mounted(app):
    """The integrator mounts the router in main.py; until then mount it here (idempotent)."""
    if not any(getattr(r, "path", "") == "/api/directory" for r in app.routes):
        app.include_router(directory_api.router)


def shared(name="Plumber", number="555 0100", **kw):
    return {"name": name, "numbers": [{"label": "work", "number": number}], **kw}


def contact(name, numbers, **kw):
    return {"name": name, "numbers": [{"label": lb, "number": n} for lb, n in numbers], **kw}


async def test_shared_admin_writes_users_read(admin, make_user):
    u = await make_user("sh1")
    assert (await u.post("/api/admin/directory/shared", json=shared())).status_code == 403
    r = await admin.post("/api/admin/directory/shared", json=shared(notes="24h"))
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    assert (await u.put(f"/api/admin/directory/shared/{sid}", json=shared("X"))).status_code == 403
    assert (await u.delete(f"/api/admin/directory/shared/{sid}")).status_code == 403
    got = (await u.get("/api/directory")).json()
    assert [s["name"] for s in got["shared"]] == ["Plumber"]
    assert got["shared"][0]["numbers"][0]["digits"] == "5550100"
    r = await admin.put(f"/api/admin/directory/shared/{sid}", json=shared("Plumber Joe", "555 0199"))
    assert r.json()["name"] == "Plumber Joe" and len(r.json()["numbers"]) == 1
    assert (await admin.delete(f"/api/admin/directory/shared/{sid}")).status_code == 204
    assert (await admin.delete(f"/api/admin/directory/shared/{sid}")).status_code == 404
    assert (await u.get("/api/directory")).json()["shared"] == []


async def test_shared_requires_login_and_cap(app, admin, monkeypatch):
    from httpx import ASGITransport, AsyncClient

    anon = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
    assert (await anon.get("/api/directory")).status_code == 401
    await anon.aclose()
    monkeypatch.setattr(directory_api, "MAX_SHARED", 2)
    for i in range(2):
        assert (await admin.post("/api/admin/directory/shared", json=shared(f"P{i}"))).status_code == 201
    assert (await admin.post("/api/admin/directory/shared", json=shared("P3"))).status_code == 400


async def test_directory_etag(admin, make_user):
    u = await make_user("sh2")
    r = await u.get("/api/directory")
    assert (await u.get("/api/directory", headers={"If-None-Match": r.headers["etag"]})).status_code == 304
    await admin.post("/api/admin/directory/shared", json=shared())
    assert (await u.get("/api/directory", headers={"If-None-Match": r.headers["etag"]})).status_code == 200


async def test_user_directory_opt_in(make_user):
    a, b, c = await make_user("da"), await make_user("db"), await make_user("dc")
    assert (await b.get("/api/directory")).json()["users"] == []
    assert (await a.get("/api/me/directory")).json()["listed"] is False
    # listing needs an extension
    assert (await a.put("/api/me/directory", json={"listed": True})).status_code == 422
    r = await a.put("/api/me/directory", json={"listed": True, "display_name": "Alice", "extension": "1001"})
    assert r.status_code == 200
    # an unlisted user (c opted out explicitly) never appears
    await c.put("/api/me/directory", json={"listed": False, "extension": "1003"})
    users = (await b.get("/api/directory")).json()["users"]
    assert [(u["name"], u["extension"]) for u in users] == [("Alice", "1001")]
    assert set(users[0]) == {"name", "extension"}  # nothing else leaks
    assert (await a.get("/api/directory")).json()["users"] == []  # not yourself
    await a.put("/api/me/directory", json={"listed": False, "extension": "1001"})
    assert (await b.get("/api/directory")).json()["users"] == []


async def test_listing_default_extension_and_profile_ownership(make_user):
    a, b = await make_user("la"), await make_user("lb")
    pid = (await a.post("/api/profiles", json=PROFILE)).json()["id"]
    assert (await b.put("/api/me/directory", json={"listed": True, "profile_id": pid})).status_code == 404
    r = await a.put("/api/me/directory", json={"listed": True, "profile_id": pid})
    assert r.json()["extension"] == PROFILE["username"]
    users = (await b.get("/api/directory")).json()["users"]
    assert users[0]["extension"] == "1001"
    text = (await b.get("/api/directory")).text
    assert "pbx.example.com" not in text and "Sup3r" not in text
    assert (await a.put("/api/me/directory", json={"listed": True, "extension": "bad ext!"})).status_code == 422


async def test_disabled_user_hidden(admin, make_user):
    a, b = await make_user("xa"), await make_user("xb")
    await a.put("/api/me/directory", json={"listed": True, "extension": "2001"})
    uid = (await admin.get("/api/users")).json()
    uid = next(u["id"] for u in uid if u["username"].startswith("xa"))
    r = await admin.put(f"/api/users/{uid}", json={"is_disabled": True})
    if r.status_code == 200:
        assert (await b.get("/api/directory")).json()["users"] == []


async def _merge(c, keep, rm, merged):
    return await c.post("/api/contacts/merge", json={"keep_id": keep, "remove_id": rm, "merged": merged})


async def test_merge_unions_numbers_and_bumps_rev(make_user):
    c = await make_user("ma")
    a = (
        await c.post(
            "/api/contacts", json=contact("Al", [("mobile", "555 010 2030")], notes="n1", ringtone="builtin:x")
        )
    ).json()
    b = (
        await c.post(
            "/api/contacts", json=contact("Albert", [("work", "5550102030"), ("home", "5550109999")], notes="n2")
        )
    ).json()
    etag = (await c.get("/api/contacts")).headers["etag"]
    merged = contact(
        "Albert",
        [("mobile", "5550102030"), ("work", "5550102030"), ("home", "5550109999")],
        notes="n1\nn2",
        ringtone="builtin:x",
    )
    r = await _merge(c, a["id"], b["id"], merged)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["id"] == a["id"] and out["name"] == "Albert" and out["ringtone"] == "builtin:x"
    assert [n["digits"] for n in out["numbers"]] == ["5550102030", "5550109999"]  # de-duplicated by digits
    lst = await c.get("/api/contacts", headers={"If-None-Match": etag})
    assert lst.status_code == 200  # rev bumped
    assert [x["id"] for x in lst.json()] == [a["id"]]


async def test_merge_ownership_and_validation(make_user):
    a, b = await make_user("oa"), await make_user("ob")
    mine = (await a.post("/api/contacts", json=contact("Mine", [("mobile", "5551112222")]))).json()
    mine2 = (await a.post("/api/contacts", json=contact("Mine2", [("mobile", "5551112222")]))).json()
    theirs = (await b.post("/api/contacts", json=contact("Theirs", [("mobile", "5553334444")]))).json()
    m = contact("Mine", [("mobile", "5551112222")])
    assert (await _merge(a, mine["id"], theirs["id"], m)).status_code == 404
    assert (await _merge(a, theirs["id"], mine["id"], m)).status_code == 404
    assert (await _merge(a, mine["id"], mine["id"], m)).status_code == 400
    assert (await _merge(a, mine["id"], 99999, m)).status_code == 404
    assert (await _merge(a, mine["id"], mine2["id"], {**m, "preferred_profile_id": 12345})).status_code == 404
    # nothing was lost by the failed attempts
    assert len((await a.get("/api/contacts")).json()) == 2
    assert [x["name"] for x in (await b.get("/api/contacts")).json()] == ["Theirs"]


async def test_merge_keeps_screening_bypass(make_user):
    c = await make_user("mb")
    a = (await c.post("/api/contacts", json=contact("A1", [("mobile", "5550001111")]))).json()
    b = (await c.post("/api/contacts", json=contact("A2", [("mobile", "5550001111")]))).json()
    prefs = (await c.get("/api/screening")).json()["prefs"]
    prefs["bypass_contacts"] = [b["id"]]
    assert (await c.put("/api/screening/prefs", json=prefs)).status_code == 200
    await _merge(c, a["id"], b["id"], contact("A1", [("mobile", "5550001111")]))
    assert (await c.get("/api/screening")).json()["prefs"]["bypass_contacts"] == [a["id"]]
