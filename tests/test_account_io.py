"""Account page, portable UI prefs, and export / import (P1: #190 #191 #192)."""

import json

import pytest

import backend.models_uiprefs  # noqa: F401  (registers the table before the app fixture runs create_all)
from backend import accountio, database
from backend.api import account

from .conftest import PROFILE

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


@pytest.fixture(autouse=True)
def routes(app):
    paths = {getattr(r, "path", "") for r in app.routes}
    if "/api/account" not in paths:  # the integrator includes this in main.py
        n = len(app.router.routes)
        app.include_router(account.router)
        added = app.router.routes[n:]
        del app.router.routes[n:]
        app.router.routes[:0] = added


def raw(c, method, url, data: bytes, ctype="application/json"):
    return c.request(method, url, content=data, headers={"Content-Type": ctype, "Sec-Fetch-Site": "same-origin"})


# ---- account page -----------------------------------------------------------------------------------------------


async def test_display_name_and_color(admin):
    r = await admin.put("/api/account", json={"display_name": "  Ada  ", "avatar_color": "#3B82F6"})
    assert r.status_code == 200
    assert r.json()["display_name"] == "Ada" and r.json()["avatar_color"] == "#3b82f6"
    assert (await admin.get("/api/account")).json()["display_name"] == "Ada"
    for bad in (
        {"avatar_color": "red"},
        {"avatar_color": "#12345"},
        {"display_name": "a\x00b"},
        {"display_name": "x" * 81},
    ):
        assert (await admin.put("/api/account", json=bad)).status_code == 422
    # None leaves a field alone
    await admin.put("/api/account", json={"avatar_color": ""})
    assert (await admin.get("/api/account")).json()["display_name"] == "Ada"


async def test_avatar_upload_serve_delete(admin, make_user):
    r = await raw(admin, "POST", "/api/account/avatar", PNG, "image/png")
    assert r.status_code == 200, r.text
    assert r.json()["avatar_url"].startswith("/api/account/avatar?v=")
    g = await admin.get("/api/account/avatar")
    assert g.status_code == 200 and g.headers["content-type"] == "image/png"
    assert g.headers["x-content-type-options"] == "nosniff"
    assert g.content == PNG
    bob = await make_user("bob")
    assert (await bob.get("/api/account/avatar")).status_code == 404  # bob has no picture; never sees admin's
    assert (await admin.delete("/api/account/avatar")).status_code == 204
    assert (await admin.get("/api/account/avatar")).status_code == 404


async def test_avatar_rejects_bad_files(admin):
    assert (await raw(admin, "POST", "/api/account/avatar", PNG, "image/svg+xml")).status_code == 415
    assert (await raw(admin, "POST", "/api/account/avatar", b"<svg onload=alert(1)>", "image/png")).status_code == 400
    assert (await raw(admin, "POST", "/api/account/avatar", PNG, "image/jpeg")).status_code == 400  # type mismatch
    assert (await raw(admin, "POST", "/api/account/avatar", b"", "image/png")).status_code == 400
    big = PNG + b"\x00" * (256 * 1024)
    assert (await raw(admin, "POST", "/api/account/avatar", big, "image/png")).status_code == 413


# ---- ui prefs -----------------------------------------------------------------------------------------------------


async def test_ui_prefs_server_stamps_and_refuses_stale_base(admin):
    r = (await admin.put("/api/account/ui-prefs", json={"data": {"dialdeck.theme": "dark"}, "base": 0})).json()
    assert r["applied"] is True and r["updated_at"] > 1_600_000_000_000
    first = r["updated_at"]
    # a client clock far in the future changes nothing: the stored stamp is the server's
    r = await admin.put(
        "/api/account/ui-prefs", json={"data": {"dialdeck.theme": "light"}, "base": first, "updated_at": 9**15}
    )
    assert r.json()["applied"] is True and r.json()["updated_at"] < 9**15
    second = r.json()["updated_at"]
    assert second > first
    # a device that only saw the first copy is refused with the current one
    r = await admin.put("/api/account/ui-prefs", json={"data": {"dialdeck.theme": "dark"}, "base": first})
    assert r.status_code == 409
    assert r.json()["applied"] is False and r.json()["data"] == {"dialdeck.theme": "light"}
    assert r.json()["updated_at"] == second
    r = await admin.put("/api/account/ui-prefs", json={"data": {"dialdeck.theme": "dark"}, "base": second})
    assert r.status_code == 200
    assert (await admin.get("/api/account/ui-prefs")).json()["data"] == {"dialdeck.theme": "dark"}


