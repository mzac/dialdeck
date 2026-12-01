import asyncio
import logging
import re
import secrets
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select, text

from . import (
    backup,
    config,
    database,
    models_carddav,
    models_contacts,
    models_contactflags,
    models_directory,
    models_features,
    models_paging,
    models_reminders,
    models_speeddial,
    models_uiprefs,
    models_passkeys,
    models_admin,
    models_modes,
    models_screening,
    models_ops,
    models_provision,
    models_policy,
    models_prefs,
    models_settings,
    sso,
)  # noqa: F401  (register tables)
from .api import (
    admin,
    auth,
    carddav as carddav_api,
    contactflags,
    paging,
    reminders,
    speeddial,
    directory,
    ldap as ldap_api,
    devices,
    dialrules,
    contacts,
    favorites,
    features,
    history,
    phone,
    policy,
    prefs,
    profiles,
    provision,
    push,
    ringtones,
    screening,
    settings,
    system,
    users,
    voicemail,
)
from . import carddav, historyjobs, ldapdir, support, updatecheck
from . import settings as app_settings
from . import logbuffer
from .api import logs as logs_api
from .api import about as about_api
from .api import account as account_api
from .api import shares as shares_api
from .api import passkeys as passkeys_api
from .api import adminboard, announcements, notes as notes_api, templates as templates_api
from .api import applock as applock_api, policy_user
from . import modes as modes_mod
from .asterisk import ami
from .asterisk.manager import asterisk
from . import sipsrv
from .auth import hash_password
from .csrf import CsrfMiddleware
from .models import User
from . import profiles as profiles_mod
from .profiles import active_confs, sipsrv_refresh_loop

if "OUTBOUND_ALLOWED_HOSTS" not in app_settings.SPECS:  # once per process (tests import main repeatedly)
    app_settings.register(carddav.GROUP, carddav.settings_specs())
    app_settings.register(ldapdir.GROUP, ldapdir.SETTINGS)
    app_settings.register(support.GROUP, support.SETTINGS)
    app_settings.register(updatecheck.GROUP, updatecheck.SETTINGS)

