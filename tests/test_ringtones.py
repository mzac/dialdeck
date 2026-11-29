import sqlite3

import pytest

import backend.models_prefs  # noqa: F401  (registers tables before the app fixture runs create_all)
from backend import backup, config
from backend.api import prefs, ringtones

MP3 = b"ID3\x03\x00\x00\x00\x00\x00\x00" + b"\x00" * 64
OGG = b"OggS\x00\x02" + b"\x00" * 64
WAV = b"RIFF\x24\x00\x00\x00WAVEfmt " + b"\x00" * 32
M4A = b"\x00\x00\x00\x18ftypM4A " + b"\x00" * 32


@pytest.fixture(autouse=True)
def routes(app):
    paths = {getattr(r, "path", "") for r in app.routes}
    if "/api/ringtones" not in paths:  # the integrator includes these in main.py
        n = len(app.router.routes)
        app.include_router(ringtones.router)
        app.include_router(prefs.router)
        added = app.router.routes[n:]
        del app.router.routes[n:]
        app.router.routes[:0] = added  # ahead of the SPA catch-all when static/ exists


def up(c, body, ctype="audio/mpeg", label="My tone"):
    return c.post(
        "/api/ringtones",
        params={"label": label},
        content=body,
        headers={"Content-Type": ctype, "Sec-Fetch-Site": "same-origin"},
    )


async def test_upload_list_serve_delete(admin):
    r = await up(admin, MP3, label="../evil<b>.mp3")
    assert r.status_code == 201, r.text
    t = r.json()
    assert t["label"] == "evilb" and t["mime"] == "audio/mpeg" and t["size"] == len(MP3)
    assert [x["id"] for x in (await admin.get("/api/ringtones")).json()] == [t["id"]]
    f = await admin.get(f"/api/ringtones/{t['id']}/file")
    assert f.status_code == 200 and f.content == MP3
    assert f.headers["content-type"] == "audio/mpeg"
    assert f.headers["x-content-type-options"] == "nosniff"
    assert f.headers["content-disposition"] == "inline"
    assert f.headers["cache-control"] == "private, max-age=86400"
    files = list(config.DATA_DIR.glob("ringtones/*/*.mp3"))
    assert files and files[-1].stat().st_mode & 0o777 == 0o600
    assert (await admin.delete(f"/api/ringtones/{t['id']}")).status_code == 204
    assert (await admin.get(f"/api/ringtones/{t['id']}/file")).status_code == 404
    assert (await admin.get("/api/ringtones")).json() == []
    assert not files[-1].exists()


@pytest.mark.parametrize(
    "body,ctype",
    [
        (OGG, "audio/ogg"),
        (WAV, "audio/wav"),
        (M4A, "audio/mp4"),
        (M4A, "audio/x-m4a"),
        (b"\xff\xfb\x90\x00" * 8, "audio/mpeg"),
    ],
)
async def test_accepts_types(admin, body, ctype):
    assert (await up(admin, body, ctype)).status_code == 201
    for t in (await admin.get("/api/ringtones")).json():
        await admin.delete(f"/api/ringtones/{t['id']}")


async def test_magic_must_match(admin):
    assert (await up(admin, b"<html>not audio at all</html>")).status_code == 400
    assert (await up(admin, OGG, "audio/mpeg")).status_code == 400  # real Ogg declared as MP3
    assert (await up(admin, MP3, "audio/wav")).status_code == 400
    assert (await up(admin, b"")).status_code == 400
    assert (await up(admin, MP3, "text/html")).status_code == 415
    assert (await admin.get("/api/ringtones")).json() == []


async def test_size_limit(admin):
    assert (await up(admin, MP3 + b"\x00" * (2 * 1024 * 1024))).status_code == 413
    assert (await up(admin, MP3 + b"\x00" * (2 * 1024 * 1024 - len(MP3)))).status_code == 201


async def test_count_limit(admin):
    for _ in range(5):
        assert (await up(admin, MP3)).status_code == 201
    assert (await up(admin, MP3)).status_code == 409


