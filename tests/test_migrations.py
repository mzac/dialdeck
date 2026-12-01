import sqlite3

from sqlalchemy.ext.asyncio import create_async_engine

from backend import database, migrations


def _version(path):
    c = sqlite3.connect(path)
    try:
        return c.execute("SELECT version FROM schema_version WHERE id = 1").fetchone()[0]
    finally:
        c.close()


def _cols(path, table):
    c = sqlite3.connect(path)
    try:
        return [r[1] for r in c.execute(f"PRAGMA table_info({table})")]
    finally:
        c.close()


async def _run(path):
    database.init_engine(f"sqlite+aiosqlite:///{path}")
    try:
        await database.create_all()
    finally:
        await database.engine.dispose()


async def test_fresh_db_is_stamped_without_running_migrations(tmp_path, monkeypatch):
    ran = []
    monkeypatch.setattr(migrations, "MIGRATIONS", [*migrations.MIGRATIONS, lambda conn: ran.append(1)])
    path = tmp_path / "fresh.db"
    await _run(path)
    assert _version(path) == len(migrations.MIGRATIONS)
    assert not ran
    assert not list(tmp_path.glob("*.bak-v*"))


def _m2_test(conn):
    migrations.add_column(conn, "users", "nickname", "nickname VARCHAR(32) NOT NULL DEFAULT 'none'")


async def test_old_db_is_upgraded_backed_up_and_idempotent(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, username VARCHAR(64) NOT NULL)")
    c.execute("INSERT INTO users (id, username) VALUES (1, 'alice')")
    c.commit()
    c.close()
    monkeypatch.setattr(migrations, "MIGRATIONS", [*migrations.MIGRATIONS, _m2_test])

    await _run(path)
    assert "nickname" in _cols(path, "users")
    c = sqlite3.connect(path)
    assert c.execute("SELECT username, nickname FROM users").fetchall() == [("alice", "none")]
    c.close()
    assert _version(path) == len(migrations.MIGRATIONS)
    bak = tmp_path / "old.db.bak-v0"
    assert bak.exists() and "nickname" not in _cols(bak, "users")
    assert (bak.stat().st_mode & 0o777) == 0o600

    bak.unlink()
    await _run(path)  # second run: no-op, no new backup
    assert _version(path) == len(migrations.MIGRATIONS)
    assert not bak.exists()


async def test_add_column_is_safe_when_column_or_table_missing(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'x.db'}")
    async with engine.begin() as conn:
        await conn.exec_driver_sql("CREATE TABLE t (id INTEGER, a TEXT)")
        for _ in range(2):
            await conn.run_sync(lambda c: migrations.add_column(c, "t", "a", "a TEXT"))
            await conn.run_sync(lambda c: migrations.add_column(c, "missing", "a", "a TEXT"))
        await conn.run_sync(lambda c: migrations.add_column(c, "t", "b", "b TEXT"))
    await engine.dispose()


def test_backup_never_overwrites_the_first_copy(tmp_path):
    path = tmp_path / "x.db"
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE t (a)")
    c.commit()
    c.close()
    first = migrations._backup(path, 3)
    assert "t" in str(_cols(first, "t")) or _cols(first, "t") == ["a"]
    c = sqlite3.connect(path)
    c.execute("ALTER TABLE t ADD COLUMN b")
    c.commit()
    c.close()
    migrations._backup(path, 3)
    assert _cols(first, "t") == ["a"]


def test_old_migration_backups_are_pruned(tmp_path):
    db = tmp_path / "x.db"
    for v in (0, 1, 2, 9, 10):
        (tmp_path / f"x.db.bak-v{v}").write_text("b")
    (tmp_path / "x.db.bak-vfoo").write_text("keep: not a backup we manage")
    migrations._prune_backups(db)
    assert sorted(p.name for p in tmp_path.glob("x.db.bak-v*")) == ["x.db.bak-v10", "x.db.bak-v9", "x.db.bak-vfoo"]


async def test_connections_overwrite_deleted_data(app):
    from backend import database

    async with database.engine.connect() as conn:
        assert (await conn.exec_driver_sql("PRAGMA secure_delete")).scalar() == 1


def test_tighten_fixes_modes_and_prunes(tmp_path):
    import os

    from backend.migrations import _tighten

    db = tmp_path / "dialdeck.db"
    db.write_bytes(b"x")
    os.chmod(db, 0o644)
    for v in range(5):
        b = tmp_path / f"dialdeck.db.bak-v{v}"
        b.write_bytes(b"x")
        os.chmod(b, 0o644)
    _tighten(db)
    assert db.stat().st_mode & 0o777 == 0o600
    left = sorted(p.name for p in tmp_path.glob("dialdeck.db.bak-v*"))
    assert left == ["dialdeck.db.bak-v3", "dialdeck.db.bak-v4"]
    assert all(p.stat().st_mode & 0o777 == 0o600 for p in tmp_path.glob("dialdeck.db.bak-v*"))


async def test_upgrade_from_a_pre_91_database_then_sign_in(tmp_path):
    """#91 added user_sessions.remembered: a database stamped one version earlier must upgrade and accept a sign-in."""
    from backend.main import app, lifespan

    from .conftest import _client

    path = tmp_path / "pre91.db"
    await _run(path)
    c = sqlite3.connect(path)
    c.execute("ALTER TABLE user_sessions DROP COLUMN remembered")
    c.execute("ALTER TABLE user_sessions DROP COLUMN method")
    c.execute("UPDATE schema_version SET version = ?", (len(migrations.MIGRATIONS) - 2,))
    c.commit()
    assert "remembered" not in _cols(path, "user_sessions")
    c.close()
    assert migrations.MIGRATIONS[-2].__name__ == "m_s91_session_remembered"
    assert migrations.MIGRATIONS[-1].__name__ == "m_s1f_session_method"

    database.init_engine(f"sqlite+aiosqlite:///{path}")
    async with lifespan(app):
        client = await _client(app)
        r = await client.post("/api/auth/login", json={"username": "admin", "password": "admin", "remember": True})
        assert r.status_code == 200, r.text
    await database.engine.dispose()
    assert {"remembered", "method"} <= set(_cols(path, "user_sessions"))
    assert _version(path) == len(migrations.MIGRATIONS)
