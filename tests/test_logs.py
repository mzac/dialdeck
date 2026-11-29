import asyncio
import logging

import pytest

from backend import logbuffer
from backend.api import logs as logs_api
from backend.asterisk.manager import AsteriskManager
from backend.logbuffer import LogBuffer, scrub


@pytest.mark.parametrize(
    "line,secret",
    [
        ('Authorization: Digest username="p1", realm="x", nonce="abc123", response="deadbeef"', "deadbeef"),
        ("Proxy-Authorization: Digest username=u, response=cafe", "cafe"),
        ('WWW-Authenticate: Digest realm="pbx", nonce="n0nce99"', "n0nce99"),
        ("Contact line password=hunter2 more", "hunter2"),
        ('secret = "s3cret value"', "s3cret value"),
        ("Action: Login\r\nSecret: AMIsecret99", "AMIsecret99"),
        ("ami_secret=zzzTOP", "zzzTOP"),
        ("Cookie: dialdeck_session=abc.def.ghi; other=1", "abc.def.ghi"),
        ("Set-Cookie: session=topsecretcookie; HttpOnly", "topsecretcookie"),
        ("got header Bearer abcdef123456.xyz", "abcdef123456"),
        ('digest nonce="zz11", cnonce="yy22", response="ww33"', "ww33"),
        ("jwt eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.sig_nature", "eyJhbGciOiJIUzI1NiJ9"),
        ("?access_token=tok123456&x=1", "tok123456"),
    ],
)
def test_scrub_removes_secrets(line, secret):
    out = scrub(line)
    assert secret not in out
    assert "[scrubbed]" in out


def test_scrub_keeps_ordinary_lines():
    line = "[2026-11-28 10:00:00] VERBOSE[12][C-1] pbx.c: Executing [s@p1-in:1] Dial(...)"
    assert scrub(line) == line
    assert "Call-ID: 123@host" in scrub("Call-ID: 123@host")


def test_scrub_truncates():
    assert len(scrub("a" * 10000)) == logbuffer.MAX_LINE


def test_buffer_scrubs_before_storing():
    b = LogBuffer(10)
    b.add("app", "INFO", "login password=hunter2")
    assert "hunter2" not in b.query()[0].text


def test_levels_and_continuations():
    b = LogBuffer(10)
    b.add_asterisk("[2026-11-28 10:00:00] WARNING[9][C-1] chan.c: oops")
    b.add_asterisk("<--- Transmitting SIP request (500 bytes) to UDP:1.2.3.4:5060 --->")
    b.add_asterisk("[2026-11-28 10:00:01] VERBOSE[9] pbx.c: hi")
    assert [ln.level for ln in b.query()] == ["WARNING", "WARNING", "VERBOSE"]
    assert [ln.id for ln in b.query(level="warning")] == [1, 2]


def test_ring_and_incremental_ids():
    b = LogBuffer(3)
    for i in range(5):
        b.add("app", "INFO", f"m{i}")
    got = b.query()
    assert [ln.text for ln in got] == ["m2", "m3", "m4"]
    assert [ln.id for ln in got] == [3, 4, 5]
    assert [ln.text for ln in b.query(after_id=3)] == ["m3", "m4"]
    assert b.query(after_id=5) == []
    b.add("asterisk", "NOTICE", "x")
    assert [ln.id for ln in b.query(after_id=5)] == [6]
    assert [ln.text for ln in b.query(source="asterisk")] == ["x"]
    assert [ln.text for ln in b.query(q="M4")] == ["m4"]


def test_handler_feeds_app_lines_but_not_relayed_asterisk():
    logbuffer.install()
    lg = logging.getLogger("dialdeck.testlogs")
    lg.setLevel(logging.INFO)
    lg.error("boom secret=abc")
    lg.info("relayed-from-asterisk", extra={"asterisk_line": True})
    mine = [ln for ln in logbuffer.buffer.query(source="app", q="testlogs")]
    assert len(mine) == 1 and mine[0].level == "ERROR" and "abc" not in mine[0].text
    assert logbuffer.buffer.query(q="relayed-from-asterisk") == []


