import logging

import pytest

from backend import config, database, models_settings, settings  # noqa: F401  (models_settings registers the table)
from backend.api import settings as settings_api
from tests.conftest import _client


@pytest.fixture
async def sa(app, admin):
    """Admin client with the settings router mounted and the cache loaded (until main.py wires them)."""
    if not any(getattr(r, "path", "").startswith("/api/admin/settings") for r in app.routes):
        app.include_router(settings_api.router)
        app.include_router(settings_api.client_router)
    async with database.SessionLocal() as db:
        await settings.load(db)
    yield admin
    settings._cache.clear()
    settings.clear_pending()


def _item(body, key):
    return next(i for i in body["items"] if i["key"] == key)


async def test_get_lists_items_and_env_only(sa):
    r = await sa.get("/api/admin/settings")
    assert r.status_code == 200
    body = r.json()
    assert body["pending"] == "none" and body["locked_all"] is False
    assert {g["id"] for g in body["groups"]} >= {"network", "ice", "signin", "oidc", "proxy", "push", "backup"}
    sk = next(i for i in body["env_only"] if i["env_var"] == "SECRET_KEY")
    assert sk["set"] is True and sk["value"] is None
    assert "test-secret-key" not in r.text


async def test_admin_only(app, sa, make_user):
    bob = await make_user("bob")
    assert (await bob.get("/api/admin/settings")).status_code == 403
    assert (await bob.put("/api/admin/settings", json={"values": {"SESSION_HOURS": 5}})).status_code == 403
    assert (await bob.post("/api/admin/settings/asterisk", json={})).status_code == 403
    anon = await _client(app)
    assert (await anon.get("/api/admin/settings")).status_code == 401
    # any signed-in user may read the client defaults
    assert (await bob.get("/api/settings/client")).json() == {"default_ring_region": "", "default_ringtone": ""}
    await anon.aclose()


async def test_live_value_takes_effect_and_persists(sa):
    assert config.SESSION_HOURS == 168
    r = await sa.put("/api/admin/settings", json={"values": {"SESSION_HOURS": 12, "OIDC_LABEL": "Authentik"}})
    assert r.status_code == 200
    assert sorted(r.json()["applied"]) == ["OIDC_LABEL", "SESSION_HOURS"]
    assert config.SESSION_HOURS == 12 and config.OIDC_LABEL == "Authentik"
    item = _item(r.json(), "SESSION_HOURS")
    assert item["source"] == "db" and item["value"] == 12
    # survives a reload of the cache from the database
    settings._cache.clear()
    async with database.SessionLocal() as db:
        await settings.load(db)
    assert config.SESSION_HOURS == 12
    # null resets to default
    r = await sa.put("/api/admin/settings", json={"values": {"SESSION_HOURS": None}})
    assert config.SESSION_HOURS == 168 and _item(r.json(), "SESSION_HOURS")["source"] == "default"


async def test_oidc_enabled_is_computed(sa):
    assert config.OIDC_ENABLED is False
    r = await sa.put(
        "/api/admin/settings",
        json={
            "values": {"OIDC_ISSUER": "https://auth.example.com/", "OIDC_CLIENT_ID": "dialdeck"},
            "password": "admin-pass-1",
        },
    )
    assert r.status_code == 200
    assert config.OIDC_ENABLED is True and config.OIDC_ISSUER == "https://auth.example.com"


async def test_env_wins_and_is_locked(sa, monkeypatch):
    monkeypatch.setenv("SESSION_HOURS", "5")
    assert config.SESSION_HOURS == 5
    body = (await sa.get("/api/admin/settings")).json()
    item = _item(body, "SESSION_HOURS")
    assert item["locked"] and item["source"] == "env" and item["env_var"] == "SESSION_HOURS" and item["value"] == 5
    r = await sa.put("/api/admin/settings", json={"values": {"SESSION_HOURS": 9}})
    assert r.status_code == 409 and r.json()["locked"] == ["SESSION_HOURS"]
    assert config.SESSION_HOURS == 5
    # other keys in a clean request are still fine
    assert (await sa.put("/api/admin/settings", json={"values": {"OIDC_LABEL": "X"}})).status_code == 200


async def test_settings_locked_freezes_everything(sa, monkeypatch):
    monkeypatch.setattr(config, "SETTINGS_LOCKED", True)
    body = (await sa.get("/api/admin/settings")).json()
    assert body["locked_all"] and all(i["locked"] for i in body["items"])
    assert (await sa.put("/api/admin/settings", json={"values": {"OIDC_LABEL": "X"}})).status_code == 409
    assert (await sa.post("/api/admin/settings/asterisk", json={})).status_code == 409


