"""SRV discovery: target selection, caching/refresh, render output, schema and migration."""

import random
import sqlite3
import time
from dataclasses import replace

import pytest

from backend import database, dnssrv, migrations, sipsrv
from backend.asterisk.render import SrvTarget, render_profiles
from backend.dnssrv import SrvAnswer, SrvRecord
from backend.schemas import ProfileCreate
from tests.test_render import conf


def rec(prio, weight, target, port=5060, ttl=600):
    return SrvRecord(prio, weight, port, target, ttl)


@pytest.fixture(autouse=True)
def _clean():
    sipsrv._cache.clear()
    sipsrv.applied = {}
    yield
    sipsrv._cache.clear()
    sipsrv.applied = {}


def test_order_by_priority_then_weight():
    recs = [rec(20, 5, "c.x"), rec(10, 0, "a0.x"), rec(10, 90, "a1.x"), rec(10, 10, "a2.x")]
    seen = {sipsrv.order(recs, rng=random.Random(i))[0].target for i in range(200)}
    assert seen <= {"a0.x", "a1.x", "a2.x"} and "a1.x" in seen
    full = sipsrv.order(recs, rng=random.Random(1))
    assert full[-1].target == "c.x" and len(full) == 4  # lower-priority target only after the whole group


def test_order_weights_are_proportional():
    recs = [rec(1, 90, "heavy.x"), rec(1, 10, "light.x")]
    rng = random.Random(7)
    heavy = sum(sipsrv.order(recs, rng=rng)[0].target == "heavy.x" for _ in range(2000))
    assert 1650 < heavy < 1950


def test_order_all_zero_weights_and_prefer():
    recs = [rec(1, 0, "a.x"), rec(1, 0, "b.x")]
    assert {sipsrv.order(recs, rng=random.Random(i))[0].target for i in range(50)} == {"a.x", "b.x"}
    assert sipsrv.order(recs, prefer=("b.x", 5060))[0].target == "b.x"
    # prefer never jumps priority groups
    assert sipsrv.order([rec(1, 0, "a.x"), rec(2, 0, "b.x")], prefer=("b.x", 5060))[0].target == "a.x"


def test_service_name():
    assert sipsrv.service_name("example.com", "udp") == "_sip._udp.example.com"
    assert sipsrv.service_name("example.com", "tcp") == "_sip._tcp.example.com"


def test_eligible():
    assert sipsrv.eligible(conf(1, port_explicit=False))
    assert not sipsrv.eligible(conf(1))  # explicit port
    assert not sipsrv.eligible(conf(1, port_explicit=False, server_host="192.0.2.5"))
    assert not sipsrv.eligible(conf(1, port_explicit=False, server_host="2001:db8::1"))


def test_lookup_picks_first_resolvable_target_and_clamps_ttl():
    def q(name):
        assert name == "_sip._udp.example.com"
        return SrvAnswer((rec(1, 0, "dead.example.com", 5061, 5), rec(2, 0, "live.example.com", 5070, 5)), 5)

    def addrs(host):
        return ["203.0.113.9"] if host == "live.example.com" else []

    target, ttl = sipsrv.lookup("example.com", "udp", query=q, addresses=addrs)
    assert target == SrvTarget("203.0.113.9", 5070, "live.example.com") and ttl == sipsrv.MIN_TTL
    big = SrvAnswer((rec(1, 0, "a.x", 5060, 10**6),), 10**6)
    _, ttl = sipsrv.lookup("example.com", "udp", query=lambda n: big, addresses=lambda h: ["1.2.3.4"])
    assert ttl == sipsrv.MAX_TTL


def test_lookup_returns_every_targets_addresses_for_the_upstream_acl():
    def q(name):
        return SrvAnswer(
            (
                rec(1, 0, "a.example.com", 5060, 5),
                rec(1, 0, "b.example.com", 5060, 5),
                rec(2, 0, "c.example.com", 5060, 5),
            ),
            5,
        )

    ips = {"a.example.com": ["203.0.113.1"], "b.example.com": ["203.0.113.2", "2001:db8::2"], "c.example.com": []}
    target, _ = sipsrv.lookup("example.com", "udp", query=q, addresses=lambda h: ips[h])
    assert target.ip in ("203.0.113.1", "203.0.113.2")
    assert set(target.pool) == {"203.0.113.1", "203.0.113.2", "2001:db8::2"}
    assert target == SrvTarget(target.ip, 5060, target.target)  # the pool does not make two results "different"


