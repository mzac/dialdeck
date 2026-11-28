"""Contacts: CRUD, per-user isolation (404), validation, number normalisation, limits."""

import pytest

from backend.api import contacts as contacts_api
from tests.conftest import PROFILE


def body(name="Alice Demo", numbers=None, **kw):
    return {"name": name, "numbers": numbers if numbers is not None else [{"label": "work", "number": "1001"}], **kw}


async def test_crud(make_user):
    c = await make_user("cuser")
    nums = [{"label": "work", "number": "1001"}, {"label": "mobile", "number": "+1 (555) 010-2030"}]
    r = await c.post("/api/contacts", json=body(company="ACME", notes="hi", numbers=nums))
    assert r.status_code == 201, r.text
    cid = r.json()["id"]
    assert [n["number"] for n in r.json()["numbers"]] == ["1001", "+15550102030"]
    assert r.json()["numbers"][1]["digits"] == "15550102030"
    r = await c.put(f"/api/contacts/{cid}", json=body("Alicia", [{"label": "sip", "number": "alice@pbx.example.com"}]))
    assert r.status_code == 200
    assert r.json()["name"] == "Alicia" and len(r.json()["numbers"]) == 1  # replaced wholesale
    assert r.json()["numbers"][0]["digits"] == ""
    lst = (await c.get("/api/contacts")).json()
    assert [x["id"] for x in lst] == [cid]
    assert (await c.delete(f"/api/contacts/{cid}")).status_code == 204
    assert (await c.get("/api/contacts")).json() == []
    assert (await c.delete(f"/api/contacts/{cid}")).status_code == 404


async def test_list_sorted_and_etag(make_user):
    c = await make_user("cuser2")
    for n in ("bob", "Alice", "carol"):
        await c.post("/api/contacts", json=body(n))
    r = await c.get("/api/contacts")
    assert [x["name"] for x in r.json()] == ["Alice", "bob", "carol"]
    etag = r.headers["etag"]
    r2 = await c.get("/api/contacts", headers={"If-None-Match": etag})
    assert r2.status_code == 304
    await c.post("/api/contacts", json=body("dave"))
    assert (await c.get("/api/contacts", headers={"If-None-Match": etag})).status_code == 200


async def test_isolation(make_user):
    a, b = await make_user("ua"), await make_user("ub")
    cid = (await a.post("/api/contacts", json=body())).json()["id"]
    assert (await b.get("/api/contacts")).json() == []
    assert (await b.put(f"/api/contacts/{cid}", json=body("Evil"))).status_code == 404
    assert (await b.delete(f"/api/contacts/{cid}")).status_code == 404
    assert (await b.post("/api/contacts/bulk-delete", json={"ids": [cid]})).status_code == 204
    got = (await a.get("/api/contacts")).json()
    assert got[0]["name"] == "Alice Demo" and len(got[0]["numbers"]) == 1


async def test_preferred_profile_must_be_own(make_user):
    a, b = await make_user("pa"), await make_user("pb")
    pid = (await a.post("/api/profiles", json=PROFILE)).json()["id"]
    r = await b.post("/api/contacts", json=body(preferred_profile_id=pid))
    assert r.status_code == 404
    cid = (await b.post("/api/contacts", json=body())).json()["id"]
    assert (await b.put(f"/api/contacts/{cid}", json=body(preferred_profile_id=pid))).status_code == 404
    r = await a.post("/api/contacts", json=body(preferred_profile_id=pid))
    assert r.status_code == 201 and r.json()["preferred_profile_id"] == pid
    assert (await a.post("/api/contacts", json=body(preferred_profile_id=99999))).status_code == 404


async def test_bulk_delete(make_user):
    c = await make_user("bd")
    ids = [(await c.post("/api/contacts", json=body(f"n{i}"))).json()["id"] for i in range(3)]
    assert (await c.post("/api/contacts/bulk-delete", json={"ids": ids[:2]})).status_code == 204
    assert [x["id"] for x in (await c.get("/api/contacts")).json()] == ids[2:]


def _n(number):
    return body(numbers=[{"label": "work", "number": number}])


