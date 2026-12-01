"""POST /api/profiles/{id}/default: the server-side default line (owner only, exactly one per owner)."""

from .conftest import PROFILE
from .test_shares import mounted, setup  # noqa: F401  (mounted: autouse fixture that mounts the shares router)


async def defaults(client):
    return {p["id"]: p["is_default"] for p in (await client.get("/api/profiles")).json()}


async def test_set_default_moves_the_single_flag(make_user):
    alice = await make_user("alice")
    a = (await alice.post("/api/profiles", json=PROFILE)).json()["id"]
    b = (await alice.post("/api/profiles", json={**PROFILE, "label": "Second", "username": "1002"})).json()["id"]
    assert await defaults(alice) == {a: True, b: False}
    r = await alice.post(f"/api/profiles/{b}/default")
    assert r.status_code == 200 and r.json() == {"id": b, "is_default": True}
    assert await defaults(alice) == {a: False, b: True}
    assert (await alice.post(f"/api/profiles/{b}/default")).status_code == 200  # idempotent
    assert await defaults(alice) == {a: False, b: True}


async def test_other_users_lines_are_404_and_untouched(make_user):
    alice, bob = await make_user("alice"), await make_user("bob")
    a = (await alice.post("/api/profiles", json=PROFILE)).json()["id"]
    b = (await bob.post("/api/profiles", json={**PROFILE, "label": "Bob", "username": "2001"})).json()["id"]
    assert (await bob.post(f"/api/profiles/{a}/default")).status_code == 404
    assert (await bob.post("/api/profiles/99999/default")).status_code == 404
    assert (await defaults(alice))[a] is True and (await defaults(bob))[b] is True


async def test_member_of_a_shared_line_cannot_make_it_their_default(admin, make_user):
    alice, carol, bob, pid = await setup(admin, make_user)
    own = (await carol.post("/api/profiles", json={**PROFILE, "label": "Mine", "username": "3001"})).json()["id"]
    assert (await carol.post(f"/api/profiles/{pid}/default")).status_code == 404
    assert (await defaults(carol))[own] is True
    # the owner's own default is not affected by the member's attempt or by the member's own default
    assert (await defaults(alice))[pid] is True
