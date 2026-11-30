"""M2: account templates."""

import pytest

from backend.models_admin import ProfileTemplate  # noqa: F401  (registers the M2 tables before create_all)

TPL = {"name": "Demo PBX", "server_host": "pbx.example.com", "transport": "udp", "voicemail_number": "*97"}


@pytest.fixture(autouse=True)
def mounted(app):
    from backend.api import templates

    if not any(getattr(r, "path", "") == "/api/templates" for r in app.routes):
        app.include_router(templates.router)
        app.router.routes.insert(0, app.router.routes.pop())
    yield


async def test_admin_only(admin, make_user):
    bob = await make_user("bob")
    assert (await bob.post("/api/admin/templates", json=TPL)).status_code == 403
    assert (await bob.get("/api/admin/templates")).status_code == 403
    tid = (await admin.post("/api/admin/templates", json=TPL)).json()["id"]
    assert (await bob.put(f"/api/admin/templates/{tid}", json=TPL)).status_code == 403
    assert (await bob.delete(f"/api/admin/templates/{tid}")).status_code == 403
    assert [t["name"] for t in (await bob.get("/api/templates")).json()] == ["Demo PBX"]  # read-only list


@pytest.mark.parametrize(
    "patch",
    [
        {"server_host": "127.0.0.1"},
        {"server_host": "bad host!"},
        {"server_host": "localhost"},
        {"domain": "no spaces allowed"},
        {"voicemail_number": "abc"},
        {"name": "  "},
        {"codecs": []},
    ],
)
async def test_validation_400(admin, patch):
    r = await admin.post("/api/admin/templates", json={**TPL, **patch})
    assert r.status_code == 400, r.text


async def test_duplicate_name_409(admin):
    assert (await admin.post("/api/admin/templates", json=TPL)).status_code == 201
    assert (await admin.post("/api/admin/templates", json=TPL)).status_code == 409


async def test_from_template(admin, make_user):
    carol = await make_user("carol")
    tid = (await admin.post("/api/admin/templates", json=TPL)).json()["id"]
    r = await carol.post(
        f"/api/profiles/from-template/{tid}",
        json={"label": "Desk", "username": "1003", "password": "demo-1003", "display_name": "Carol"},
    )
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["server_host"] == "pbx.example.com" and p["username"] == "1003" and p["has_password"] is True
    assert "demo-1003" not in r.text
    assert [x["id"] for x in (await carol.get("/api/profiles")).json()] == [p["id"]]


async def test_from_template_validates_user_fields(admin, make_user):
    carol = await make_user("carol")
    tid = (await admin.post("/api/admin/templates", json=TPL)).json()["id"]
    bad = await carol.post(
        f"/api/profiles/from-template/{tid}", json={"label": "x", "username": "a b", "password": "p"}
    )
    assert bad.status_code == 400
    missing = await carol.post("/api/profiles/from-template/999", json={"label": "x", "username": "1", "password": "p"})
    assert missing.status_code == 404


async def test_template_has_no_secret_fields(admin):
    t = (await admin.post("/api/admin/templates", json={**TPL, "password": "leak", "username": "u"})).json()
    assert "password" not in t and "username" not in t
