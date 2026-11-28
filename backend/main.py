import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select

from . import config, database
from .api import auth, favorites, history, phone, profiles, push, users
from .asterisk.manager import asterisk
from .auth import hash_password
from .models import User
from .profiles import active_confs

logging.basicConfig(level=config.LOG_LEVEL, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("dialdeck")


async def ensure_admin() -> None:
    async with database.SessionLocal() as db:
        if await db.scalar(select(func.count()).select_from(User)):
            return
        default = not config.ADMIN_PASSWORD
        db.add(
            User(
                username=config.ADMIN_USERNAME,
                password_hash=hash_password(config.ADMIN_PASSWORD or "admin"),
                role="admin",
                must_change_password=default,
            )
        )
        await db.commit()
        log.info("created admin user %r%s", config.ADMIN_USERNAME, " (password: admin)" if default else "")


@asynccontextmanager
async def lifespan(app: FastAPI):
    config.secret_key()  # fail/generate early
    if database.engine is None:
        database.init_engine()
    await database.create_all()
    await ensure_admin()
    await history.close_stale()
    if config.ASTERISK_ENABLED:
        from .push import notify_incoming

        asterisk.on_incoming_offline = notify_incoming
        asterisk.on_event = history.handle_event
        async with database.SessionLocal() as db:
            await asterisk.start(await active_confs(db))
    yield
    if config.ASTERISK_ENABLED:
        await asterisk.stop()


app = FastAPI(title="DialDeck", version=config.VERSION, lifespan=lifespan, docs_url=None, redoc_url=None)
app.include_router(auth.router)
app.include_router(users.router)
app.include_router(profiles.router)
app.include_router(profiles.admin_router)
app.include_router(profiles.status_router)
app.include_router(phone.router)
app.include_router(push.router)
app.include_router(favorites.router)
app.include_router(history.router)


@app.middleware("http")
async def security_headers(request, call_next):
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "same-origin")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Permissions-Policy", "microphone=(self), camera=()")
    return resp


@app.get("/health")
async def health():
    return {"ok": True, "version": config.VERSION}


@app.get("/api/version")
async def version():
    return {"version": config.VERSION}


# ---- SPA ------------------------------------------------------------------------------
if (config.STATIC_DIR / "index.html").exists():
    app.mount("/assets", StaticFiles(directory=config.STATIC_DIR / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str):
        if path.startswith("api/"):
            return JSONResponse({"detail": "Not found"}, status_code=404)
        f = (config.STATIC_DIR / path).resolve()
        if path and f.is_file() and config.STATIC_DIR.resolve() in f.parents:
            # the service worker must never be cached, or updates never reach phones
            headers = {"Cache-Control": "no-cache"} if path in ("sw.js", "manifest.webmanifest") else None
            return FileResponse(f, headers=headers)
        return FileResponse(config.STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})