@pytest.mark.parametrize(
    "payload",
    [
        body(""),
        body("   "),
        body("x" * 81),
        body("a\x00b"),
        body(company="x" * 81),
        body(notes="x" * 1001),
        body(numbers=[{"label": "fax", "number": "1"}]),
        _n(""),
        _n("12;Dial(x)"),
        _n("1" * 65),
        body(ringtone="../etc"),
        body(numbers=[{"label": "work", "number": str(i)} for i in range(11)]),
    ],
)
async def test_validation(make_user, payload):
    c = await make_user("val")
    assert (await c.post("/api/contacts", json=payload)).status_code == 422


async def test_numberless_contact_and_ringtone_ok(make_user):
    c = await make_user("val2")
    r = await c.post("/api/contacts", json=body(numbers=[], ringtone="builtin:marimba"))
    assert r.status_code == 201 and r.json()["ringtone"] == "builtin:marimba"


async def test_contact_limit(make_user, monkeypatch):
    monkeypatch.setattr(contacts_api, "MAX_CONTACTS", 2)
    c = await make_user("lim")
    assert (await c.post("/api/contacts", json=body("a"))).status_code == 201
    assert (await c.post("/api/contacts", json=body("b"))).status_code == 201
    assert (await c.post("/api/contacts", json=body("c"))).status_code == 400


def test_normalize():
    n = contacts_api.normalize_number
    assert n(" +44 (0) 20-7946.0958 ") == "+4402079460958"
    assert n("*67 123#") == "*67123#"
    assert n("Bob.Smith@pbx-1.example.com") == "Bob.Smith@pbx-1.example.com"
    assert contacts_api.number_digits("sip1234@host") == "1234"
    assert contacts_api.number_digits("9" * 40) == "9" * 32


async def test_user_delete_removes_contacts(admin, make_user):
    from sqlalchemy import func, select

    from backend import database
    from backend.models_contacts import Contact, ContactNumber

    c = await make_user("gone")
    await c.post("/api/contacts", json=body())
    users = (await admin.get("/api/users")).json()
    uid = next(u["id"] for u in users if u["username"] == "gone")
    assert (await admin.delete(f"/api/users/{uid}")).status_code == 204
    async with database.SessionLocal() as db:
        assert await db.scalar(select(func.count()).select_from(Contact)) == 0
        assert await db.scalar(select(func.count()).select_from(ContactNumber)) == 0


async def test_profile_delete_clears_preferred_line(make_user):
    c = await make_user("pdel")
    pid = (await c.post("/api/profiles", json=PROFILE)).json()["id"]
    cid = (await c.post("/api/contacts", json=body(preferred_profile_id=pid))).json()["id"]
    before = (await c.get("/api/contacts")).headers["etag"]
    assert (await c.delete(f"/api/profiles/{pid}")).status_code in (200, 204)
    r = await c.get("/api/contacts", headers={"If-None-Match": before})
    assert r.status_code == 200  # the change bumped the revision
    assert [(x["id"], x["preferred_profile_id"]) for x in r.json()] == [(cid, None)]


async def test_etag_is_revision_and_not_cached(make_user):
    c = await make_user("rev")
    r = await c.get("/api/contacts")
    assert r.headers["cache-control"] == "private, no-store"
    e0 = r.headers["etag"]
    cid = (await c.post("/api/contacts", json=body())).json()["id"]
    e1 = (await c.get("/api/contacts")).headers["etag"]
    assert e1 != e0
    assert (await c.get("/api/contacts", headers={"If-None-Match": e1})).status_code == 304
    # a number-only change still bumps it
    await c.put(f"/api/contacts/{cid}", json=body(numbers=[{"label": "home", "number": "999"}]))
    e2 = (await c.get("/api/contacts")).headers["etag"]
    assert e2 != e1
    await c.post("/api/contacts/bulk-delete", json={"ids": [cid]})
    assert (await c.get("/api/contacts")).headers["etag"] not in (e1, e2)
    other = await make_user("rev2")
    assert (await other.get("/api/contacts", headers={"If-None-Match": e2})).status_code == 200
