"""netguard: allowlist, blocked ranges, DNS pinning, redirects, caps. A fake resolver and a local server stand in
for the network (the connect seam is replaced AFTER the vetting, so the vetting itself is what is under test)."""

import asyncio

import pytest

from backend import netguard
from backend.netguard import NetguardError

HOSTS = {
    "dav.example.com": ["93.184.216.34"], "lan.example.com": ["192.168.1.10"], "evil.example.com": ["127.0.0.1"],
    "meta.example.com": ["169.254.169.254"], "v6.example.com": ["::ffff:127.0.0.1"], "ula.example.com": ["fd00::5"],
    "mixed.example.com": ["93.184.216.34", "10.0.0.1"], "cg.example.com": ["100.64.0.9"],
    "mc.example.com": ["224.0.0.1"], "zero.example.com": ["0.0.0.0"], "localhost": ["127.0.0.1", "::1"],
}  # fmt: skip


def _resolve(host, port):
    if host not in HOSTS:
        raise OSError("nx")
    return HOSTS[host]


@pytest.fixture
def ng(monkeypatch):
    cfg = {
        "OUTBOUND_ALLOWED_HOSTS": "*.example.com, 2130706433, 0177.0.0.1, 127.0.0.1, localhost, [::1], 169.254.169.254",
        "OUTBOUND_ALLOW_PRIVATE": False,
    }
    monkeypatch.setattr(netguard, "_cfg", lambda k: cfg[k])
    monkeypatch.setattr(netguard, "resolver", _resolve)
    return cfg


async def refused(url, *frag, **kw):
    with pytest.raises(NetguardError) as e:
        await netguard.fetch(url, purpose="t", **kw)
    for f in frag:
        assert f in str(e.value), str(e.value)


@pytest.mark.parametrize(
    "url",
    [
        "https://127.0.0.1/", "https://localhost/", "https://[::1]/", "https://169.254.169.254/latest/meta-data/",
        "https://2130706433/", "https://0177.0.0.1/", "https://evil.example.com/", "https://meta.example.com/",
        "https://v6.example.com/", "https://mc.example.com/", "https://zero.example.com/",
    ],
)  # fmt: skip
async def test_always_blocked(ng, url):
    ng["OUTBOUND_ALLOW_PRIVATE"] = True  # even with private networks allowed
    await refused(url, "never allowed")


async def test_empty_allowlist_and_unlisted(ng):
    ng["OUTBOUND_ALLOWED_HOSTS"] = ""
    await refused("https://dav.example.com/", "admin must add")
    ng["OUTBOUND_ALLOWED_HOSTS"] = "other.org"
    await refused("https://dav.example.com/", "not on the admin")
    ng["OUTBOUND_ALLOWED_HOSTS"] = "dav.example.com:8443"
    await refused("https://dav.example.com/", "not on the admin")  # port mismatch


async def test_plain_http_needs_explicit_entry(ng):
    await refused("http://dav.example.com/", "not on the admin")


async def test_private_refused_by_default_and_opt_in(ng):
    for h in ("lan.example.com", "ula.example.com", "cg.example.com", "mixed.example.com"):
        await refused(f"https://{h}/", "private")
    ng["OUTBOUND_ALLOW_PRIVATE"] = True
    assert await netguard.check_host("lan.example.com", 443, "t") == ["192.168.1.10"]
    assert await netguard.check_host("cg.example.com", 443, "t") == ["100.64.0.9"]
    assert await netguard.check_host("ula.example.com", 443, "t") == ["fd00::5"]


async def test_check_host_public(ng):
    assert await netguard.check_host("dav.example.com", 443, "ldap") == ["93.184.216.34"]
    with pytest.raises(NetguardError, match="resolve"):
        await netguard.check_host("nx.example.com", 443, "ldap")


# ---- fetch against a local server -----------------------------------------------------------------------------


@pytest.fixture
async def server(ng, monkeypatch):
    routes: dict = {}
    seen: list = []

    async def handle(reader, writer):
        head = await reader.readuntil(b"\r\n\r\n")
        seen.append(head.decode())
        path = head.split(b"\r\n")[0].decode().split()[1]
        status, hdrs, body = routes.get(path, lambda: (404, {}, b""))()
        out = f"HTTP/1.1 {status} X\r\n" + "".join(f"{k}: {v}\r\n" for k, v in hdrs.items())
        if "Transfer-Encoding" not in hdrs:
            out += f"Content-Length: {len(body)}\r\n"
        writer.write(out.encode() + b"\r\n" + body)
        await writer.drain()
        writer.close()

    srv = await asyncio.start_server(handle, "127.0.0.1", 0)
    port = srv.sockets[0].getsockname()[1]
    connects = []

    async def fake_open(ip, p, host, tls, ca):
        connects.append((ip, p, host, tls))
        return await asyncio.open_connection("127.0.0.1", port)

    monkeypatch.setattr(netguard, "_open_connection", fake_open)
    ng["OUTBOUND_ALLOWED_HOSTS"] += ", http://dav.example.com"
    yield routes, seen, connects
    srv.close()


