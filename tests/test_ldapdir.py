"""LDAP directory layer + API (batch H2): settings validation, search/lookup, cache, rate limit, admin test."""

import importlib.util
from pathlib import Path

import pytest

from backend import ldapdir, netguard
from backend.ldapmin import LdapError

_spec = importlib.util.spec_from_file_location(
    "ldap_fixture", Path(__file__).resolve().parents[1] / "demo" / "fixtures" / "ldap_fixture.py"
)
fx = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fx)


@pytest.fixture
def server():
    pytest.importorskip("cryptography")
    cert, key = fx.make_selfsigned(["localhost", "127.0.0.1"])
    srv = fx.LdapFixture(cert_pem=cert, key_pem=key).start()
    srv.ca = cert.decode()
    yield srv
    srv.stop()


@pytest.fixture
def configured(server, monkeypatch):
    """Point the directory at the fixture (loopback is allowed past the stand-in guard only in tests)."""
    monkeypatch.setattr(ldapdir, "_allowed_target", lambda host, port: ["127.0.0.1"])
    env = {
        "LDAP_SERVER": "localhost",
        "LDAP_PORT": str(server.port),
        "LDAP_TLS": "starttls",
        "LDAP_CA_PEM": server.ca,
        "LDAP_BIND_DN": fx.BIND_DN,
        "LDAP_BIND_PASSWORD": fx.BIND_PW,
        "LDAP_BASE_DN": fx.BASE,
    }
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    ldapdir.clear_cache()
    ldapdir._hits.clear()
    return server


@pytest.fixture
async def api(app):
    from backend.api import ldap as ldap_api

    if not any(getattr(r, "path", "") == "/api/directory/ldap" for r in app.routes):
        app.include_router(ldap_api.router)
    return app


# ---- settings ----------------------------------------------------------------------------------------------------


def test_setting_validators():
    s = ldapdir.SETTINGS
    assert s["LDAP_SERVER"].validate("LDAP.Example.com ") == "ldap.example.com"
    for bad in ("ldap://x", "x:389", "a b", "x/y", ""):
        with pytest.raises(ValueError):
            s["LDAP_SERVER"].validate(bad)
    assert s["LDAP_ATTR_NUMBERS"].validate("telephoneNumber, mobile") == "telephoneNumber,mobile"
    with pytest.raises(ValueError):
        s["LDAP_ATTR_NUMBERS"].validate("cn)(uid=*")
    with pytest.raises(ValueError):
        s["LDAP_SEARCH_FILTER"].validate("(cn=*)")  # no {q}
    with pytest.raises(ValueError):
        s["LDAP_SEARCH_FILTER"].validate("(cn=*{q}*")  # malformed
    s["LDAP_SEARCH_FILTER"].validate("(|(cn=*{q}*)(mail={q}*))")
    with pytest.raises(ValueError):
        s["LDAP_USER_FILTER"].validate("objectClass=person")
    with pytest.raises(ValueError):
        s["LDAP_BIND_DN"].validate("cn=x\nfoo")
    with pytest.raises(ValueError):
        s["LDAP_CA_PEM"].validate("not a cert")
    with pytest.raises(ValueError):
        s["LDAP_MAX_RESULTS"].validate(500)
    assert s["LDAP_BIND_PASSWORD"].type == "secret" and s["LDAP_ALLOW_PLAINTEXT"].sensitive
    assert {x.group for x in s.values()} == {"ldap"}


def test_settings_do_not_collide_with_existing_keys():
    from backend import settings

    from backend import main  # noqa: F401  (registers the group)

    assert set(ldapdir.SETTINGS) <= set(settings.SPECS)
    assert all(settings.SPECS[k] is s for k, s in ldapdir.SETTINGS.items())  # registered once, no duplicates


# ---- search / lookup ---------------------------------------------------------------------------------------------


async def test_search_by_name_and_digits(configured):
    people = await ldapdir.search("ed")
    assert {p["name"] for p in people} == {"Ed LDAP", "Edith Directory"}
    ed = next(p for p in people if p["name"] == "Ed LDAP")
    assert ed["numbers"] == ["+15550104", "1004"]
    assert [p["name"] for p in await ldapdir.search("1006")] == ["Frank Fixture"]


async def test_entries_without_a_number_are_dropped(configured):
    assert await ldapdir.search("Grace") == []


async def test_short_and_hostile_queries(configured):
    assert await ldapdir.search("e") == []
    assert await ldapdir.search("x" * 65) == []
    for q in ("*", ")(uid=*", "*)(objectClass=*", "\\"):
        assert await ldapdir.search(q) == []  # literal text, matches nothing: no wildcard dump of the directory


async def test_max_results(configured, monkeypatch):
    monkeypatch.setenv("LDAP_MAX_RESULTS", "1")
    assert len(await ldapdir.search("ed")) == 1


async def test_lookup_by_number_suffix(configured):
    assert (await ldapdir.lookup("+1-555-0104"))["name"] == "Ed LDAP"
    assert (await ldapdir.lookup("1006"))["name"] == "Frank Fixture"
    assert (await ldapdir.lookup("+1 (555) 010-0106"))["name"] == "Frank Fixture"
    assert await ldapdir.lookup("9999") is None
    assert await ldapdir.lookup("12") is None


async def test_results_are_cached(configured):
    calls = []
    real = ldapdir._fetch
    ldapdir._fetch = lambda *a: (calls.append(1), real(*a))[1]
    try:
        await ldapdir.search("Ed")
        await ldapdir.search("ed")
        await ldapdir.search("  ED ")
    finally:
        ldapdir._fetch = real
    assert len(calls) == 1