def test_lookup_no_records_and_bad_records():
    assert sipsrv.lookup("example.com", "udp", query=lambda n: SrvAnswer((), 0))[0] is None
    bad = SrvAnswer((rec(1, 0, "bad host", 5060), rec(1, 0, "ok.x", 0)), 60)
    assert sipsrv.lookup("example.com", "udp", query=lambda n: bad, addresses=lambda h: ["1.2.3.4"])[0] is None


def test_addresses_refuse_loopback_and_metadata(monkeypatch):
    import socket

    infos = [(2, 2, 17, "", (ip, 0)) for ip in ("127.0.0.1", "169.254.169.254", "0.0.0.0", "224.0.0.1", "10.1.2.3")]
    infos.append((10, 2, 17, "", ("2001:db8::7", 0, 0, 0)))
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: infos)
    assert sipsrv._addresses("sip.example.com") == ["10.1.2.3", "2001:db8::7"]
    assert sipsrv._addresses("bad host") == []


async def test_attach_caches_retries_and_keeps_old_on_failure(monkeypatch):
    calls = []
    result = {"v": (SrvTarget("203.0.113.9", 5070, "a.example.com"), 600)}

    def fake(domain, transport, prefer=None, **kw):
        calls.append(domain)
        if isinstance(result["v"], Exception):
            raise result["v"]
        return result["v"]

    monkeypatch.setattr(sipsrv, "lookup", fake)
    c = conf(1, port_explicit=False)
    out = await sipsrv.attach([c, conf(2)])
    assert out[0].srv.port == 5070 and out[1].srv is None and calls == ["pbx1.example.com"]
    await sipsrv.attach([c])
    assert len(calls) == 1  # cached
    await sipsrv.attach([c], retry=frozenset({1}))
    assert len(calls) == 1  # failing registration, but looked up less than a minute ago
    sipsrv._cache[1].resolved_at -= 120
    result["v"] = (SrvTarget("203.0.113.10", 5080, "b.example.com"), 600)
    out = await sipsrv.attach([c], retry=frozenset({1}))
    assert len(calls) == 2 and out[0].srv.ip == "203.0.113.10"
    sipsrv._cache[1].expires = 0
    result["v"] = dnssrv.DnsError("timeout")
    out = await sipsrv.attach([c])
    assert out[0].srv.ip == "203.0.113.10"  # lookup failed: previous result kept
    out = await sipsrv.attach([replace(c, port_explicit=True)])  # the user typed a port: SRV is dropped
    assert out[0].srv is None and 1 not in sipsrv._cache


async def test_attach_timeout_does_not_block(monkeypatch):
    monkeypatch.setattr(sipsrv, "TOTAL_TIMEOUT", 0.2)
    monkeypatch.setattr(sipsrv, "lookup", lambda *a, **k: time.sleep(1) or (None, 300))
    t0 = time.monotonic()
    out = await sipsrv.attach([conf(1, port_explicit=False)])
    assert time.monotonic() - t0 < 0.9 and out[0].srv is None


# ---- render -------------------------------------------------------------------------------------


def pjsip(*confs):
    return render_profiles(list(confs))["pjsip_profiles.conf"]


def test_render_outbound_proxy_only_with_srv():
    base = conf(1, port_explicit=False)
    assert "outbound_proxy" not in pjsip(base)
    out = pjsip(replace(base, srv=SrvTarget("203.0.113.9", 5070, "sip1.example.com")))
    assert out.count("outbound_proxy=sip:203.0.113.9:5070;lr\n") == 2  # endpoint + registration
    assert "server_uri=sip:pbx1.example.com\n" in out and "contact=sip:pbx1.example.com\n" in out
    assert "client_uri=sip:1001@pbx1.example.com\n" in out and "from_domain=pbx1.example.com\n" in out
    assert "5060" not in out and out.count("5070") == 2


def test_render_srv_tcp_ipv6_and_domain_override():
    c = conf(1, port_explicit=False, transport="tcp", domain="sip.corp.example", srv=SrvTarget("2001:db8::7", 5061))
    out = pjsip(c)
    assert out.count("outbound_proxy=sip:[2001:db8::7]:5061;transport=tcp;lr\n") == 2
    assert "server_uri=sip:pbx1.example.com;transport=tcp\n" in out
    assert "client_uri=sip:1001@sip.corp.example\n" in out