async def test_other_users_get_404(admin, make_user):
    bob = await make_user("bob")
    t = (await up(admin, MP3)).json()
    assert (await bob.get(f"/api/ringtones/{t['id']}/file")).status_code == 404
    assert (await bob.delete(f"/api/ringtones/{t['id']}")).status_code == 404
    assert (await bob.get("/api/ringtones")).json() == []
    r = await bob.put("/api/me/prefs", json={"ringtone": f"custom:{t['id']}", "ring_region": ""})
    assert r.status_code == 422
    assert (await admin.get(f"/api/ringtones/{t['id']}/file")).status_code == 200


async def test_requires_login(app):
    from httpx import ASGITransport, AsyncClient

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        assert (await c.get("/api/ringtones")).status_code == 401
        assert (await c.get("/api/me/prefs")).status_code == 401


async def test_prefs_persist_and_validate(admin):
    assert (await admin.get("/api/me/prefs")).json().items() >= {"ringtone": "", "ring_region": ""}.items()
    r = await admin.put("/api/me/prefs", json={"ringtone": "builtin:marimba", "ring_region": "uk"})
    assert r.status_code == 200
    assert (await admin.get("/api/me/prefs")).json().items() >= {
        "ringtone": "builtin:marimba",
        "ring_region": "uk",
    }.items()
    for bad in ("builtin:nope", "marimba", "custom:999", "custom:x", "builtin:../x", "custom:1;"):
        assert (await admin.put("/api/me/prefs", json={"ringtone": bad, "ring_region": ""})).status_code == 422, bad
    assert (await admin.put("/api/me/prefs", json={"ringtone": "", "ring_region": "xx"})).status_code == 422
    t = (await up(admin, MP3)).json()
    r = await admin.put("/api/me/prefs", json={"ringtone": f"custom:{t['id']}", "ring_region": "uk"})
    assert r.status_code == 200
    await admin.delete(f"/api/ringtones/{t['id']}")  # deleting the chosen tone resets the choice
    assert (await admin.get("/api/me/prefs")).json()["ringtone"] == ""


async def test_sweep_orphans(admin):
    ghost = config.DATA_DIR / "ringtones" / "99999"
    ghost.mkdir(parents=True)
    (ghost / "a.mp3").write_bytes(MP3)
    await up(admin, MP3)
    assert await ringtones.sweep_orphans() >= 1
    assert not ghost.exists()
    assert len(list(config.DATA_DIR.glob("ringtones/*/*.mp3"))) >= 1


def test_backup_includes_ringtones(tmp_path, monkeypatch):
    data = tmp_path / "data"
    (data / "ringtones" / "7").mkdir(parents=True)
    monkeypatch.setattr(config, "DATA_DIR", data)
    name = "a" * 32 + ".mp3"
    (data / "ringtones" / "7" / name).write_bytes(MP3)
    (data / "ringtones" / "7" / "stray.txt").write_text("ignored")
    con = sqlite3.connect(data / "dialdeck.db")
    con.execute("CREATE TABLE users (id INTEGER PRIMARY KEY)")
    con.commit()
    con.close()
    archive = tmp_path / "b.tar.gz"
    assert backup.create_backup(archive)["ringtones"] == [f"ringtones/7/{name}"]
    (data / "ringtones" / "7" / name).write_bytes(b"changed")
    (data / "ringtones" / "7" / "other.mp3").write_bytes(b"x")
    backup.restore_backup(archive)
    assert (data / "ringtones" / "7" / name).read_bytes() == MP3
    assert not (data / "ringtones" / "7" / "other.mp3").exists()
    assert not [p for p in data.iterdir() if p.name.startswith(".restore")]


async def test_parallel_uploads_respect_cap(admin):
    import asyncio

    rs = await asyncio.gather(*[up(admin, MP3) for _ in range(9)])
    assert sorted(r.status_code for r in rs).count(201) == 5
    assert len((await admin.get("/api/ringtones")).json()) == 5


async def test_delete_user_removes_ringtone_dir(admin, make_user):
    bob = await make_user("bob")
    assert (await up(bob, MP3)).status_code == 201
    uid = next(u["id"] for u in (await admin.get("/api/users")).json() if u["username"] == "bob")
    assert ringtones.user_dir(uid).is_dir()
    assert (await admin.delete(f"/api/users/{uid}")).status_code == 204
    assert not ringtones.user_dir(uid).exists()