@pytest.mark.parametrize(
    "data",
    [
        {"dialdeck.dev.mic": "abc"},
        {"dialdeck.audio": "{}"},
        {"dialdeck.applock": "1"},
        {"dialdeck.intercom": "{}"},
        {"dialdeck.dial": "1"},
        {"dialdeck.dial.x": "1"},
        {"dialdeck.lock.enabled": "1"},
        {"theme": "dark"},
        {"dialdeck.theme": 5},
        {"dialdeck.big": "x" * 5000},
        {f"dialdeck.k{i}": "x" * 2000 for i in range(10)},
    ],
)
async def test_ui_prefs_rejects(admin, data):
    r = await admin.put("/api/account/ui-prefs", json={"data": data, "base": 0})
    assert r.status_code == 422


async def test_ui_prefs_allows_dialpad_style_keys(admin):
    r = await admin.put("/api/account/ui-prefs", json={"data": {"dialdeck.dialpad": "1"}, "base": 0})
    assert r.status_code == 200


async def test_ui_prefs_per_user(admin, make_user):
    await admin.put("/api/account/ui-prefs", json={"data": {"dialdeck.theme": "dark"}, "base": 0})
    bob = await make_user("bob")
    assert (await bob.get("/api/account/ui-prefs")).json() == {"data": {}, "updated_at": 0, "applied": True}


# ---- export -------------------------------------------------------------------------------------------------------


async def seed(c):
    assert (await c.post("/api/profiles", json=PROFILE)).status_code in (200, 201)
    await c.put("/api/account", json={"display_name": "Ada", "avatar_color": "#112233"})
    await c.put("/api/me/prefs", json={"ring_region": "uk", "language": "fr"})
    for n, num in (("Ann", "+15550001"), ("Bo", "5550002"), ("Cy", "5550003")):
        r = await c.post("/api/contacts", json={"name": n, "numbers": [{"label": "mobile", "number": num}]})
        assert r.status_code in (200, 201), r.text
    assert (await c.post("/api/favorites", json={"name": "Home", "number": "5551234"})).status_code == 201
    assert (await c.put("/api/speed-dials/2", json={"label": "Mum", "number": "5559999"})).status_code == 200
    r = await c.post("/api/features", json={"label": "Park", "kind": "dial", "template": "*85"})
    assert r.status_code == 201
    assert (await c.post("/api/screening/blocked", json={"number": "5550666", "label": "spam"})).status_code == 201
    await c.put("/api/account/ui-prefs", json={"data": {"dialdeck.theme": "dark"}, "base": 0})


async def test_export_has_data_and_no_secrets(admin):
    await seed(admin)
    r = await admin.get("/api/account/export")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    doc = r.json()
    assert doc["format"] == "dialdeck-export" and doc["version"] == 1
    assert [c["name"] for c in doc["contacts"]] == ["Ann", "Bo", "Cy"]
    assert doc["favorites"] == [{"name": "Home", "number": "5551234"}]
    assert doc["speed_dials"][0]["digit"] == 2
    assert doc["screening"]["blocked"][0]["number"] == "5550666"
    assert doc["ui_prefs"]["data"] == {"dialdeck.theme": "dark"}
    assert doc["re_enter"]
    text = r.text.lower()
    # no encrypted / secret column of ANY table may appear, nor the secret values themselves
    cols = {c.name for t in database.Base.metadata.tables.values() for c in t.columns}
    secret_cols = {c for c in cols if any(w in c for w in ("ciphertext", "encrypted", "password", "secret", "token"))}
    assert {"secret_ciphertext", "secret_encrypted", "password_hash"} <= secret_cols
    for col in secret_cols:
        assert f'"{col}"' not in text, col
    assert PROFILE["password"].lower() not in text
    assert "profiles" not in doc and "sip_profiles" not in doc