logging.basicConfig(level=config.LOG_LEVEL, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logbuffer.install()
log = logging.getLogger("dialdeck")


async def ensure_admin() -> None:
    async with database.SessionLocal() as db:
        if await db.scalar(select(func.count()).select_from(User)):
            return
        generated = not config.ADMIN_PASSWORD
        password = config.ADMIN_PASSWORD or secrets.token_urlsafe(12)  # 16 characters, random per install
        db.add(
            User(
                username=config.ADMIN_USERNAME,
                password_hash=hash_password(password),
                role="admin",
                must_change_password=generated,
            )
        )
        await db.commit()
        if generated:
            # The only place this password ever appears. It is not stored in clear and must be changed at first login.
            bar = "=" * 60
            log.warning(
                "\n%s\n  FIRST RUN: sign in as %r with the one-time password\n\n      %s\n\n"
                "  You will be asked to change it. It is shown only once; to set your own next time use ADMIN_PASSWORD.\n%s",
                bar,
                config.ADMIN_USERNAME,
                password,
                bar,
            )
        else:
            log.info("created admin user %r (password from ADMIN_PASSWORD)", config.ADMIN_USERNAME)


async def handle_event(ev: dict[str, str]) -> None:
    """Every AMI UserEvent: call history first, then clearing/replacing the push notification."""
    from .push import handle_event as push_event

    # Push delivery is slow (network) and independent of history: run it on its own, in event order of arrival.
    task = asyncio.create_task(_push_event(push_event, ev))
    _push_tasks.add(task)
    task.add_done_callback(_push_tasks.discard)
    try:
        await history.handle_event(ev)
    except Exception:  # noqa: BLE001
        log.exception("history event handler failed")


_push_tasks: set = set()


async def _push_event(fn, ev) -> None:
    try:
        await fn(ev)
    except Exception:  # noqa: BLE001
        log.exception("push event handler failed")


async def _guest_sweep_loop() -> None:
    """M3: disable expired guests (and finish their clean-up) even when they make no requests."""
    while True:
        await asyncio.sleep(60)
        try:
            async with database.SessionLocal() as db:
                await modes_mod.sweep_expired_guests(db)
        except Exception:  # noqa: BLE001  (keep the loop alive; the next minute retries)
            log.exception("guest sweep failed")


@asynccontextmanager
async def lifespan(app: FastAPI):
    config.secret_key()  # fail/generate early
    if database.engine is None:
        database.init_engine()
    await database.create_all()
    async with database.SessionLocal() as db:
        await app_settings.load(db)
    sso.validate_startup()  # after the settings load: GUI-set header-auth/OIDC values get the checks too
    await ringtones.sweep_orphans()
    if not backup.acquire_app_lock():
        log.warning("another DialDeck holds the data-directory lock: two instances on one /data corrupt it")
    await ensure_admin()
    await history.close_stale()
    historyjobs.start()
    if config.ASTERISK_ENABLED:
        from .push import notify_incoming

        asterisk.on_incoming_offline = notify_incoming
        asterisk.on_event = handle_event
        async with database.SessionLocal() as db:
            confs = await active_confs(db)
            sipsrv.applied = {c.id: c.srv for c in confs}
            profiles_mod.applied_nets.update({c.id: c.upstream_nets for c in confs})
            await asterisk.start(confs)
    sync_task = asyncio.create_task(carddav.sync_loop())
    reminder_task = asyncio.create_task(reminders.reminder_loop())
    srv_task = asyncio.create_task(sipsrv_refresh_loop()) if config.ASTERISK_ENABLED else None
    guest_task = asyncio.create_task(_guest_sweep_loop())
    yield
    for t in (sync_task, reminder_task, srv_task, guest_task):
        if t:
            t.cancel()
            try:
                await t
            except asyncio.CancelledError:
                pass
    await historyjobs.stop()
    if config.ASTERISK_ENABLED:
        await asterisk.stop()
    backup.release_app_lock()


sso.install_peer_capture()
app = FastAPI(title="DialDeck", version=config.VERSION, lifespan=lifespan, docs_url=None, redoc_url=None)
app.add_middleware(CsrfMiddleware)
app.include_router(auth.router)
app.include_router(passkeys_api.router)
app.include_router(admin.router)
app.include_router(admin.users_router)
app.include_router(users.router)
app.include_router(profiles.router)
app.include_router(profiles.admin_router)
app.include_router(profiles.status_router)
app.include_router(phone.router)
app.include_router(push.router)
app.include_router(devices.router)
app.include_router(favorites.router)
app.include_router(contacts.router)
app.include_router(history.router)
app.include_router(history.prefs_router)
app.include_router(features.router)
app.include_router(dialrules.router)
app.include_router(dialrules.admin_router)
app.include_router(voicemail.router)
app.include_router(system.router)
app.include_router(settings.router)
app.include_router(settings.client_router)
app.include_router(policy.router)
app.include_router(prefs.router)
app.include_router(ringtones.router)
app.include_router(screening.router)
app.include_router(provision.router)
app.include_router(carddav_api.router)
app.include_router(ldap_api.router)
app.include_router(directory.router)
app.include_router(logs_api.router)
app.include_router(speeddial.router)
app.include_router(reminders.router)
app.include_router(contactflags.router)
app.include_router(paging.router)
app.include_router(about_api.router)
app.include_router(account_api.router)
app.include_router(shares_api.router)
app.include_router(adminboard.router)
app.include_router(announcements.router)
app.include_router(templates_api.router)
app.include_router(notes_api.router)
app.include_router(policy_user.router)
app.include_router(applock_api.router)


# Only the microphone and camera are used (plus PiP, fullscreen, wake lock and autoplay, which stay at their defaults).
PERMISSIONS_POLICY = ", ".join(
    ["microphone=(self)", "camera=(self)", "hid=(self)"]  # hid: WebHID headset buttons (K3)
    + [f"{f}=()" for f in ("geolocation", "display-capture", "usb", "payment", "serial", "bluetooth", "midi")]
    + [f"{f}=()" for f in ("accelerometer", "gyroscope", "magnetometer", "idle-detection", "browsing-topics")]
)

CSP = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self'",
        # 'unsafe-inline': MiniCallWindow injects <style> elements into the PiP window (React style={} needs no allowance)
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data:",
        "connect-src 'self'",  # same-origin ws/wss: the explicit origin is added per request, see below
        "media-src 'self' blob:",
        "worker-src 'self'",
        "manifest-src 'self'",
        "frame-ancestors 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "object-src 'none'",
    ]
)


_HOST_RE = re.compile(r"^[A-Za-z0-9.\-]+(:\d{1,5})?$|^\[[0-9A-Fa-f:.]+\](:\d{1,5})?$")


def csp_for(request) -> str:
    """CSP3 says 'self' covers same-origin ws/wss, but older browsers (and some Safari/Firefox versions) don't
    implement that, so name this request's own WebSocket origin explicitly instead of allowing any ws:/wss:."""
    host = request.headers.get("host", "")
    if not _HOST_RE.match(host):
        return CSP
    scheme = "wss" if request.url.scheme == "https" else "ws"
    return CSP.replace("connect-src 'self'", f"connect-src 'self' {scheme}://{host}")


