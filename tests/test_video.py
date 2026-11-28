"""Per-profile video opt-in: settings API, /webrtc flag, owner isolation, render wiring."""

from backend import database
from backend.profiles import active_confs

PROFILE = {
    "label": "Work",
    "server_host": "pbx.example.com",
    "username": "1001",
    "password": "pw-1001",
}


async def test_video_flag_roundtrip_and_webrtc(make_user):
    alice = await make_user("alice")
    pid = (await alice.post("/api/profiles", json=PROFILE)).json()["id"]
    assert (await alice.get(f"/api/profiles/{pid}/settings")).json()["video"] is False
    assert (await alice.get(f"/api/profiles/{pid}/webrtc")).json()["video"] is False
    r = await alice.put(f"/api/profiles/{pid}/settings", json={"video": True})
    assert r.status_code == 200 and r.json()["video"] is True
    assert (await alice.get(f"/api/profiles/{pid}/webrtc")).json()["video"] is True
    async with database.SessionLocal() as db:
        confs = await active_confs(db)
    assert [c.video for c in confs if c.id == pid] == [True]
    # a client that doesn't send the field leaves it alone
    r = await alice.put(f"/api/profiles/{pid}/settings", json={"voicemail_number": "*97"})
    assert r.json()["video"] is True
    r = await alice.put(f"/api/profiles/{pid}/settings", json={"video": False})
    assert r.json()["video"] is False


async def test_video_flag_is_owner_only(make_user):
    alice = await make_user("alice")
    bob = await make_user("bob")
    pid = (await alice.post("/api/profiles", json=PROFILE)).json()["id"]
    assert (await bob.put(f"/api/profiles/{pid}/settings", json={"video": True})).status_code == 404
    assert (await alice.get(f"/api/profiles/{pid}/settings")).json()["video"] is False
