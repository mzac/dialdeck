"""K1: pinned filter, tag filter and bulk ops as the Recents page uses them."""

from .test_history import make_profile
from .test_history_meta import call


async def test_pinned_filter_and_isolation(admin, make_user):
    pid = await make_profile(admin)
    a = await call(admin, pid, "k1")
    b = await call(admin, pid, "k2", number="+1 555 0101")
    r = await admin.patch(f"/api/history/{a['id']}", json={"pinned": True, "tags": ["work"], "follow_up": True})
    assert r.status_code == 200
    assert [x["id"] for x in (await admin.get("/api/history?pinned=true")).json()] == [a["id"]]
    assert [x["id"] for x in (await admin.get("/api/history?pinned=false")).json()] == [b["id"]]
    assert [x["id"] for x in (await admin.get("/api/history?tag=work&follow_up=true")).json()] == [a["id"]]
    bob = await make_user("bob")
    assert (await bob.get("/api/history?pinned=true")).json() == []
    assert (await bob.patch(f"/api/history/{a['id']}", json={"pinned": False})).status_code == 404
    res = (await bob.post("/api/history/bulk", json={"ids": [a["id"]], "action": "delete"})).json()
    assert res["count"] == 0
    assert len((await admin.get("/api/history")).json()) == 2


async def test_bulk_tag_then_delete(admin):
    pid = await make_profile(admin)
    ids = [(await call(admin, pid, f"k{i}", number=f"+1 555 02{i}"))["id"] for i in range(3)]
    res = await admin.post("/api/history/bulk", json={"ids": ids[:2], "action": "tag", "tag": "Work"})
    assert res.json()["count"] == 2
    assert len((await admin.get("/api/history?tag=work")).json()) == 2
    assert (await admin.post("/api/history/bulk", json={"ids": ids, "action": "delete"})).json()["count"] == 3
    assert (await admin.get("/api/history")).json() == []


async def test_bulk_tag_skips_rows_at_cap(admin):
    pid = await make_profile(admin)
    full = (await call(admin, pid, "kf", number="+1 555 0301"))["id"]
    other = (await call(admin, pid, "ko", number="+1 555 0302"))["id"]
    await admin.patch(f"/api/history/{full}", json={"tags": ["a", "b", "c", "d", "e"]})
    res = await admin.post("/api/history/bulk", json={"ids": [full, other], "action": "tag", "tag": "new"})
    assert res.status_code == 200
    assert res.json()["count"] == 2 and res.json()["skipped"] == 1
    tags = {x["id"]: x["tags"] for x in (await admin.get("/api/history")).json()}
    assert tags[other] == ["new"] and "new" not in tags[full]
    # already carrying the tag is not a skip
    res = await admin.post("/api/history/bulk", json={"ids": [other], "action": "tag", "tag": "NEW"})
    assert res.json()["skipped"] == 0