async def test_admin_only(app, admin, make_user):
    bob = await make_user("bob")
    for path in ("/api/admin/logs", "/api/admin/logs/download", "/api/admin/logs/stream", "/api/admin/logs/verbose"):
        assert (await bob.get(path)).status_code == 403, path
    assert (await bob.post("/api/admin/logs/verbose", json={"minutes": 5})).status_code == 403
    assert (await admin.get("/api/admin/logs")).status_code == 200
    assert (await admin.get("/api/admin/logs/download")).status_code == 200


async def test_after_id_semantics(app, admin):
    logbuffer.buffer.add("app", "INFO", "first-line")
    r = (await admin.get("/api/admin/logs", params={"q": "first-line"})).json()
    assert len(r["lines"]) == 1
    cursor = r["last_id"]
    assert (await admin.get("/api/admin/logs", params={"after_id": cursor, "source": "asterisk"})).json()["lines"] == []
    logbuffer.buffer.add("asterisk", "NOTICE", "second-line")
    logbuffer.buffer.add("asterisk", "DEBUG", "third-line")
    r2 = (await admin.get("/api/admin/logs", params={"after_id": cursor, "source": "asterisk"})).json()
    ids = [ln["id"] for ln in r2["lines"] if "-line" in ln["text"]]
    assert ids == sorted(ids) and ids[0] > cursor and len(ids) == 2
    r3 = (await admin.get("/api/admin/logs", params={"after_id": cursor, "level": "NOTICE", "q": "-line"})).json()
    assert [ln["text"] for ln in r3["lines"]] == ["second-line"]
    assert (await admin.get("/api/admin/logs", params={"level": "bogus"})).status_code == 422
    dl = await admin.get("/api/admin/logs/download")
    assert "second-line" in dl.text and "attachment" in dl.headers["content-disposition"]


async def test_verbose_validation(app, admin):
    assert (await admin.post("/api/admin/logs/verbose", json={"minutes": 0})).status_code == 422
    assert (await admin.post("/api/admin/logs/verbose", json={"minutes": 31})).status_code == 422
    assert (await admin.post("/api/admin/logs/verbose", json={"minutes": 5})).status_code == 409  # Asterisk disabled


class _Req:
    """Just enough Request for the stream generator (httpx's ASGI transport buffers, so it can't test SSE)."""

    def __init__(self, cookie):
        self.cookies = {"dialdeck_session": cookie} if cookie else {}

    async def is_disconnected(self):
        return False


async def test_sse_stream_pushes_and_ends_on_logout(app, admin, monkeypatch):
    from backend.auth import COOKIE_NAME

    monkeypatch.setattr(logs_api, "POLL_SECONDS", 0.05)
    monkeypatch.setattr(logs_api, "RECHECK_SECONDS", 0.1)
    token = admin.cookies.get(COOKIE_NAME)
    assert token
    resp = await logs_api.stream(_Req(token), source="", level="", q="", after_id=None, _=None)
    assert resp.media_type == "text/event-stream"
    it = resp.body_iterator.__aiter__()
    assert "retry" in await asyncio.wait_for(it.__anext__(), 2)
    logbuffer.buffer.add("app", "INFO", "live-one")
    assert "live-one" in await asyncio.wait_for(it.__anext__(), 2)
    assert (await admin.post("/api/auth/logout")).status_code in (200, 204)
    chunk = ""
    while "event: end" not in chunk:
        chunk = await asyncio.wait_for(it.__anext__(), 3)
    with pytest.raises(StopAsyncIteration):
        await asyncio.wait_for(it.__anext__(), 2)


class FakeMgr(AsteriskManager):
    def __init__(self, tmp_path):
        super().__init__()
        self.run_dir = tmp_path
        self.etc = tmp_path / "etc"
        self.etc.mkdir()
        self.calls: list[str] = []

        class P:
            returncode = None

        self.proc = P()

    async def cli(self, command: str, timeout: float = 10) -> str:
        self.calls.append(command)
        return ""

    def _open_console(self) -> None:  # the real one spawns `asterisk -r` on a pty
        self.calls_console = True


