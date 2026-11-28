"""Feature-code buttons (J2): CRUD, template validation, the cap, and per-user isolation."""

import pytest

import backend.models_features  # noqa: F401  (registers the table before the app fixture runs create_all)
from backend.api import features

from .conftest import PROFILE


@pytest.fixture(autouse=True)
def routes(app):
    paths = {getattr(r, "path", "") for r in app.routes}
    if "/api/features" not in paths:  # the integrator includes this in main.py
        n = len(app.router.routes)
        app.include_router(features.router)
        added = app.router.routes[n:]
        del app.router.routes[n:]
        app.router.routes[:0] = added


def body(**kw):
    return {"label": "Echo", "kind": "dial", "template": "600", **kw}


async def test_crud(admin):
    assert (await admin.get("/api/features")).json() == []
    r = await admin.post("/api/features", json=body(template="*72 {number}", where="phone"))
    assert r.status_code == 201, r.text
    b = r.json()
    assert (b["template"], b["where"], b["kind"], b["profile_id"], b["contact_id"]) == (
        "*72{number}",
        "phone",
        "dial",
        None,
        None,
    )
    r = await admin.put(f"/api/features/{b['id']}", json=body(label="Park", kind="transfer", template="700"))
    assert r.status_code == 200 and r.json()["kind"] == "transfer"
    assert [x["label"] for x in (await admin.get("/api/features")).json()] == ["Park"]
    assert (await admin.delete(f"/api/features/{b['id']}")).status_code == 204
    assert (await admin.delete(f"/api/features/{b['id']}")).status_code == 404


@pytest.mark.parametrize(
    "template",
    ["", "  ", "abc", "70;x", "{foo}", "{number", "*72{number}}", "a" * 40, "7" * 33, "sip:700", "7\n0x", "{Number}"],
)
async def test_rejects_bad_templates(admin, template):
    assert (await admin.post("/api/features", json=body(template=template))).status_code == 422


@pytest.mark.parametrize("template", ["4242", "**{ext}", "*8", "{slot}", "+15551234,,1#;2", "70{slot}"])
async def test_accepts_templates(admin, template):
    assert (await admin.post("/api/features", json=body(template=template))).status_code == 201


async def test_rejects_bad_fields(admin):
    for kw in [{"kind": "exec"}, {"where": "x"}, {"label": ""}, {"label": "a\x00b"}, {"label": "x" * 33}]:
        assert (await admin.post("/api/features", json=body(**kw))).status_code == 422


async def test_cap_is_40(admin):
    for i in range(40):
        assert (await admin.post("/api/features", json=body(label=f"b{i}"))).status_code == 201
    assert (await admin.post("/api/features", json=body())).status_code == 409


async def test_positions_append(admin):
    a = (await admin.post("/api/features", json=body(label="a"))).json()
    b = (await admin.post("/api/features", json=body(label="b"))).json()
    assert b["position"] > a["position"]
    await admin.put(f"/api/features/{b['id']}", json=body(label="b", position=0))
    await admin.put(f"/api/features/{a['id']}", json=body(label="a", position=5))
    assert [x["label"] for x in (await admin.get("/api/features")).json()] == ["b", "a"]


async def test_profile_and_contact_scope(admin, make_user):
    pid = (await admin.post("/api/profiles", json=PROFILE)).json()["id"]
    cr = await admin.post("/api/contacts", json={"name": "Bob", "numbers": [{"number": "602"}]})
    assert cr.status_code in (200, 201), cr.text
    cid = cr.json()["id"]
    r = await admin.post("/api/features", json=body(kind="dtmf", template="4242", profile_id=pid, contact_id=cid))
    assert r.status_code == 201 and (r.json()["profile_id"], r.json()["contact_id"]) == (pid, cid)

    other = await make_user("eve")
    assert (await other.post("/api/features", json=body(profile_id=pid))).status_code == 404
    assert (await other.post("/api/features", json=body(contact_id=cid))).status_code == 404
    assert (await admin.post("/api/features", json=body(profile_id=9999))).status_code == 404
    assert (await admin.post("/api/features", json=body(contact_id=9999))).status_code == 404


async def test_users_only_see_their_own(admin, make_user):
    mine = (await admin.post("/api/features", json=body())).json()
    other = await make_user("eve")
    assert (await other.get("/api/features")).json() == []
    assert (await other.put(f"/api/features/{mine['id']}", json=body())).status_code == 404
    assert (await other.delete(f"/api/features/{mine['id']}")).status_code == 404
    assert len((await admin.get("/api/features")).json()) == 1


async def test_requires_login(app):
    from .conftest import _client

    c = await _client(app)
    assert (await c.get("/api/features")).status_code == 401
    await c.aclose()
