"""Intercom / Page buttons (I4): per-line CRUD, the cap, household buttons, validation and per-user isolation."""

import pytest

import backend.models_paging  # noqa: F401  (registers the table before the app fixture runs create_all)
from backend.api import paging

from .conftest import PROFILE


@pytest.fixture(autouse=True)
def routes(app):
    paths = {getattr(r, "path", "") for r in app.routes}
    if "/api/paging" not in paths:  # the integrator includes this in main.py
        n = len(app.router.routes)
        app.include_router(paging.router)
        added = app.router.routes[n:]
        del app.router.routes[n:]
        app.router.routes[:0] = added


async def _line(c) -> int:
    r = await c.post("/api/profiles", json=PROFILE)
    assert r.status_code in (200, 201), r.text
    return r.json()["id"]


async def test_crud(admin):
    pid = await _line(admin)
    assert (await admin.get("/api/paging")).json() == {"buttons": [], "shared": []}
    r = await admin.post("/api/paging", json={"profile_id": pid, "label": " Kitchen ", "target": "*80 101"})
    assert r.status_code == 201
    b = r.json()
    assert (b["label"], b["target"], b["profile_id"], b["shared"]) == ("Kitchen", "*80101", pid, False)
    r = await admin.put(f"/api/paging/{b['id']}", json={"label": "All", "target": "7000"})
    assert r.json()["target"] == "7000"
    assert [x["label"] for x in (await admin.get("/api/paging")).json()["buttons"]] == ["All"]
    assert (await admin.delete(f"/api/paging/{b['id']}")).status_code == 204
    assert (await admin.delete(f"/api/paging/{b['id']}")).status_code == 404


async def test_cap_is_8_per_line(admin):
    p1, p2 = await _line(admin), await _line(admin)
    for i in range(8):
        r = await admin.post("/api/paging", json={"profile_id": p1, "label": f"b{i}", "target": "7000"})
        assert r.status_code == 201
    assert (await admin.post("/api/paging", json={"profile_id": p1, "label": "x", "target": "7000"})).status_code == 409
    assert (await admin.post("/api/paging", json={"profile_id": p2, "label": "x", "target": "7000"})).status_code == 201


@pytest.mark.parametrize("target", ["", "  ", "70;00", "a" * 65, "x/y", "bob@example.com", "sip:a"])
async def test_rejects_bad_targets(admin, target):
    pid = await _line(admin)
    r = await admin.post("/api/paging", json={"profile_id": pid, "label": "x", "target": target})
    assert r.status_code == 422


async def test_rejects_bad_label(admin):
    pid = await _line(admin)
    for label in ["", "  ", "a\x00b", "x" * 65]:
        r = await admin.post("/api/paging", json={"profile_id": pid, "label": label, "target": "7000"})
        assert r.status_code == 422


async def test_isolation(admin, make_user):
    carol = await make_user("carol")
    pid = await _line(admin)
    b = (await admin.post("/api/paging", json={"profile_id": pid, "label": "Mine", "target": "7000"})).json()
    assert (await carol.get("/api/paging")).json()["buttons"] == []
    # carol cannot add to the admin's line, nor edit or delete the admin's button: always 404
    r = await carol.post("/api/paging", json={"profile_id": pid, "label": "x", "target": "1"})
    assert r.status_code == 404
    assert (await carol.put(f"/api/paging/{b['id']}", json={"label": "x", "target": "1"})).status_code == 404
    assert (await carol.delete(f"/api/paging/{b['id']}")).status_code == 404
    assert (await admin.get("/api/paging")).json()["buttons"][0]["label"] == "Mine"


async def test_household_buttons(admin, make_user):
    carol = await make_user("carol")
    r = await admin.post("/api/paging/household", json={"label": "Everyone", "target": "*80101"})
    assert r.status_code == 201 and r.json()["shared"] is True and r.json()["profile_id"] is None
    hid = r.json()["id"]
    for c in (admin, carol):
        assert [s["label"] for s in (await c.get("/api/paging")).json()["shared"]] == ["Everyone"]
    # read-only for non-admins
    assert (await carol.post("/api/paging/household", json={"label": "x", "target": "1"})).status_code == 403
    assert (await carol.put(f"/api/paging/household/{hid}", json={"label": "x", "target": "1"})).status_code == 403
    assert (await carol.delete(f"/api/paging/household/{hid}")).status_code == 403
    # the per-user endpoints never touch household rows
    assert (await carol.put(f"/api/paging/{hid}", json={"label": "x", "target": "1"})).status_code == 404
    assert (await carol.delete(f"/api/paging/{hid}")).status_code == 404
    r = await admin.put(f"/api/paging/household/{hid}", json={"label": "House", "target": "7000"})
    assert r.json()["label"] == "House"
    assert (await admin.delete(f"/api/paging/household/{hid}")).status_code == 204
    assert (await admin.delete(f"/api/paging/household/{hid}")).status_code == 404


async def test_household_cap(admin):
    for i in range(8):
        assert (await admin.post("/api/paging/household", json={"label": f"h{i}", "target": "7000"})).status_code == 201
    assert (await admin.post("/api/paging/household", json={"label": "x", "target": "7000"})).status_code == 409


async def test_requires_login(app):
    from tests.conftest import _client

    c = await _client(app)
    assert (await c.get("/api/paging")).status_code == 401
    await c.aclose()


@pytest.mark.parametrize("target", ["911", "112", "999", "000", "110", "119", "+911", "*67911", "911#", "#31#112"])
async def test_rejects_emergency_targets(admin, target):
    pid = await _line(admin)
    r = await admin.post("/api/paging", json={"profile_id": pid, "label": "x", "target": target})
    assert r.status_code == 422, target
    r = await admin.post("/api/paging/household", json={"label": "x", "target": target})
    assert r.status_code == 422, target
    ok = await admin.post("/api/paging", json={"profile_id": pid, "label": "x", "target": "7000"})
    assert (await admin.put(f"/api/paging/{ok.json()['id']}", json={"label": "x", "target": target})).status_code == 422


async def test_emergency_follows_the_owners_policy_list(admin, make_user):
    from backend.api.paging import is_emergency_target

    assert is_emergency_target("15", {"15"}) and not is_emergency_target("15")
    assert not is_emergency_target("9115") and not is_emergency_target("7000")
    bob = await make_user("bob")
    uid = next(u["id"] for u in (await admin.get("/api/users")).json() if u["username"] == "bob")
    r = await admin.put(f"/api/users/{uid}/policy", json={"mode": "open", "emergency_numbers": ["911", "15"]})
    assert r.status_code == 200, r.text
    pid = await _line(bob)
    assert (await bob.post("/api/paging", json={"profile_id": pid, "label": "x", "target": "15"})).status_code == 422
    # another user's list does not apply to my own buttons, but household buttons honour everybody's
    pa = await _line(admin)
    assert (await admin.post("/api/paging", json={"profile_id": pa, "label": "x", "target": "15"})).status_code == 201
    assert (await admin.post("/api/paging/household", json={"label": "x", "target": "15"})).status_code == 422
