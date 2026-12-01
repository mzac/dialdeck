"""M2: call-me-back notes."""

import pytest

from backend.models_admin import CallbackNote  # noqa: F401  (registers the M2 tables before create_all)


@pytest.fixture(autouse=True)
def mounted(app):
    from backend.api import notes

    if not any(getattr(r, "path", "").startswith("/api/notes") for r in app.routes):
        app.include_router(notes.router)
        app.router.routes.insert(0, app.router.routes.pop())
    yield


async def listed(client, ext: str, on: bool = True):
    r = await client.put("/api/me/directory", json={"listed": on, "display_name": ext, "extension": ext})
    assert r.status_code == 200, r.text


async def test_note_flow(make_user):
    alice, bob = await make_user("alice"), await make_user("bob")
    await listed(bob, "2002")
    r = await alice.post("/api/notes", json={"extension": "2002", "text": "Call me <back>"})
    assert r.status_code == 201, r.text
    inbox = (await bob.get("/api/notes")).json()
    assert (
        inbox["unread"] == 1 and inbox["notes"][0]["text"] == "Call me <back>" and inbox["notes"][0]["from"] == "alice"
    )
    assert inbox["notes"][0]["created_at"].endswith("+00:00")  # an offset, so the browser shows local time
    assert (await alice.get("/api/notes")).json()["notes"] == []
    nid = inbox["notes"][0]["id"]
    assert (await alice.post(f"/api/notes/{nid}/read")).status_code == 404  # not yours
    assert (await alice.delete(f"/api/notes/{nid}")).status_code == 404
    assert (await bob.post(f"/api/notes/{nid}/read")).status_code == 204
    assert (await bob.get("/api/notes")).json()["unread"] == 0
    assert (await bob.delete(f"/api/notes/{nid}")).status_code == 204


async def test_recipient_must_be_listed(make_user):
    alice, bob = await make_user("alice"), await make_user("bob")
    assert (await alice.post("/api/notes", json={"extension": "2002", "text": "hi"})).status_code == 404
    await listed(bob, "2002")
    await listed(bob, "2002", on=False)
    assert (await alice.post("/api/notes", json={"extension": "2002", "text": "hi"})).status_code == 404
    await listed(bob, "2002")
    assert (await alice.post("/api/notes", json={"extension": "2002", "text": "  "})).status_code == 422
    assert (await alice.post("/api/notes", json={"extension": "2002", "text": "x" * 281})).status_code == 422


async def test_rate_limit(make_user):
    alice, bob = await make_user("alice"), await make_user("bob")
    await listed(bob, "2002")
    for i in range(20):
        assert (await alice.post("/api/notes", json={"extension": "2002", "text": f"n{i}"})).status_code == 201
    assert (await alice.post("/api/notes", json={"extension": "2002", "text": "one more"})).status_code == 429
    await listed(alice, "2001")  # the limit is per sender
    assert (await bob.post("/api/notes", json={"extension": "2001", "text": "hi"})).status_code == 201


async def test_cannot_note_yourself_or_ambiguous(make_user):
    alice, bob, carol = await make_user("alice"), await make_user("bob"), await make_user("carol")
    await listed(alice, "2001")
    assert (await alice.post("/api/notes", json={"extension": "2001", "text": "me"})).status_code == 404
    await listed(bob, "2002")
    await listed(carol, "2002")
    assert (await alice.post("/api/notes", json={"extension": "2002", "text": "who"})).status_code == 404
