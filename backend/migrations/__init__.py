"""Tiny schema migration runner (no Alembic).

`Base.metadata.create_all()` creates missing tables but never adds a column to an existing one, so a model that gains
a column breaks upgraded installs. This module closes that gap.

How it works
- `MIGRATIONS` is an ordered list of sync functions `fn(conn: sqlalchemy.engine.Connection)`. Migration N is
  `MIGRATIONS[N-1]`; the schema version is just the list length. NEVER reorder or delete entries, only append.
- A one-row `schema_version` table records the last applied number.
- Fresh database (no `users` table): `create_all()` builds the final schema and the DB is stamped at the latest
  version without running anything.
- Existing database: missing tables are created, then every migration above the stored version runs in order (an
  unversioned DB counts as version 0). Before that, the DB file is copied to `dialdeck.db.bak-v<stored version>`
  with SQLite's online backup API.
- `database.create_all()` (called from the lifespan at startup) runs all of this.

How to add a migration (e.g. you added `SipProfile.foo`)
1. Add the column to the model as usual (fresh installs get it from create_all).
2. Append a function to `MIGRATIONS` that upgrades older DBs, and make it idempotent:

       def _m2_profile_foo(conn):
           add_column(conn, "sip_profiles", "foo", "foo VARCHAR(64) NOT NULL DEFAULT ''")

   Use `add_column` (checks PRAGMA table_info first). Give NOT NULL columns a DEFAULT: SQLite requires one.
3. Add a test in tests/test_migrations.py if the change is more than a plain column.
"""

import asyncio
import logging
import os
import sqlite3
from collections.abc import Callable
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncEngine

log = logging.getLogger("dialdeck.migrations")


def columns(conn: Connection, table: str) -> set[str]:
    return {row[1] for row in conn.exec_driver_sql(f"PRAGMA table_info({table})")}


def add_column(conn: Connection, table: str, column: str, ddl: str) -> None:
    """ALTER TABLE ADD COLUMN unless it is already there (or the table does not exist)."""
    cols = columns(conn, table)
    if cols and column not in cols:
        conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {ddl}")


def _m1_baseline(conn: Connection) -> None:
    """Schema as shipped before versioning existed. Nothing to change."""


from .settings import m_a1_app_settings  # noqa: E402
from .video import m_a2_profile_video  # noqa: E402
from .color import m_f3_profile_color  # noqa: E402
from .locale import m_g2_prefs_locale  # noqa: E402
from .srv import m_h1_profile_port_explicit  # noqa: E402
from .alertinfo import m_i3_profile_alert  # noqa: E402
from .history_meta import m_j3_history_meta  # noqa: E402
from .p1 import m_p1_user_display_name  # noqa: E402
from .s1f import m_s1f_session_method  # noqa: E402
from .s91 import m_s91_session_remembered  # noqa: E402

MIGRATIONS: list[Callable[[Connection], None]] = [
    _m1_baseline,
    m_a1_app_settings,
    m_a2_profile_video,
    m_f3_profile_color,
    m_g2_prefs_locale,
    m_h1_profile_port_explicit,
    m_i3_profile_alert,
    m_j3_history_meta,
    m_p1_user_display_name,
    m_s91_session_remembered,
    m_s1f_session_method,
]

_VERSION_DDL = (
    "CREATE TABLE IF NOT EXISTS schema_version (id INTEGER PRIMARY KEY CHECK (id = 1), version INTEGER NOT NULL)"
)
_STAMP = "INSERT INTO schema_version (id, version) VALUES (1, :v) ON CONFLICT(id) DO UPDATE SET version = :v"


def latest() -> int:
    return len(MIGRATIONS)


KEEP_BACKUPS = 2  # pre-migration copies hold every user's data (incl. deleted users); don't keep them forever


def _prune_backups(db_file: Path, keep: int = KEEP_BACKUPS) -> None:
    """Delete all but the newest `keep` `<db>.bak-v<N>` files (highest N = newest)."""
    found: list[tuple[int, Path]] = []
    for f in db_file.parent.glob(f"{db_file.name}.bak-v*"):
        tail = f.name.rsplit(".bak-v", 1)[1]
        if tail.isdigit():
            found.append((int(tail), f))
    for _, f in sorted(found)[:-keep] if keep else sorted(found):
        f.unlink(missing_ok=True)


def _tighten(db_file: Path) -> None:
    """Existing installs predate the entrypoint's umask 077: make the DB, its journals and backups owner-only, and
    prune old pre-migration copies, at every start (not only when a migration runs)."""
    for f in [db_file, *db_file.parent.glob(f"{db_file.name}-*"), *db_file.parent.glob(f"{db_file.name}.bak-v*")]:
        try:
            if f.is_file() and f.stat().st_mode & 0o077:
                f.chmod(0o600)
        except OSError:
            pass
    _prune_backups(db_file)


def _backup(db_file: Path, version: int) -> Path:
    dest = db_file.with_name(f"{db_file.name}.bak-v{version}")
    if dest.exists():  # keep the first (pre-migration) copy; a later retry must not replace it with a half-migrated one
        return dest
    os.close(os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
    src = sqlite3.connect(db_file)
    dst = sqlite3.connect(dest)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    _prune_backups(db_file)
    return dest


def _state(conn: Connection) -> tuple[bool, int]:
    """(is_fresh, stored_version) before anything is created."""
    tables = {r[0] for r in conn.exec_driver_sql("SELECT name FROM sqlite_master WHERE type='table'")}
    fresh = "users" not in tables
    version = 0
    if "schema_version" in tables:
        version = conn.exec_driver_sql("SELECT version FROM schema_version WHERE id = 1").scalar() or 0
    return fresh, version


async def migrate(engine: AsyncEngine, create_all: Callable[[Connection], None]) -> None:
    """Create/upgrade the schema. `create_all` is Base.metadata.create_all (sync, takes a Connection)."""
    async with engine.connect() as conn:
        fresh, version = await conn.run_sync(_state)
    target = latest()
    db_path = engine.url.database
    if db_path and db_path != ":memory:" and Path(db_path).exists():
        await asyncio.to_thread(_tighten, Path(db_path))
    if not fresh and version < target:
        db = engine.url.database
        if db and db != ":memory:" and Path(db).exists():
            dest = await asyncio.to_thread(_backup, Path(db), version)
            log.info("database backed up to %s before migrating v%d -> v%d", dest, version, target)
    async with engine.begin() as conn:
        await conn.run_sync(create_all)
        await conn.exec_driver_sql(_VERSION_DDL)
        if fresh:
            await conn.execute(text(_STAMP), {"v": target})
            return
        for n in range(version + 1, target + 1):
            log.info("applying database migration %d (%s)", n, MIGRATIONS[n - 1].__name__)
            await conn.run_sync(MIGRATIONS[n - 1])
            await conn.execute(text(_STAMP), {"v": n})