async def test_secrets_never_returned_or_logged(sa, caplog):
    caplog.set_level(logging.DEBUG)
    r = await sa.put("/api/admin/settings", json={"values": {"TURN_PASSWORD": "hunter2-turn-secret"}})
    assert r.status_code == 200
    assert "hunter2-turn-secret" not in r.text
    item = _item(r.json(), "TURN_PASSWORD")
    assert item["value"] is None and item["secret_set"] is True
    assert "hunter2-turn-secret" not in (await sa.get("/api/admin/settings")).text
    assert "hunter2-turn-secret" not in caplog.text
    assert "TURN_PASSWORD" in caplog.text  # the key is audited, not the value
    assert config.TURN_PASSWORD == "hunter2-turn-secret"
    async with database.SessionLocal() as db:  # encrypted at rest
        row = await db.get(models_settings.AppSetting, "TURN_PASSWORD")
        assert "hunter2" not in row.value_json
    r = await sa.put("/api/admin/settings", json={"values": {"TURN_PASSWORD": None}})
    assert _item(r.json(), "TURN_PASSWORD")["secret_set"] is False and config.TURN_PASSWORD == ""


@pytest.mark.parametrize(
    "values",
    [
        {"EXTERNAL_IP": "not-an-ip"},
        {"EXTERNAL_IP": "999.1.1.1"},
        {"SIP_PORT": 80},
        {"SIP_PORT": "5060"},
        {"RTP_START": 70000},
        {"RTP_START": 20000, "RTP_END": 19000},
        {"RTP_START": 10000, "RTP_END": 30000},
        {"RTP_START": 5000, "RTP_END": 5100, "SIP_PORT": 5060},
        {"STUN_URL": "http://stun.example.com"},
        {"STUN_URL": "stun:bad host:3478"},
        {"TURN_URL": "stun:x"},
        {"SESSION_HOURS": 0},
        {"SESSION_HOURS": 100000},
        {"VAPID_SUBJECT": "admin@example.com"},
        {"VAPID_SUBJECT": "mailto:nope"},
        {"OIDC_ISSUER": "auth.example.com"},
        {"LOG_LEVEL": "LOUD"},
        {"DEFAULT_RING_REGION": "mars"},
        {"COOKIE_SECURE": "yes"},
        {"NOPE": 1},
    ],
)
async def test_validation(sa, values):
    r = await sa.put("/api/admin/settings", json={"values": values, "password": "admin-pass-1"})
    assert r.status_code == 400, r.text
    assert set(r.json()["errors"]) & set(values)
    assert config.SIP_PORT == 5060 and config.EXTERNAL_IP == ""  # nothing was written


async def test_all_or_nothing(sa):
    r = await sa.put("/api/admin/settings", json={"values": {"SESSION_HOURS": 7, "EXTERNAL_IP": "nope"}})
    assert r.status_code == 400
    assert config.SESSION_HOURS == 168


async def test_valid_asterisk_values_and_restart_flag(sa):
    assert (await sa.get("/api/admin/settings")).json()["pending"] == "none"
    r = await sa.put("/api/admin/settings", json={"values": {"STUN_URL": "stun:stun.example.com:3478"}})
    assert r.status_code == 200 and r.json()["pending"] == "rtp_reload"
    r = await sa.put("/api/admin/settings", json={"values": {"EXTERNAL_IP": "203.0.113.10"}})
    assert r.json()["pending"] == "asterisk_restart" and config.EXTERNAL_IP == "203.0.113.10"
    assert (await sa.get("/api/admin/settings")).json()["pending"] == "asterisk_restart"
    # Asterisk is disabled in tests: applying just clears the flag
    r = await sa.post("/api/admin/settings/asterisk", json={"mode": "when_idle"})
    assert r.status_code == 200 and r.json()["pending"] == "none"


async def test_unchanged_value_is_not_pending(sa):
    r = await sa.put("/api/admin/settings", json={"values": {"EXTERNAL_IP": "", "SIP_PORT": 5060}})
    assert r.json()["applied"] == [] and r.json()["pending"] == "none"


async def test_sensitive_needs_password(sa):
    vals = {"ADMIN_BACKUP_HTTP": True}
    r = await sa.put("/api/admin/settings", json={"values": vals})
    assert r.status_code == 401 and r.json()["detail"] == "password_required"
    r = await sa.put("/api/admin/settings", json={"values": vals, "password": "wrong-password"})
    assert r.status_code == 400
    assert config.ADMIN_BACKUP_HTTP is False
    r = await sa.put("/api/admin/settings", json={"values": vals, "password": "admin-pass-1"})
    assert r.status_code == 200 and config.ADMIN_BACKUP_HTTP is True