async def test_cache_is_bounded(monkeypatch):
    monkeypatch.setattr(ldapdir, "CACHE_SIZE", 3)
    monkeypatch.setenv("LDAP_SERVER", "h")
    monkeypatch.setenv("LDAP_BASE_DN", "dc=x")
    ldapdir.clear_cache()
    for i in range(6):
        await ldapdir._cached("s", f"k{i}", lambda: [])
    assert len(ldapdir._cache) == 3


async def test_not_configured(monkeypatch):
    monkeypatch.delenv("LDAP_SERVER", raising=False)
    assert not ldapdir.enabled()
    assert await ldapdir.search("ed") == []
    assert await ldapdir.lookup("1004") is None


async def test_plaintext_needs_the_switch(configured, monkeypatch):
    monkeypatch.setenv("LDAP_TLS", "none")
    with pytest.raises(LdapError, match="unencrypted"):
        await ldapdir.search("ed")
    r = ldapdir.test_connection()
    assert not r["ok"] and "unencrypted" in r["message"]


def test_netguard_blocks_loopback_and_unlisted(monkeypatch):
    monkeypatch.setenv("OUTBOUND_ALLOWED_HOSTS", "")
    with pytest.raises(LdapError, match="allowed"):
        ldapdir._allowed_target("localhost", 389)
    monkeypatch.setenv("OUTBOUND_ALLOWED_HOSTS", "localhost,ldap.x:636")
    with pytest.raises(LdapError, match="loopback"):
        ldapdir._allowed_target("localhost", 389)  # listed, but still never loopback
    with pytest.raises(LdapError, match="allowed"):
        ldapdir._allowed_target("ldap.x", 389)


def test_connection_test(configured, monkeypatch):
    r = ldapdir.test_connection()
    assert r["ok"], r
    monkeypatch.setenv("LDAP_BIND_PASSWORD", "wrong-pw")
    r = ldapdir.test_connection()
    assert not r["ok"] and "bind failed" in r["message"]
    assert "wrong-pw" not in r["message"]


# ---- API ---------------------------------------------------------------------------------------------------------


async def test_api_requires_sign_in(api):
    from httpx import ASGITransport, AsyncClient

    async with AsyncClient(transport=ASGITransport(app=api), base_url="http://test") as c:
        assert (await c.get("/api/directory/ldap?q=ed")).status_code == 401
        assert (await c.get("/api/directory/ldap/lookup?number=1004")).status_code == 401
        assert (await c.post("/api/admin/ldap/test")).status_code == 401


async def test_api_search_lookup_and_disabled(api, admin, make_user, configured, monkeypatch):
    bob = await make_user("bob")
    r = await bob.get("/api/directory/ldap?q=ed")
    assert r.status_code == 200 and r.json()["enabled"] is True
    assert {p["name"] for p in r.json()["results"]} == {"Ed LDAP", "Edith Directory"}
    assert "dn" not in r.text and "userPassword" not in r.text
    r = await bob.get("/api/directory/ldap/lookup", params={"number": "+1 555 0104"})
    assert r.json() == {"enabled": True, "name": "Ed LDAP"}
    assert (await bob.get("/api/directory/ldap?q=e")).json()["results"] == []
    monkeypatch.delenv("LDAP_SERVER")
    assert (await bob.get("/api/directory/ldap?q=ed")).json() == {"enabled": False, "results": []}


async def test_api_rate_limit_per_user(api, make_user, configured, monkeypatch):
    monkeypatch.setattr(ldapdir, "RATE_LIMIT", 3)
    bob, carol = await make_user("bob"), await make_user("carol")
    codes = [(await bob.get("/api/directory/ldap?q=ed")).status_code for _ in range(5)]
    assert codes == [200, 200, 200, 429, 429]
    assert (await carol.get("/api/directory/ldap?q=ed")).status_code == 200  # budgets are per user


async def test_api_upstream_failure_is_a_generic_502(api, make_user, configured, monkeypatch):
    monkeypatch.setenv("LDAP_BIND_PASSWORD", "wrong")
    ldapdir.clear_cache()
    bob = await make_user("bob")
    r = await bob.get("/api/directory/ldap?q=ed")
    assert r.status_code == 502 and "wrong" not in r.text and "bind" not in r.text


async def test_no_list_all_endpoint(api, make_user, configured):
    bob = await make_user("bob")
    for url in ("/api/directory/ldap/all", "/api/directory/ldap/list"):
        assert (await bob.get(url)).status_code in (404, 405)
    assert (await bob.get("/api/directory/ldap")).json()["results"] == []


async def test_admin_test_endpoint(api, admin, make_user, configured):
    r = await admin.post("/api/admin/ldap/test")
    assert r.status_code == 200 and r.json()["ok"] is True
    bob = await make_user("bob")
    assert (await bob.post("/api/admin/ldap/test")).status_code == 403


def test_same_number_rules():
    assert ldapdir._same_number("5550100106", "15550100106")  # long: suffix either way
    assert ldapdir._same_number("15550100106", "5550100106")
    assert ldapdir._same_number("1006", "1006")
    assert not ldapdir._same_number("2001006", "1006")  # a short extension never matches a longer number's tail
    assert not ldapdir._same_number("1006", "2001006")
    assert not ldapdir._same_number("", "1006")


async def test_lookup_short_extension_not_mislabelled(configured):
    # Frank's long number ends in 0106; "0106" alone must not name him
    assert await ldapdir.lookup("0106") is None


def test_lookup_and_search_use_separate_rate_buckets():
    ldapdir._hits.clear()
    for _ in range(ldapdir.RATE_LIMIT):
        ldapdir.rate_check(1, "search")
    with pytest.raises(ldapdir.RateLimited):
        ldapdir.rate_check(1, "search")
    ldapdir.rate_check(1, "lookup")
