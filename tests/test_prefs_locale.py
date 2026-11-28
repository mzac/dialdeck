import sqlite3

import pytest
from sqlalchemy import create_engine

import backend.models_prefs  # noqa: F401
from backend.api import prefs
from backend.migrations.locale import m_g2_prefs_locale


@pytest.fixture(autouse=True)
def routes(app):
    paths = {getattr(r, "path", "") for r in app.routes}
    if "/api/me/prefs" not in paths:  # the integrator includes this router in main.py
        n = len(app.router.routes)
        app.include_router(prefs.router)
        added = app.router.routes[n:]
        del app.router.routes[n:]
        app.router.routes[:0] = added


async def test_defaults_then_roundtrip(admin):
    r = (await admin.get("/api/me/prefs")).json()
    assert (r["language"], r["hour_cycle"], r["week_start"]) == ("", "", -1)
    r = await admin.put("/api/me/prefs", json={"language": "en-XA", "hour_cycle": "h23", "week_start": 1})
    assert r.status_code == 200, r.text
    got = (await admin.get("/api/me/prefs")).json()
    assert (got["language"], got["hour_cycle"], got["week_start"]) == ("en-XA", "h23", 1)


async def test_ringtone_only_put_keeps_locale(admin):
    await admin.put("/api/me/prefs", json={"language": "fr", "week_start": 0})
    r = await admin.put("/api/me/prefs", json={"ringtone": "", "ring_region": "eu"})
    assert r.json()["language"] == "fr" and r.json()["week_start"] == 0


@pytest.mark.parametrize(
    "body",
    [{"language": "xx"}, {"language": "ar<script>"}, {"hour_cycle": "h11"}, {"week_start": 7}, {"week_start": -2}],
)
async def test_invalid_values_rejected(admin, body):
    assert (await admin.put("/api/me/prefs", json=body)).status_code == 422


def test_migration_adds_columns_idempotently(tmp_path):
    path = tmp_path / "old.db"
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE user_prefs (user_id INTEGER PRIMARY KEY, ringtone VARCHAR(80), ring_region VARCHAR(4))")
    c.execute("INSERT INTO user_prefs VALUES (1, '', '')")
    c.commit()
    c.close()
    eng = create_engine(f"sqlite:///{path}")
    with eng.begin() as conn:
        m_g2_prefs_locale(conn)
        m_g2_prefs_locale(conn)
    c = sqlite3.connect(path)
    assert c.execute("SELECT language, hour_cycle, week_start FROM user_prefs").fetchone() == ("", "", -1)


async def test_language_only_put_keeps_ringtone(admin):
    await admin.put("/api/me/prefs", json={"ringtone": "builtin:marimba", "ring_region": "uk"})
    r = await admin.put("/api/me/prefs", json={"language": "de"})
    assert r.json()["ringtone"] == "builtin:marimba" and r.json()["language"] == "de"
