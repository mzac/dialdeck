from collections.abc import AsyncIterator

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from . import config


class Base(DeclarativeBase):
    pass


engine = None
SessionLocal: async_sessionmaker[AsyncSession] | None = None


def init_engine(url: str | None = None) -> None:
    global engine, SessionLocal
    if url is None:
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        url = f"sqlite+aiosqlite:///{config.DATA_DIR / 'dialdeck.db'}"
    engine = create_async_engine(url)

    @event.listens_for(engine.sync_engine, "connect")
    def _sqlite_fk_on(dbapi_conn, _record):
        # SQLite ignores FOREIGN KEY / ON DELETE CASCADE unless this is set on every connection.
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        # Overwrite deleted content with zeros instead of leaving it in free pages (deleted users' data, old secrets).
        cur.execute("PRAGMA secure_delete=ON")
        cur.close()

    SessionLocal = async_sessionmaker(engine, expire_on_commit=False)


async def create_all() -> None:
    from . import models  # noqa: F401  (register tables)

    from .migrations import migrate

    await migrate(engine, Base.metadata.create_all)  # create_all + schema upgrades + version stamp


async def get_db() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session
