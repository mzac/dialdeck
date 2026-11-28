"""BASE_PATH follow-ups: stale Path=/ session cookie cleanup and the default OIDC redirect URI."""

from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient

from backend import config, main
from backend.api import auth as api_auth
from backend.auth import COOKIE_NAME


@pytest.fixture
async def rooted(app, monkeypatch):
    monkeypatch.setattr(config, "BASE_PATH", "/dd")
    root = main.build_root(main.inner_app, "/dd")
    async with AsyncClient(transport=ASGITransport(app=root), base_url="http://test") as c:
        yield c


def _paths(r):
    out = []
    for h in r.headers.get_list("set-cookie"):
        parts = [x.strip().lower() for x in h.split(";")]
        if parts[0].split("=")[0] == COOKIE_NAME.lower():
            out.append(next((x[5:] for x in parts if x.startswith("path=")), None))
    return out


async def test_login_and_logout_also_expire_stale_root_cookie(rooted):
    r = await rooted.post("/dd/api/auth/login", json={"username": "admin", "password": "admin"})
    assert "/dd" in _paths(r) and "/" in _paths(r)
    r = await rooted.post("/dd/api/auth/logout", json={})
    assert "/dd" in _paths(r) and "/" in _paths(r)


def test_oidc_default_redirect_includes_base(monkeypatch):
    monkeypatch.setattr(config, "BASE_PATH", "/dd")
    monkeypatch.setattr(config, "OIDC_REDIRECT_URL", "")
    req = SimpleNamespace(base_url="https://example.com/")
    assert api_auth._oidc_redirect_uri(req) == "https://example.com/dd/api/auth/oidc/callback"
