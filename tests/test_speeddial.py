"""Speed dial (I1, #28): CRUD, validation, slot range, and per-user isolation."""

import pytest

import backend.models_speeddial  # noqa: F401  (registers the table before the app fixture runs create_all)
from backend.api import speeddial


@pytest.fixture(autouse=True)
def routes(app):
    paths = {getattr(r, "path", "") for r in app.routes}
    if "/api/speed-dials" not in paths:  # the integrator includes this in main.py
        n = len(app.router.routes)
        app.include_router(speeddial.router)
        added = app.router.routes[n:]
        del app.router.routes[n:]
        app.router.routes[:0] = added


async def test_crud(admin):
    assert (await admin.get("/api/speed-dials")).json() == []
    r = await admin.put("/api/speed-dials/2", json={"label": " Mum ", "number": "(555) 123-4567"})
    assert r.status_code == 200 and r.json() == {"digit": 2, "label": "Mum", "number": "5551234567"}
    await admin.put("/api/speed-dials/9", json={"label": "", "number": "bob*7"})
    r = await admin.put("/api/speed-dials/2", json={"label": "Mother", "number": "+15551234567"})  # replace
    assert r.json()["label"] == "Mother"
    rows = (await admin.get("/api/speed-dials")).json()
    assert [(x["digit"], x["number"]) for x in rows] == [(2, "+15551234567"), (9, "bob*7")]
    assert (await admin.delete("/api/speed-dials/2")).status_code == 204
    assert (await admin.delete("/api/speed-dials/2")).status_code == 404
    assert [x["digit"] for x in (await admin.get("/api/speed-dials")).json()] == [9]


@pytest.mark.parametrize("digit", [0, 1, 10, 99])
async def test_slot_range_is_2_to_9(admin, digit):
    assert (await admin.put(f"/api/speed-dials/{digit}", json={"number": "5551234"})).status_code == 404
    assert (await admin.delete(f"/api/speed-dials/{digit}")).status_code == 404


@pytest.mark.parametrize("number", ["", "   ", "55 51;234", "a" * 65, "x/y", "sip:a b", "bob@example.com", "a_b"])
async def test_rejects_bad_numbers(admin, number):
    assert (await admin.put("/api/speed-dials/3", json={"label": "x", "number": number})).status_code == 422


async def test_rejects_bad_label(admin):
    assert (await admin.put("/api/speed-dials/3", json={"label": "a\x00b", "number": "123"})).status_code == 422
    assert (await admin.put("/api/speed-dials/3", json={"label": "x" * 65, "number": "123"})).status_code == 422


async def test_users_only_see_their_own(admin, make_user):
    carol = await make_user("carol")
    await admin.put("/api/speed-dials/4", json={"label": "Admin's", "number": "111"})
    assert (await carol.get("/api/speed-dials")).json() == []
    # carol's own slot 4 is independent, and she cannot clear the admin's
    assert (await carol.delete("/api/speed-dials/4")).status_code == 404
    await carol.put("/api/speed-dials/4", json={"label": "Carol's", "number": "222"})
    assert (await admin.get("/api/speed-dials")).json()[0]["number"] == "111"
    assert (await carol.get("/api/speed-dials")).json()[0]["number"] == "222"
    assert (await carol.delete("/api/speed-dials/4")).status_code == 204
    assert len((await admin.get("/api/speed-dials")).json()) == 1


async def test_requires_login(app):
    from tests.conftest import _client

    c = await _client(app)
    assert (await c.get("/api/speed-dials")).status_code == 401
    await c.aclose()