async def test_export_is_own_data_only(admin, make_user):
    await seed(admin)
    bob = await make_user("bob")
    doc = (await bob.get("/api/account/export")).json()
    assert doc["contacts"] == [] and doc["favorites"] == [] and doc["screening"]["blocked"] == []
    assert doc["account"]["display_name"] == ""


# ---- import -------------------------------------------------------------------------------------------------------


async def test_import_into_other_user_preview_then_apply(admin, make_user):
    await seed(admin)
    doc = (await admin.get("/api/account/export")).json()
    carol = await make_user("carol")
    body = json.dumps(doc).encode()
    pv = (await raw(carol, "POST", "/api/account/import", body)).json()
    assert pv["applied"] is False and pv["sections"]["contacts"]["new"] == 3
    assert (await carol.get("/api/contacts")).json() == []  # a preview writes nothing
    ap = (await raw(carol, "POST", "/api/account/import?apply=true", body)).json()
    assert ap["applied"] is True and all(s["error"] is None for s in ap["sections"].values()), ap
    assert [c["name"] for c in (await carol.get("/api/contacts")).json()] == ["Ann", "Bo", "Cy"]
    assert [f["number"] for f in (await carol.get("/api/favorites")).json()] == ["5551234"]
    assert (await carol.get("/api/speed-dials")).json()[0]["number"] == "5559999"
    assert [b["template"] for b in (await carol.get("/api/features")).json()] == ["*85"]
    assert (await carol.get("/api/screening")).json()["blocked"][0]["number"] == "5550666"
    assert (await carol.get("/api/account")).json()["display_name"] == "Ada"
    assert (await carol.get("/api/me/prefs")).json()["language"] == "fr"
    assert (await carol.get("/api/account/ui-prefs")).json()["data"] == {"dialdeck.theme": "dark"}
    # the exporter's own data is untouched and not duplicated
    assert len((await admin.get("/api/contacts")).json()) == 3
    # importing again adds nothing (de-duplication)
    again = (await raw(carol, "POST", "/api/account/import?apply=true", body)).json()
    assert all(s["new"] == 0 for s in again["sections"].values()), again
    assert len((await carol.get("/api/contacts")).json()) == 3


async def test_import_never_overwrites_existing(admin):
    await admin.put("/api/account", json={"display_name": "Keep"})
    await admin.put("/api/speed-dials/2", json={"label": "Mine", "number": "111"})
    doc = {
        "format": "dialdeck-export",
        "version": 1,
        "account": {"display_name": "Other"},
        "speed_dials": [{"digit": 2, "label": "X", "number": "222"}, {"digit": 3, "label": "Y", "number": "333"}],
    }
    r = (await raw(admin, "POST", "/api/account/import?apply=true", json.dumps(doc).encode())).json()
    assert r["sections"]["speed_dials"] == {"new": 1, "duplicate": 1, "error": None}
    assert (await admin.get("/api/account")).json()["display_name"] == "Keep"
    nums = {s["digit"]: s["number"] for s in (await admin.get("/api/speed-dials")).json()}
    assert nums == {2: "111", 3: "333"}


