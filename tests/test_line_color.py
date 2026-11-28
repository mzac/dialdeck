"""Per-line colour: distinct auto defaults, validated palette, owner isolation."""

from backend.schemas import PROFILE_COLORS

PROFILE = {"label": "Work", "server_host": "pbx.example.com", "username": "1001", "password": "pw-1001"}


async def test_auto_colours_are_distinct_and_choice_sticks(make_user):
    alice = await make_user("alice")
    a = (await alice.post("/api/profiles", json=PROFILE)).json()
    b = (await alice.post("/api/profiles", json={**PROFILE, "label": "Home", "username": "1002"})).json()
    assert a["color"] in PROFILE_COLORS and b["color"] in PROFILE_COLORS and a["color"] != b["color"]
    r = await alice.put(f"/api/profiles/{b['id']}/settings", json={"color": PROFILE_COLORS[5]})
    assert r.status_code == 200 and r.json()["color"] == PROFILE_COLORS[5]
    listed = {p["id"]: p["color"] for p in (await alice.get("/api/profiles")).json()}
    assert listed[b["id"]] == PROFILE_COLORS[5] and listed[a["id"]] != PROFILE_COLORS[5]
    # a client that does not send the field keeps it
    await alice.put(f"/api/profiles/{b['id']}/settings", json={"voicemail_number": "*97"})
    assert (await alice.get(f"/api/profiles/{b['id']}")).json()["color"] == PROFILE_COLORS[5]


async def test_colour_must_be_in_palette_and_owner_only(make_user):
    alice = await make_user("alice")
    bob = await make_user("bob")
    pid = (await alice.post("/api/profiles", json=PROFILE)).json()["id"]
    assert (await alice.put(f"/api/profiles/{pid}/settings", json={"color": "#123456"})).status_code == 422
    assert (await alice.put(f"/api/profiles/{pid}/settings", json={"color": "red;}"})).status_code == 422
    assert (await bob.put(f"/api/profiles/{pid}/settings", json={"color": PROFILE_COLORS[1]})).status_code == 404
