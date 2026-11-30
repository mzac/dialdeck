import os
import tempfile

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="dialdeck-test-"))
os.environ["ASTERISK_ENABLED"] = "false"
os.environ["PUSH_ALLOWED_HOSTS"] = "fcm.googleapis.com, push.example, push.example.com"  # fake endpoints in tests
os.environ["SECRET_KEY"] = "test-secret-key-not-for-production"
os.environ["ADMIN_PASSWORD"] = "admin"  # the fixtures sign in as admin/admin; first-run generation is tested explicitly

import pytest  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402

from backend import database  # noqa: E402


@pytest.fixture
async def app(tmp_path):
    database.init_engine(f"sqlite+aiosqlite:///{tmp_path / 'test.db'}")
    from backend.auth import reauth_throttle, throttle, totp_throttle, user_throttle
    from backend.main import app, lifespan

    throttle.failures.clear()
    user_throttle.failures.clear()
    totp_throttle.failures.clear()
    reauth_throttle.failures.clear()

    async with lifespan(app):
        yield app
    await database.engine.dispose()


_REAUTH_ROUTES = ("/api/users", "/api/provision/qr", "/api/provision/invite", "/totp/reset", "/api/shares")


class _Client(AsyncClient):
    """Admin test clients answer the re-authentication prompt of the user-admin routes automatically (set
    `reauth_pw = None` to see the bare 401 password_required instead)."""

    reauth_pw: str | None = None

    async def request(self, method, url, **kw):
        hdrs = {k.lower() for k in (kw.get("headers") or {})}
        if (kw.get("files") or kw.get("content")) and "content-type" not in hdrs:
            # a browser upload says where it came from; curl-style cookie + non-JSON body is refused (CSRF)
            kw["headers"] = {"Sec-Fetch-Site": "same-origin", **(kw.get("headers") or {})}
        body = kw.get("json")
        if self.reauth_pw and method in ("POST", "PATCH") and any(r in str(url) for r in _REAUTH_ROUTES):
            if "/profiles" not in str(url) and body is None or isinstance(body, dict):
                kw["json"] = {"admin_password": self.reauth_pw, **(body or {})}
        return await super().request(method, url, **kw)


async def _client(app) -> AsyncClient:
    from backend import config

    # BASE_PATH=/dd pytest: the whole suite runs through the sub-path mount (CI variant)
    return _Client(
        transport=ASGITransport(app=app), base_url="http://test" + ("" if config.BASE_PATH == "/" else config.BASE_PATH)
    )


@pytest.fixture
async def admin(app):
    """Signed-in admin who has already changed the default password."""
    c = await _client(app)
    r = await c.post("/api/auth/login", json={"username": "admin", "password": "admin"})
    assert r.status_code == 200
    r = await c.post("/api/auth/change-password", json={"current_password": "admin", "new_password": "admin-pass-1"})
    assert r.status_code == 200
    c.reauth_pw = "admin-pass-1"
    yield c
    await c.aclose()


@pytest.fixture
def make_user(app, admin):
    clients = []

    async def make(username: str) -> AsyncClient:
        r = await admin.post(
            "/api/users", json={"username": username, "password": "first-pass-1", "must_change_password": True}
        )
        assert r.status_code == 201, r.text
        c = await _client(app)
        await c.post("/api/auth/login", json={"username": username, "password": "first-pass-1"})
        r = await c.post(
            "/api/auth/change-password", json={"current_password": "first-pass-1", "new_password": "second-pass-1"}
        )
        assert r.status_code == 200
        clients.append(c)
        return c

    yield make


PROFILE = {
    "label": "Office",
    "server_host": "pbx.example.com",
    "server_port": 5060,
    "transport": "udp",
    "username": "1001",
    "password": "Sup3r;Secret!Value",
    "display_name": "Alice",
    "codecs": ["ulaw", "alaw"],
}