async def test_import_section_is_atomic_and_others_still_apply(admin):
    doc = {
        "format": "dialdeck-export",
        "version": 1,
        "contacts": [
            {"name": "Good", "numbers": [{"label": "mobile", "number": "5551111"}]},
            {"name": "", "numbers": [{"label": "mobile", "number": "5552222"}]},  # invalid: empty name
        ],
        "favorites": [{"name": "Fav", "number": "5553333"}],
    }
    r = (await raw(admin, "POST", "/api/account/import?apply=true", json.dumps(doc).encode())).json()
    assert r["sections"]["contacts"]["error"] and r["sections"]["contacts"]["new"] == 0
    assert r["sections"]["favorites"]["new"] == 1, r
    assert (await admin.get("/api/contacts")).json() == []  # not even the good one
    assert len((await admin.get("/api/favorites")).json()) == 1


async def test_import_ignores_foreign_ids_and_admin_data(admin, make_user):
    bob = await make_user("bob")
    # ids/owner fields in the file must not steer anything; scoped features and shared contacts are not importable
    doc = {
        "format": "dialdeck-export",
        "version": 1,
        "contacts": [
            {
                "name": "Z",
                "owner_id": 1,
                "preferred_profile_id": 1,
                "ringtone": "custom:7",
                "numbers": [{"label": "work", "number": "5554444"}],
            }
        ],
        "feature_buttons": [{"label": "P", "kind": "dial", "template": "*1", "profile_id": 1, "contact_id": 1}],
        "shared_contacts": [{"name": "Everyone"}],
        "users": [{"username": "evil", "role": "admin"}],
        "role": "admin",
    }
    r = await raw(bob, "POST", "/api/account/import?apply=true", json.dumps(doc).encode())
    assert r.status_code == 200, r.text
    (c,) = (await bob.get("/api/contacts")).json()
    assert c["preferred_profile_id"] is None and c["ringtone"] == ""
    (b,) = (await bob.get("/api/features")).json()
    assert b["profile_id"] is None and b["contact_id"] is None
    assert (await admin.get("/api/contacts")).json() == []  # nothing landed on admin
    assert (await bob.get("/api/auth/me")).json()["role"] == "user"
    assert "evil" not in [u["username"] for u in (await admin.get("/api/users")).json()]


async def test_import_rejects_bad_documents(admin):
    bodies = (
        b"not json",
        b"[]",
        json.dumps({"format": "other", "version": 1}).encode(),
        json.dumps({"format": "dialdeck-export", "version": 2}).encode(),
    )
    for body in bodies:
        assert (await raw(admin, "POST", "/api/account/import", body)).status_code == 400


async def test_import_size_cap_before_parsing(admin, monkeypatch):
    called = []
    monkeypatch.setattr(accountio, "parse_document", lambda b: called.append(1))
    big = b'{"format":"dialdeck-export","version":1,"x":"' + b"a" * (5 * 1024 * 1024) + b'"}'
    r = await raw(admin, "POST", "/api/account/import", big)
    assert r.status_code == 413 and not called


async def test_import_unsafe_ui_prefs_rejected_per_section(admin):
    doc = {"format": "dialdeck-export", "version": 1, "ui_prefs": {"data": {"dialdeck.dev.mic": "x"}}}
    r = (await raw(admin, "POST", "/api/account/import?apply=true", json.dumps(doc).encode())).json()
    assert r["sections"]["ui_prefs"]["error"]
    assert (await admin.get("/api/account/ui-prefs")).json()["data"] == {}


async def test_account_requires_login(app):
    from .conftest import _client

    c = await _client(app)
    for method, url in (("GET", "/api/account"), ("GET", "/api/account/export"), ("GET", "/api/account/avatar")):
        assert (await c.request(method, url)).status_code == 401
    await c.aclose()


async def test_deleting_a_user_removes_their_avatar_files(admin, make_user):
    bob = await make_user("bob")
    assert (await raw(bob, "POST", "/api/account/avatar", PNG, "image/png")).status_code == 200
    uid = (await bob.get("/api/auth/me")).json()["id"]
    assert account.avatar_dir(uid).is_dir()
    assert (await admin.delete(f"/api/users/{uid}")).status_code in (200, 204)
    assert not account.avatar_dir(uid).exists()