def test_render_unchanged_without_srv():
    """Explicit port / IP literal / no SRV result: no proxy lines, the server URI keeps its port."""
    for c in (conf(1), conf(1, port_explicit=False), conf(1, server_host="192.0.2.5", port_explicit=False)):
        out = pjsip(c)
        assert "outbound_proxy" not in out and f"server_uri=sip:{c.server_host}:5060\n" in out


def test_render_without_srv_is_byte_identical_to_a_plain_profile():
    assert pjsip(conf(1, port_explicit=False)) == pjsip(conf(1))


@pytest.mark.parametrize(
    "bad",
    [
        SrvTarget("evil\nhost", 5060),
        SrvTarget("a.example.com", 5060),
        SrvTarget("1.2.3.4", 0),
        SrvTarget("1.2.3.4", 70000),
    ],
)
def test_render_rejects_bad_srv_values(bad):
    with pytest.raises(ValueError):
        pjsip(conf(1, port_explicit=False, srv=bad))


def test_srv_leaves_dialplan_and_other_profiles_alone():
    a = conf(1, port_explicit=False, srv=SrvTarget("203.0.113.9", 5070))
    b = conf(2, port_explicit=False)
    with_srv = render_profiles([a, b])
    without = render_profiles([replace(a, srv=None), b])
    assert with_srv["extensions_profiles.conf"] == without["extensions_profiles.conf"]
    assert with_srv["pjsip_profiles.conf"].count("outbound_proxy") == 2
    assert "203.0.113.9" not in with_srv["pjsip_profiles.conf"].split("; ---- profile 2")[1]


# ---- schema / migration ----------------------------------------------------------------------


def _body(**kw):
    return {"label": "x", "server_host": "pbx.example.com", "username": "1001", "password": "pw", **kw}


def test_schema_port_optional_and_validated():
    assert ProfileCreate(**_body()).server_port is None
    assert ProfileCreate(**_body(server_port=5080)).server_port == 5080
    for bad in (0, 65536, -1):
        with pytest.raises(ValueError):
            ProfileCreate(**_body(server_port=bad))


async def test_migration_marks_existing_rows_explicit_and_is_idempotent(tmp_path):
    path = tmp_path / "old.db"
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, username VARCHAR(64) NOT NULL)")
    c.execute("CREATE TABLE sip_profiles (id INTEGER PRIMARY KEY, server_port INTEGER NOT NULL)")
    c.execute("INSERT INTO sip_profiles VALUES (1, 5060)")
    c.commit()
    c.close()
    for _ in range(2):
        database.init_engine(f"sqlite+aiosqlite:///{path}")
        try:
            await database.create_all()
        finally:
            await database.engine.dispose()
    c = sqlite3.connect(path)
    assert c.execute("SELECT server_port_explicit FROM sip_profiles").fetchall() == [(1,)]
    # running the migration function again directly is a no-op
    c.close()
    from sqlalchemy import create_engine

    eng = create_engine(f"sqlite:///{path}")
    with eng.begin() as conn:
        migrations.srv.m_h1_profile_port_explicit(conn)
    eng.dispose()
    names = [m.__name__ for m in migrations.MIGRATIONS]
    assert names.index("m_h1_profile_port_explicit") < names.index("m_i3_profile_alert")  # append-only order


async def test_api_port_empty_is_automatic_and_explicit_is_kept(admin):
    from tests.conftest import PROFILE

    auto = {k: v for k, v in PROFILE.items() if k != "server_port"}
    r = await admin.post("/api/profiles", json=auto)
    assert r.status_code == 201, r.text
    assert r.json()["server_port"] == 5060 and r.json()["server_port_explicit"] is False
    r = await admin.post("/api/profiles", json=PROFILE)  # 5060 typed by the user is an explicit choice
    assert r.json()["server_port"] == 5060 and r.json()["server_port_explicit"] is True
    r = await admin.put(f"/api/profiles/{r.json()['id']}", json={**PROFILE, "server_port": None})
    assert r.json()["server_port_explicit"] is False
    st = (await admin.get("/api/status")).json()
    assert all(p["srv"] is None for p in st["profiles"])