@app.middleware("http")
async def security_headers(request, call_next):
    resp = await call_next(request)
    resp.headers.setdefault("Content-Security-Policy", csp_for(request))
    if request.url.scheme == "https":  # with --proxy-headers this follows a trusted proxy's X-Forwarded-Proto
        resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "same-origin")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Permissions-Policy", PERMISSIONS_POLICY)
    return resp


@app.get("/health")
async def health():
    return {"ok": True, "version": config.VERSION}


@app.get("/ready")
async def ready():
    """Readiness: SQLite answers, and Asterisk is running and answers an AMI request (unless disabled)."""
    checks: dict[str, str] = {}
    try:
        async with database.SessionLocal() as db:
            await db.execute(text("SELECT 1"))
        checks["db"] = "ok"
    except Exception as exc:  # noqa: BLE001
        log.warning("readiness: database check failed: %s", exc)  # the response says only that it failed
        checks["db"] = "error"
    if not config.ASTERISK_ENABLED:
        checks["asterisk"] = "disabled"
    elif not (asterisk.proc and asterisk.proc.returncode is None):
        checks["asterisk"] = "error: process not running"
    else:
        try:
            await ami.action(asterisk.ami_secret, "PJSIPShowContacts", "ContactList", timeout=3)
            checks["asterisk"] = "ok"
        except (OSError, TimeoutError, ami.AMIError) as exc:
            log.warning("readiness: asterisk check failed: %s", exc or type(exc).__name__)
            checks["asterisk"] = "error"
    ok = all(v in ("ok", "disabled") for v in checks.values())
    return JSONResponse({"ok": ok, "version": config.VERSION, "checks": checks}, status_code=200 if ok else 503)


@app.get("/api/version")
async def version():
    return {"version": config.VERSION}


# ---- SPA ------------------------------------------------------------------------------
_index_cache: dict[str, tuple[float, str]] = {}


def index_html(base_path: str | None = None) -> str:
    """index.html with <base href> injected, so the relative asset/API/manifest URLs resolve under BASE_PATH."""
    base_path = base_path or config.BASE_PATH
    f = config.STATIC_DIR / "index.html"
    mtime = f.stat().st_mtime
    key = f"{f}|{base_path}"
    hit = _index_cache.get(key)
    if hit and hit[0] == mtime:
        return hit[1]
    href = base_path.rstrip("/") + "/"
    html = f.read_text(encoding="utf-8").replace("<head>", f'<head>\n    <base href="{href}" />', 1)
    _index_cache[key] = (mtime, html)
    return html


def _index_response() -> HTMLResponse:
    return HTMLResponse(index_html(), headers={"Cache-Control": "no-cache"})


async def spa(path: str):
    if path.startswith("api/"):
        return JSONResponse({"detail": "Not found"}, status_code=404)
    f = (config.STATIC_DIR / path).resolve()
    if path and path != "index.html" and f.is_file() and config.STATIC_DIR.resolve() in f.parents:
        # the service worker must never be cached, or updates never reach phones
        headers = {"Cache-Control": "no-cache"} if path in ("sw.js", "manifest.webmanifest") else None
        return FileResponse(f, headers=headers)
    return _index_response()


if (config.STATIC_DIR / "index.html").exists():
    app.mount("/assets", StaticFiles(directory=config.STATIC_DIR / "assets"), name="assets")
    app.get("/{path:path}", include_in_schema=False)(spa)


# ---- BASE_PATH ------------------------------------------------------------------------------
def build_root(inner: FastAPI, base_path: str):
    """Serve `inner` under `base_path` (HTTP and WebSocket). "/" returns it unchanged. Outside the prefix only
    /health and /ready (container health checks) answer, and `/` redirects to the app."""
    if base_path == "/":
        return inner
    from starlette.applications import Starlette
    from starlette.responses import RedirectResponse
    from starlette.routing import Mount, Route

    @asynccontextmanager
    async def root_lifespan(_app):
        async with lifespan(inner):
            yield

    async def to_app(_request):
        return RedirectResponse(base_path + "/", status_code=307)

    return Starlette(
        routes=[
            Route("/", to_app),
            Route("/health", health_route),
            Route("/ready", ready_route),
            Mount(base_path, app=inner),
        ],
        lifespan=root_lifespan,
    )


async def health_route(_request):
    return JSONResponse(await health())


async def ready_route(_request):
    return await ready()


inner_app = app
app = build_root(inner_app, config.BASE_PATH)