async def test_fetch_pins_vetted_ip_and_sets_host(server):
    routes, seen, connects = server
    routes["/x"] = lambda: (200, {}, b"hello")
    r = await netguard.fetch("https://dav.example.com/x", purpose="t", headers={"Authorization": "Basic abc"})
    assert r.status == 200 and r.body == b"hello"
    assert connects == [("93.184.216.34", 443, "dav.example.com", True)]  # the vetted IP, SNI = the name
    assert "Host: dav.example.com" in seen[0] and "Authorization: Basic abc" in seen[0]
    assert "Accept-Encoding" not in seen[0]


async def test_rebinding_second_lookup_never_happens(server, monkeypatch):
    routes, _, connects = server
    routes["/x"] = lambda: (200, {}, b"ok")
    calls = []

    def flip(h, p):
        calls.append(h)
        return ["93.184.216.34"] if len(calls) == 1 else ["127.0.0.1"]

    monkeypatch.setattr(netguard, "resolver", flip)
    await netguard.fetch("https://dav.example.com/x", purpose="t")
    assert calls == ["dav.example.com"] and connects[0][0] == "93.184.216.34"


async def test_redirect_followed_same_origin_and_limit(server):
    routes, _, _ = server
    routes["/a"] = lambda: (302, {"Location": "/b"}, b"")
    routes["/b"] = lambda: (200, {}, b"done")
    assert (await netguard.fetch("https://dav.example.com/a", purpose="t")).body == b"done"
    for i in range(6):
        routes[f"/l{i}"] = lambda i=i: (302, {"Location": f"/l{i + 1}"}, b"")
    await refused("https://dav.example.com/l0", "too many redirects")


async def test_redirect_to_loopback_and_other_origin_and_downgrade(server):
    routes, _, _ = server
    routes["/r1"] = lambda: (302, {"Location": "https://127.0.0.1/admin"}, b"")
    routes["/r2"] = lambda: (302, {"Location": "https://lan.example.com/"}, b"")
    routes["/r3"] = lambda: (302, {"Location": "http://dav.example.com/"}, b"")
    routes["/r4"] = lambda: (302, {"Location": "https://dav.example.com:8443/"}, b"")
    await refused("https://dav.example.com/r1", "another server")
    await refused("https://dav.example.com/r2", "another server")
    await refused("https://dav.example.com/r3", "https to http")
    await refused("https://dav.example.com/r4", "another server")


async def test_same_origin_redirect_is_revetted(server, monkeypatch):
    routes, _, _ = server
    routes["/a"] = lambda: (302, {"Location": "/b"}, b"")
    n = []

    def flip(h, p):
        n.append(1)
        return ["93.184.216.34"] if len(n) == 1 else ["10.0.0.1"]

    monkeypatch.setattr(netguard, "resolver", flip)
    await refused("https://dav.example.com/a", "private")


async def test_size_caps(server):
    routes, _, _ = server
    routes["/big"] = lambda: (200, {}, b"x" * 100)
    routes["/chunk"] = lambda: (200, {"Transfer-Encoding": "chunked"}, b"64\r\n" + b"x" * 100 + b"\r\n0\r\n\r\n")
    await refused("https://dav.example.com/big", "larger than 50", max_bytes=50)
    await refused("https://dav.example.com/chunk", "larger than 50", max_bytes=50)
    r = await netguard.fetch("https://dav.example.com/chunk", purpose="t", max_bytes=500)
    assert len(r.body) == 100


async def test_plain_http_allowed_when_listed(server):
    routes, _, connects = server
    routes["/p"] = lambda: (200, {}, b"p")
    assert (await netguard.fetch("http://dav.example.com/p", purpose="t")).body == b"p"
    assert connects[-1][3] is False


async def test_url_credentials_and_timeout(server, monkeypatch):
    await refused("https://u:p@dav.example.com/", "credentials")

    async def slow(*a):
        await asyncio.sleep(5)

    monkeypatch.setattr(netguard, "_open_connection", slow)
    await refused("https://dav.example.com/", "too long", timeout=0.1)


async def test_303_for_a_request_with_a_body_and_1xx_are_refused(server):
    routes, _, _ = server
    routes["/see"] = lambda: (303, {"Location": "/other"}, b"")
    routes["/other"] = lambda: (200, {}, b"ok")
    await refused("https://dav.example.com/see", "303", method="POST", body=b"x")
    assert (await netguard.fetch("https://dav.example.com/see", purpose="t")).body == b"ok"  # GET still follows
    routes["/cont"] = lambda: (100, {}, b"")
    await refused("https://dav.example.com/cont", "interim")


async def test_per_call_allowlist_and_no_redirects(server, monkeypatch):
    routes, _, _ = server
    routes["/r"] = lambda: (302, {"Location": "/b"}, b"")
    r = await netguard.fetch("https://dav.example.com/r", purpose="t", follow_redirects=False)
    assert r.status == 302
    with pytest.raises(netguard.NetguardError, match="not on the admin"):
        await netguard.fetch("https://dav.example.com/r", purpose="t", allowed="push.example.org")
    monkeypatch.setattr(netguard, "resolver", lambda h, p: ["10.0.0.1"])
    monkeypatch.setenv("OUTBOUND_ALLOW_PRIVATE", "1")
    with pytest.raises(netguard.NetguardError, match="private"):
        await netguard.fetch("https://dav.example.com/r", purpose="t", allow_private=False)
