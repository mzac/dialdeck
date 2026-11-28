"""BASE_PATH: the app mounted under a sub-path (HTTP + WebSocket), default "/" unchanged."""

import pytest
from httpx import ASGITransport, AsyncClient
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from backend import config, main, settings


@pytest.fixture
def static_dir(tmp_path, monkeypatch):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><html><head><title>x</title></head><body></body></html>")
    (tmp_path / "sw.js").write_text("// sw")
    monkeypatch.setattr(config, "STATIC_DIR", tmp_path)
    main._index_cache.clear()
    return tmp_path


@pytest.fixture
async def rooted(app, monkeypatch):
    monkeypatch.setattr(config, "BASE_PATH", "/dd")
    root = main.build_root(main.inner_app, "/dd")
    async with AsyncClient(transport=ASGITransport(app=root), base_url="http://test") as c:
        yield c


@pytest.mark.skipif(config.BASE_PATH != "/", reason="the CI sub-path variant runs the suite under BASE_PATH")
def test_default_is_unchanged():
    assert main.build_root(main.inner_app, "/") is main.inner_app
    assert config.BASE_PATH == "/"
    assert config.under_base("/api/x") == "/api/x"


@pytest.mark.parametrize("raw,want", [("", "/"), ("/", "/"), ("/dialdeck", "/dialdeck"), ("/a/b-c.d_e/", "/a/b-c.d_e")])
def test_env_validation_ok(monkeypatch, raw, want):
    monkeypatch.setenv("BASE_PATH", raw)
    assert config._base_path() == want


@pytest.mark.parametrize("raw", ["dd", "/d d", "/dd?x", "/..", "/a/../b", "//x", "/dd#"])
def test_env_validation_rejects(monkeypatch, raw):
    monkeypatch.setenv("BASE_PATH", raw)
    with pytest.raises(SystemExit):
        config._base_path()


async def test_api_only_under_prefix(rooted):
    assert (await rooted.get("/dd/api/auth/me")).status_code == 401  # reachable, just not signed in
    assert (await rooted.get("/api/auth/me")).status_code == 404
    assert (await rooted.get("/dd/api/version")).json()["version"]


async def test_health_stays_at_root(rooted):
    assert (await rooted.get("/health")).json()["ok"] is True
    assert (await rooted.get("/ready")).status_code == 200


async def test_root_redirects(rooted):
    r = await rooted.get("/")
    assert r.status_code in (307, 308) and r.headers["location"] == "/dd/"
    r = await rooted.get("/dd")
    assert r.status_code in (307, 308) and r.headers["location"].endswith("/dd/")


async def test_cookie_path(rooted):
    r = await rooted.post("/dd/api/auth/login", json={"username": "admin", "password": "admin"})
    assert r.status_code == 200
    assert "path=/dd;" in r.headers["set-cookie"].lower() or r.headers["set-cookie"].lower().endswith("path=/dd")


async def test_logout_clears_cookie_on_same_path(rooted):
    await rooted.post("/dd/api/auth/login", json={"username": "admin", "password": "admin"})
    r = await rooted.post("/dd/api/auth/logout", json={})
    assert "path=/dd" in r.headers["set-cookie"].lower()


@pytest.mark.skipif(config.BASE_PATH != "/", reason="the CI sub-path variant runs the suite under BASE_PATH")
async def test_default_cookie_path_is_root(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        r = await c.post("/api/auth/login", json={"username": "admin", "password": "admin"})
    assert "path=/;" in r.headers["set-cookie"].lower() or r.headers["set-cookie"].lower().endswith("path=/")


async def test_spa_catch_all_injects_base(app, static_dir, monkeypatch):
    # the SPA routes are registered at import when static/ exists, so build them on a fresh app here
    from fastapi import FastAPI

    monkeypatch.setattr(config, "BASE_PATH", "/dd")
    inner = FastAPI()
    inner.get("/{path:path}")(main.spa)
    root = main.build_root(inner, "/dd")
    async with AsyncClient(transport=ASGITransport(app=root), base_url="http://test") as c:
        for url in ("/dd/", "/dd/some/deep/link", "/dd/index.html"):
            r = await c.get(url)
            assert r.status_code == 200
            assert '<base href="/dd/" />' in r.text, url
        assert (await c.get("/dd/api/nope")).status_code == 404
        assert (await c.get("/dd/sw.js")).headers["cache-control"] == "no-cache"
        assert (await c.get("/sw.js")).status_code == 404  # outside the prefix


def test_index_default_base_is_root(static_dir):
    assert '<base href="/" />' in main.index_html("/")


def test_websocket_reachable_only_under_prefix(app):
    root = main.build_root(main.inner_app, "/dd")
    with TestClient(root) as tc:
        # under the prefix the app itself answers (it refuses an unauthenticated socket)...
        with pytest.raises(WebSocketDisconnect) as inside:
            with tc.websocket_connect("/dd/ws-sip"):
                pass
        # ...outside it nothing is mounted
        with pytest.raises(WebSocketDisconnect) as outside:
            with tc.websocket_connect("/ws-sip"):
                pass
    assert inside.value.code == 4401
    assert outside.value.code != 4401


def test_ws_path_and_provision_links_follow_base(monkeypatch):
    monkeypatch.setattr(config, "BASE_PATH", "/dd")
    assert config.under_base("/ws-sip") == "/dd/ws-sip"
    assert config.under_base("/#/provision/t") == "/dd/#/provision/t"


@pytest.mark.parametrize(
    "v,ok",
    [
        ("", True),
        ("https://phone.example.com", True),
        ("https://phone.example.com:8443/dialdeck", True),
        ("https://x.example/a?b=1", False),
        ("https://x.example/#f", False),
        ("https://u:p@x.example", False),
        ("https://x.example/a b", False),
        ("ftp://x.example", False),
        ("https://x.example/a/../b", False),
    ],
)
def test_public_url_setting(v, ok):
    if ok:
        assert settings._public_url(v) == v
    else:
        with pytest.raises(ValueError):
            settings._public_url(v)


def test_register_rejects_duplicates_and_adds_groups(monkeypatch):
    monkeypatch.setattr(settings, "SPECS", dict(settings.SPECS))
    monkeypatch.setattr(settings, "GROUPS", list(settings.GROUPS))
    with pytest.raises(ValueError):
        settings.register(("network", "Network"), {"PUBLIC_URL": settings.SPECS["PUBLIC_URL"]})
    s = settings.Spec("DEMO_X", "str", "", "demo", "X", "h")
    settings.register(("demo", "Demo"), {"DEMO_X": s})
    assert ("demo", "Demo") in settings.GROUPS and "DEMO_X" in settings.SPECS