async def test_header_auth_refuses_wildcard_and_needs_ips(sa):
    ok = {"password": "admin-pass-1"}
    for ips in ("*", "0.0.0.0/0", "::/0", "nonsense"):
        r = await sa.put(
            "/api/admin/settings",
            json={"values": {"AUTH_PROXY_HEADER": "Remote-User", "AUTH_PROXY_TRUSTED_IPS": ips}, **ok},
        )
        assert r.status_code == 400, ips
    # a header without any trusted IP is refused too
    r = await sa.put("/api/admin/settings", json={"values": {"AUTH_PROXY_HEADER": "Remote-User"}, **ok})
    assert r.status_code == 400 and "AUTH_PROXY_TRUSTED_IPS" in r.json()["errors"]
    assert config.AUTH_PROXY_HEADER == ""
    r = await sa.put(
        "/api/admin/settings",
        json={"values": {"AUTH_PROXY_HEADER": "Remote-User", "AUTH_PROXY_TRUSTED_IPS": "172.18.0.0/16"}, **ok},
    )
    assert r.status_code == 200 and config.AUTH_PROXY_HEADER == "Remote-User"


async def test_oidc_discovery_cache_cleared_on_issuer_change(sa):
    from backend import sso

    sso._cache["disc"] = (1.0, {"issuer": "x"})
    r = await sa.put(
        "/api/admin/settings",
        json={"values": {"OIDC_ISSUER": "https://other.example.com"}, "password": "admin-pass-1"},
    )
    assert r.status_code == 200
    assert "disc" not in sso._cache


async def test_log_level_applies_now(sa):
    root = logging.getLogger()
    before = root.level
    try:
        await sa.put("/api/admin/settings", json={"values": {"LOG_LEVEL": "warning"}})
        assert config.LOG_LEVEL == "WARNING" and root.level == logging.WARNING
    finally:
        root.setLevel(before)


async def test_client_defaults_follow_settings(sa):
    await sa.put(
        "/api/admin/settings", json={"values": {"DEFAULT_RING_REGION": "uk", "DEFAULT_RINGTONE": "builtin:classic"}}
    )
    assert (await sa.get("/api/settings/client")).json() == {
        "default_ring_region": "uk",
        "default_ringtone": "builtin:classic",
    }


async def test_oidc_idp_settings_are_sensitive(sa):
    for key, val in {
        "OIDC_ISSUER": "https://x.example.com",
        "OIDC_CLIENT_ID": "id",
        "OIDC_CLIENT_SECRET": "s3cret-value",
        "OIDC_REDIRECT_URL": "https://x.example.com/cb",
        "OIDC_GROUPS_CLAIM": "roles",
    }.items():
        assert settings.SPECS[key].sensitive, key
        r = await sa.put("/api/admin/settings", json={"values": {key: val}})
        assert r.status_code == 401 and r.json()["detail"] == "password_required", key


async def test_default_ringtone_must_be_a_builtin(sa):
    for bad in ("classic", "builtin:nope", "custom:1", "../x"):
        r = await sa.put("/api/admin/settings", json={"values": {"DEFAULT_RINGTONE": bad}})
        assert r.status_code == 400 and "DEFAULT_RINGTONE" in r.json()["errors"], bad
    r = await sa.put("/api/admin/settings", json={"values": {"DEFAULT_RINGTONE": "builtin:marimba"}})
    assert r.status_code == 200


async def test_load_drops_invalid_db_rows_and_env_is_validated(sa, monkeypatch):
    from backend.models_settings import AppSetting

    async with database.SessionLocal() as db:
        db.add(AppSetting(key="EXTERNAL_IP", value_json='"1.2.3.4\\nfoo"'))
        db.add(AppSetting(key="STUN_URL", value_json='"stun:ok.example.com:3478"'))
        await db.commit()
        await settings.load(db)
    assert settings.get("EXTERNAL_IP") == ""
    assert settings.get("STUN_URL") == "stun:ok.example.com:3478"
    monkeypatch.setenv("EXTERNAL_IP", "not-an-ip")
    assert settings.get("EXTERNAL_IP") == ""


async def test_pending_restart_when_cli_blocks(monkeypatch, tmp_path):
    from backend.asterisk.manager import AsteriskManager

    m = AsteriskManager()
    calls = []

    async def cli(cmd, timeout=10):
        calls.append(cmd)
        if cmd == "core stop when convenient":
            raise TimeoutError
        return ""

    class P:
        returncode = None

    monkeypatch.setattr(m, "cli", cli)
    monkeypatch.setattr(m, "_write", lambda *a: None)
    m.proc = P()
    m.etc = tmp_path
    assert await m.apply_runtime("asterisk_restart", when_idle=True) == "restart_pending"
    await m.cancel_restart()
    assert calls[-1] == "core abort shutdown" and m._restart_requested is False
