"""M2: admin live board, privacy choices, history metadata consent, announcements."""

import pytest

from backend import database
from backend.models import CallRecord, now
from backend.models_admin import PrivacyPrefs  # noqa: F401  (registers the M2 tables before create_all)

from .conftest import PROFILE


@pytest.fixture(autouse=True)
def mounted(app):
    """Until main.py includes the M2 routers (integration step), mount them here."""
    from backend.api import adminboard, announcements, shares

    if not any(getattr(r, "path", "") == "/api/admin/board" for r in app.routes):
        for mod in (adminboard, announcements, shares):
            app.include_router(mod.router)
            app.router.routes.insert(0, app.router.routes.pop())
    yield


async def uid_of(admin, name: str) -> int:
    return next(u["id"] for u in (await admin.get("/api/users")).json() if u["username"] == name)


def row_of(board, name: str) -> dict:
    return next(u for u in board["users"] if u["username"] == name)


def _async(value):
    async def f():
        return value

    return f


async def test_board_is_admin_only(admin, make_user):
    bob = await make_user("bob")
    assert (await bob.get("/api/admin/board")).status_code == 403
    assert (await bob.get("/api/admin/announcements")).status_code == 403
    assert (await bob.post("/api/admin/announcements", json={"text": "hi"})).status_code == 403
    assert (await bob.get(f"/api/admin/users/{await uid_of(admin, 'bob')}/history-meta")).status_code == 403
    assert (await admin.get("/api/admin/board")).status_code == 200


async def test_board_has_no_numbers_or_secrets(admin, make_user, monkeypatch):
    from backend.api import adminboard

    alice = await make_user("alice")
    pid = (await alice.post("/api/profiles", json=PROFILE)).json()["id"]
    monkeypatch.setattr(adminboard, "busy_profile_ids", _async({pid}))
    resp = await admin.get("/api/admin/board")
    for secret in (PROFILE["password"], PROFILE["server_host"], PROFILE["username"]):
        assert secret not in resp.text
    row = row_of(resp.json(), "alice")
    assert set(row) == {
        "id", "username", "display_name", "role", "avatar_color", "lines_total", "lines_registered",
        "hidden", "devices_online", "on_call", "last_seen",
    }  # fmt: skip
    assert row["lines_total"] == 1 and row["on_call"] is True


async def test_hide_activity_is_honoured_server_side(admin, make_user, monkeypatch):
    from backend.api import adminboard

    alice = await make_user("alice")
    pid = (await alice.post("/api/profiles", json=PROFILE)).json()["id"]
    monkeypatch.setattr(adminboard, "busy_profile_ids", _async({pid}))
    assert (await alice.put("/api/me/privacy", json={"hide_activity": True})).json()["hide_activity"] is True
    row = row_of((await admin.get("/api/admin/board")).json(), "alice")
    assert row["hidden"] is True
    assert row["on_call"] is None and row["devices_online"] is None and row["last_seen"] is None
    await alice.put("/api/me/privacy", json={"hide_activity": False})
    assert row_of((await admin.get("/api/admin/board")).json(), "alice")["on_call"] is True


async def test_shared_line_calls_are_not_attributed(admin, make_user, monkeypatch):
    from backend.api import adminboard

    alice = await make_user("alice")
    await make_user("carol")
    pid = (await alice.post("/api/profiles", json=PROFILE)).json()["id"]
    r = await admin.post(
        "/api/shares",
        json={"profile_id": pid, "user_id": await uid_of(admin, "carol"), "admin_password": "admin-pass-1"},
    )
    assert r.status_code == 201, r.text
    monkeypatch.setattr(adminboard, "busy_profile_ids", _async({pid}))
    assert row_of((await admin.get("/api/admin/board")).json(), "alice")["on_call"] is False


async def test_privacy_defaults(make_user):
    alice = await make_user("alice")
    assert (await alice.get("/api/me/privacy")).json() == {"hide_activity": False, "admin_history_meta": False}