def _logger_conf(m):
    return (m.etc / "logger.conf").read_text()


async def test_verbose_stop_restores(tmp_path):
    m = FakeMgr(tmp_path)
    st = await m.start_verbose(1, sip=True)
    assert st["active"] and st["sip"] and 0 < st["remaining_seconds"] <= 60
    assert "verbose(3)" in _logger_conf(m)
    assert m.calls == ["logger reload", "pjsip set logger on"]
    m.calls.clear()
    await m.stop_verbose()
    assert m.calls == ["pjsip set logger off", "logger reload"]
    assert "verbose" not in _logger_conf(m)
    assert not m.verbose_status()["active"]
    await m.stop_verbose()  # idempotent
    assert m.calls == ["pjsip set logger off", "logger reload"]


async def test_verbose_timer_fires(tmp_path):
    m = FakeMgr(tmp_path)
    await m.start_verbose(1)
    m._verbose_task.cancel()
    m._verbose_task = asyncio.create_task(m._verbose_timer(0.05))
    await asyncio.sleep(0.3)
    assert not m.verbose_status()["active"]
    assert "verbose" not in _logger_conf(m)
    assert "pjsip set logger on" not in m.calls


async def test_verbose_restart_resets(tmp_path):
    m = FakeMgr(tmp_path)
    await m.start_verbose(5)
    m._reset_verbose()  # what the supervisor does before every (re)start
    assert not m.verbose_status()["active"]
    assert "verbose" not in _logger_conf(m)


def test_console_lines_only_call_steps(tmp_path):
    from backend.logbuffer import buffer

    m = FakeMgr(tmp_path)
    m._console_fd = -1
    before = buffer.last_id()
    import os

    r, w = os.pipe()
    m._console_fd = r
    os.write(
        w,
        b'\x1b[0K    -- Executing [*7979@p1-out:1] Echo("x") in new stack\r\n[2026-11-28 1] NOTICE[1]: dup\r\n  == Spawn extension\r\npartial',
    )
    m._read_console()
    texts = [ln.text for ln in buffer.query("", "", "", before, 50)]
    assert any("Executing" in t for t in texts) and any("Spawn extension" in t for t in texts)
    assert not any("dup" in t for t in texts) and not any("partial" in t for t in texts)
    os.close(w)
    m._console_fd = -1
    os.close(r)


def test_stdout_handler_scrubs_sip_traces():
    """The container log (stdout) gets the same scrubbing as the in-app viewer."""
    import io

    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(logging.Formatter("%(name)s: %(message)s"))
    logging.getLogger().addHandler(handler)
    try:
        logbuffer.install()  # attaches the scrub filter to every existing root handler
        lg = logging.getLogger("backend.asterisk.manager")
        trace = (
            'REGISTER sip:pbx.example.com SIP/2.0\r\nAuthorization: Digest username="p1", realm="pbx", '
            'nonce="n0nce", uri="sip:pbx", response="deadbeef0123", algorithm=MD5\r\n'
            'WWW-Authenticate: Digest nonce="zz99"'
        )
        lg.warning("%s", trace, extra={"asterisk_line": True})
        lg.warning("login failed password=hunter2 for %s", "alice")
        try:
            raise RuntimeError("boom token=tok123456")
        except RuntimeError:
            lg.exception("failed")
    finally:
        logging.getLogger().removeHandler(handler)
        access = ("1.2.3.4:5", "GET", "/ws-sip?token=abc123def456", "1.1", 200)  # uvicorn's args tuple must survive
        logging.getLogger("uvicorn.access").handlers.append(handler)
        logbuffer.install()
        logging.getLogger("uvicorn.access").info('%s - "%s %s HTTP/%s" %d', *access)
        logging.getLogger("uvicorn.access").handlers.remove(handler)
    out = stream.getvalue()
    assert "abc123def456" not in out and "GET /ws-sip" in out
    for secret in ("deadbeef0123", "n0nce", "zz99", "hunter2", "tok123456"):
        assert secret not in out
    assert "alice" in out and "REGISTER sip:pbx.example.com" in out and "[scrubbed]" in out