async def test_history_meta_needs_consent(admin, make_user):
    alice = await make_user("alice")
    pid = (await alice.post("/api/profiles", json=PROFILE)).json()["id"]
    uid = await uid_of(admin, "alice")
    async with database.SessionLocal() as db:
        t = now()
        db.add(
            CallRecord(
                owner_id=uid, profile_id=pid, uniqueid="u1", direction="out", remote_number="5551234567",
                remote_name="Secret Name", started_at=t, answered_at=t, ended_at=t, disposition="answered", note="private",
            )
        )  # fmt: skip
        await db.commit()
    assert (await admin.get(f"/api/admin/users/{uid}/history-meta")).status_code == 404
    assert (await admin.get("/api/admin/users/9999/history-meta")).status_code == 404
    await alice.put("/api/me/privacy", json={"admin_history_meta": True})
    r = await admin.get(f"/api/admin/users/{uid}/history-meta")
    assert r.status_code == 200
    assert "5551234567" not in r.text and "Secret Name" not in r.text and "private" not in r.text
    assert r.json()[0]["started_at"].endswith("+00:00")
    assert r.json()[0]["line"] == "Office" and r.json()[0]["direction"] == "out"
    await alice.put("/api/me/privacy", json={"admin_history_meta": False})
    assert (await admin.get(f"/api/admin/users/{uid}/history-meta")).status_code == 404


async def test_non_admin_cannot_read_history_meta_even_with_consent(admin, make_user):
    alice, bob = await make_user("alice"), await make_user("bob")
    await alice.put("/api/me/privacy", json={"admin_history_meta": True})
    assert (await bob.get(f"/api/admin/users/{await uid_of(admin, 'alice')}/history-meta")).status_code == 403


# ---- announcements ---------------------------------------------------------------------------------------------


async def test_announcements_lifecycle(admin, make_user):
    bob = await make_user("bob")
    assert (await bob.get("/api/announcements/active")).json() == []
    r = await admin.post("/api/admin/announcements", json={"text": "<b>Maintenance</b>\n tonight", "level": "warn"})
    assert r.status_code == 201
    aid = r.json()["id"]
    got = (await bob.get("/api/announcements/active")).json()
    assert got[0]["text"] == "<b>Maintenance</b> tonight" and got[0]["level"] == "warn"  # plain text, never HTML
    await admin.post("/api/admin/announcements", json={"text": "later", "starts_at": "2999-01-01T00:00:00Z"})
    await admin.post("/api/admin/announcements", json={"text": "gone", "ends_at": "2001-01-01T00:00:00Z"})
    assert [a["text"] for a in (await bob.get("/api/announcements/active")).json()] == ["<b>Maintenance</b> tonight"]
    assert len((await admin.get("/api/admin/announcements")).json()) == 3
    assert (await admin.put(f"/api/admin/announcements/{aid}", json={"text": "edited"})).json()["text"] == "edited"
    assert (await admin.delete(f"/api/admin/announcements/{aid}")).status_code == 204
    assert (await admin.delete(f"/api/admin/announcements/{aid}")).status_code == 404


async def test_announcement_validation(admin, make_user):
    bob = await make_user("bob")
    assert (await admin.post("/api/admin/announcements", json={"text": "x" * 201})).status_code == 422
    assert (await admin.post("/api/admin/announcements", json={"text": "   "})).status_code == 422
    assert (await admin.post("/api/admin/announcements", json={"text": "a", "level": "evil"})).status_code == 422
    bad = {"text": "a", "starts_at": "2030-01-02T00:00:00Z", "ends_at": "2030-01-01T00:00:00Z"}
    assert (await admin.post("/api/admin/announcements", json=bad)).status_code == 400
    assert (await bob.put("/api/admin/announcements/1", json={"text": "a"})).status_code == 403
    assert (await bob.delete("/api/admin/announcements/1")).status_code == 403
