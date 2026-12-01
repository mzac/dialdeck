"""Run Asterisk as a supervised child process and keep its config in sync with the database.

Asterisk's config dir lives under ASTERISK_RUN_DIR (in /tmp, not /data): it holds
decrypted SIP passwords, so it is regenerated on every start and never persisted.
"""

import asyncio
import logging
import os
import pty
import re
import secrets
import shutil
import socket
import subprocess
import time
from urllib.parse import unquote
from pathlib import Path

from .. import config, settings
from ..logbuffer import buffer as logbuffer
from . import ami
from .render import (
    MAILBOX_CONTEXT,
    WEB_RTP_TIMEOUT,
    WEB_RTP_TIMEOUT_HOLD,
    ProfileConf,
    Runtime,
    Screening,
    render_base,
    render_profiles,
    validate_rules,
)

log = logging.getLogger("dialdeck.asterisk")

_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
# On Alpine (musl) Asterisk can't read the nameservers from /etc/resolv.conf (it asks the glibc resolver state), and it
# logs this at ERROR level when /etc/resolv.conf only lists a loopback resolver (Docker's 127.0.0.11, node-local DNS).
# pjsip then falls back to the system resolver (getaddrinfo): hostnames with A/AAAA records work, SRV/NAPTR lookups
# do not (loading res_resolver_unbound does not change that: pjsip never gets nameservers). DialDeck therefore looks up
# SRV records itself for a bare domain with no port (backend/sipsrv.py) and sets the account's outbound proxy.
# Show it as a NOTICE.
_HARMLESS_ERRORS = ("system_create_resolver_and_set_nameservers",)


def _soften(text: str) -> str:
    if "ERROR[" in text and any(k in text for k in _HARMLESS_ERRORS):
        return (
            text.replace("ERROR[", "NOTICE[", 1)
            + " (A/AAAA lookups work through the system resolver; Asterisk's own SRV/NAPTR lookups are unavailable, DialDeck resolves SRV for accounts with a domain server and no port, see Settings > Connection status)"
        )
    return text


_VERBOSE_LINE = re.compile(r"^\s*(==|--)\s")  # call steps ("  -- Executing ..."); the rest repeats what stdout has


def _local_ips() -> tuple[str, ...]:
    ips: set[str] = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    try:  # the address used for the default route
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))
            ips.add(s.getsockname()[0])
    except OSError:
        pass
    ips.discard("127.0.0.1")
    return tuple(sorted(ips))


def _local_nets() -> tuple[str, ...]:
    """IPv4 subnets of the container's interfaces, from `ip -o -4 addr`."""
    import ipaddress
    import subprocess

    try:
        out = subprocess.run(["ip", "-o", "-4", "addr"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return ()
    nets = set()
    for line in out.splitlines():
        parts = line.split()
        if "inet" in parts:
            iface = ipaddress.ip_interface(parts[parts.index("inet") + 1])
            if not iface.ip.is_loopback:
                nets.add(str(iface.network))
    return tuple(sorted(nets))


# `pjsip show channelstats` row: [BridgeId] ChannelId UpTime Codec RxCount ... (the first stream = audio). Asterisk prints
# counts above 100000 as thousands with a "K" suffix ("102K", format %6u%s).
_STATS_ROW = re.compile(r"^\s*(?:([0-9a-f]{8})\s+)?(p(\d+)-web-[0-9a-f]+)\s+\S+\s+\S+\s+(\d+)(K?)\s", re.M)
REAP_INTERVAL = 15


def silent_web_legs(
    stats: str, video_pids: set[int], seen: dict[str, tuple[int, float]], held: set[str], now: float
) -> list[str]:
    """Browser legs of video profiles whose audio stopped arriving: the stand-in for Asterisk's rtp_timeout there.

    `seen` maps channel -> (audio packets received, when that number last changed) and is updated in place; channels
    that are gone are dropped from it. Only bridged (answered) channels count. `held` = channels on hold (longer limit).
    """
    out: list[str] = []
    live: set[str] = set()
    for m in _STATS_ROW.finditer(stats):
        bridge, chan, pid, rx = m[1], m[2], int(m[3]), int(m[4]) * (1000 if m[5] else 1)
        if not bridge or pid not in video_pids:
            continue
        live.add(chan)
        last = seen.get(chan)
        if last is None or last[0] != rx:
            seen[chan] = (rx, now)
            continue
        limit = WEB_RTP_TIMEOUT_HOLD if f"PJSIP/{chan}" in held else WEB_RTP_TIMEOUT
        if now - last[1] >= limit:
            out.append(chan)
    for chan in list(seen):
        if chan not in live:
            del seen[chan]
    return out


def _stun_host(url: str) -> str:
    # "stun:stun.example.com:3478" → "stun.example.com:3478"
    return url.split(":", 1)[1] if url.startswith("stun:") else ""


class AsteriskManager:
    def __init__(self) -> None:
        self.run_dir: Path = config.ASTERISK_RUN_DIR
        self.etc = self.run_dir / "etc"
        self.conf_file = self.etc / "asterisk.conf"
        self.ami_secret = secrets.token_urlsafe(24)
        self.proc: asyncio.subprocess.Process | None = None
        self._task: asyncio.Task | None = None
        self._lock = asyncio.Lock()  # serialise config writes + reloads
        self._stopping = False
        self._restart_requested_run = False
        self._restart_requested = False
        self.last_error: str = ""
        self.on_incoming_offline = None  # async (profile_id, caller_num, caller_name, uid) -> None
        self.on_event = None  # async (event dict) -> None, for every user event
        self._bg: set[asyncio.Task] = set()
        self.mwi: dict[str, tuple[int, int]] = {}  # "pN@dialdeck" -> (new, old), from AMI MessageWaiting events
        # History events (Start/End of a call) must be handled in order: one consumer drains this queue.
        self._event_queue: asyncio.Queue[dict[str, str]] = asyncio.Queue()
        self._consumer_task: asyncio.Task | None = None
        self._events_task: asyncio.Task | None = None
        self._verbose_task: asyncio.Task | None = None
        self._console: subprocess.Popen | None = None
        self._console_fd = -1
        self._console_buf = b""
        self._video_pids: set[int] = set()  # profiles with video on: no Asterisk rtp_timeout, reaped by _reap_silent
        self._rx_seen: dict[str, tuple[int, float]] = {}
        self._held: set[str] = set()  # "PJSIP/pN-web-..." channels on hold (AMI Hold/Unhold)
        self._reap_task: asyncio.Task | None = None
        self._verbose_until = 0.0  # time.monotonic() deadline of the admin's temporary verbose mode (0 = off)
        self._verbose_sip = False

    # ---- files ---------------------------------------------------------------------

    def _write(self, name: str, content: str) -> None:
        path = self.etc / name
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(content)
        tmp.chmod(0o600)
        os.replace(tmp, path)  # atomic

    def _runtime(self, verbose_level: int = 0) -> Runtime:
        """Base-config inputs, read from the live settings every time (never cached)."""
        return Runtime(
            run_dir=self.run_dir,
            sip_port=config.SIP_PORT,
            rtp_start=config.RTP_START,
            rtp_end=config.RTP_END,
            ami_secret=self.ami_secret,
            external_ip=config.EXTERNAL_IP,
            local_ips=_local_ips(),
            local_nets=_local_nets(),
            stun_host=_stun_host(config.STUN_URL),
            http_port=config.ASTERISK_HTTP_PORT,
            ami_port=config.ASTERISK_AMI_PORT,
            debug=config.LOG_LEVEL == "DEBUG",
            verbose_level=verbose_level,
        )

    def prepare(self, profiles: list[ProfileConf]) -> None:
        if self.run_dir.exists():
            shutil.rmtree(self.run_dir)
        for sub in ("etc", "db", "spool", "run", "log"):
            (self.run_dir / sub).mkdir(parents=True, mode=0o700)
        rt = self._runtime()
        self._video_pids = {p.id for p in profiles if p.video}
        for name, content in {**render_base(rt), **render_profiles(profiles)}.items():
            self._write(name, content)

    # ---- process -------------------------------------------------------------------

    async def _with_rules(self, profiles: list[ProfileConf]) -> list[ProfileConf]:
        """Attach each profile's saved dialing rules (an unreadable/invalid row just means "no rules")."""
        import json
        from dataclasses import replace

        from sqlalchemy import select

        from .. import database
        from ..models import ProfileSettings, SipProfile
        from ..models_screening import load_screening

        async with database.SessionLocal() as db:
            # owner must match: SQLite can reuse a deleted profile's id, and stale rules must not follow it
            q = select(ProfileSettings.profile_id, ProfileSettings.dial_rules_json).join(
                SipProfile,
                (SipProfile.id == ProfileSettings.profile_id)
                & (
                    SipProfile.owner_id
                    == ProfileSettings.owner_id  # owner-only: settings row vs its profile's owner (stale ids)
                ),  # owner-only: pairs a settings row with its profile's owner (stale ids)
            )
            rows = {pid: js for pid, js in (await db.execute(q)).all()}
            # call screening is per owner and rendered into each of that owner's profiles only
            owners = {
                pid: oid
                for pid, oid in (
                    await db.execute(
                        select(SipProfile.id, SipProfile.owner_id).where(SipProfile.id.in_([p.id for p in profiles]))
                    )
                ).all()
            }
            try:
                screening = await load_screening(db, set(owners.values()))
            except Exception:  # noqa: BLE001  (never block a config reload on screening)
                log.exception("could not load call screening rules")
                screening = {}
        out = []
        for p in profiles:
            try:
                rules = validate_rules(json.loads(rows.get(p.id) or "null"))
            except ValueError:
                log.warning("profile %s: ignoring invalid dial rules", p.id)
                rules = validate_rules(None)
            out.append(replace(p, dial_rules=rules, screening=screening.get(owners.get(p.id), Screening())))
        return out

    async def start(self, profiles: list[ProfileConf]) -> None:
        self.prepare(await self._with_rules(profiles))
        self._task = asyncio.create_task(self._supervise())
        self._events_task = asyncio.create_task(self._listen())
        self._consumer_task = asyncio.create_task(self._consume_events())
        self._reap_task = asyncio.create_task(self._reap_silent())

    async def _reap_silent(self) -> None:
        """Hang up answered browser legs of video profiles whose audio stopped (dead browser, no BYE): see render.py."""
        while not self._stopping:
            await asyncio.sleep(REAP_INTERVAL)
            if not self._video_pids or not (self.proc and self.proc.returncode is None):
                self._rx_seen.clear()
                continue
            try:
                stats = await self.cli("pjsip show channelstats", timeout=5)
                for chan in silent_web_legs(stats, self._video_pids, self._rx_seen, self._held, time.monotonic()):
                    log.warning("hanging up %s: no audio from the browser for %s s", chan, WEB_RTP_TIMEOUT)
                    self._rx_seen.pop(chan, None)
                    await self.hangup_channel(f"PJSIP/{chan}", cause=44)  # like Asterisk's own rtp_timeout
            except Exception:  # noqa: BLE001  (never let the reaper die)
                log.exception("dead-call reaper failed")

    async def _consume_events(self) -> None:
        while True:
            ev = await self._event_queue.get()
            try:
                if self.on_event:
                    await self.on_event(ev)
            except Exception:  # noqa: BLE001
                log.exception("event handler failed")

    async def _listen(self) -> None:
        """Long-lived AMI connection for dialplan UserEvents (incoming call while offline → push)."""
        while not self._stopping:
            try:
                async for ev in ami.events(self.ami_secret):
                    if ev.get("Event") in ("Hold", "Unhold", "Hangup") and "-web-" in ev.get("Channel", ""):
                        (self._held.add if ev["Event"] == "Hold" else self._held.discard)(ev["Channel"])
                        continue
                    if ev.get("Event") == "MessageWaiting":
                        self._on_mwi(ev)
                        continue
                    if ev.get("Event") == "UserEvent" and not self.trusted_user_event(ev):
                        log.warning("dropped a malformed or forged AMI UserEvent: %r", ev.get("UserEvent"))
                        continue
                    is_user = ev.get("Event") == "UserEvent"
                    if self.on_event and ((is_user and ev.get("UserEvent")) or self._is_wait_bridge(ev)):
                        self._event_queue.put_nowait(ev)
                    if is_user and ev.get("UserEvent") == "DialDeckIncomingOffline" and self.on_incoming_offline:
                        try:
                            pid = int(ev.get("Profile", "0"))
                        except ValueError:
                            continue
                        uid = unquote(ev.get("Uniqueid", ""))[:64]
                        from .. import push

                        push.begin_ringing(uid)  # later "missed"/"ended" pushes wait for this ringing push
                        t = asyncio.create_task(
                            self.on_incoming_offline(
                                pid, unquote(ev.get("CallerNum", "")), unquote(ev.get("CallerName", "")), uid
                            )
                        )
                        self._bg.add(t)  # push events are independent of each other; keep a reference
                        t.add_done_callback(self._bg.discard)
            except (OSError, ami.AMIError, asyncio.IncompleteReadError):
                pass
            await asyncio.sleep(2)  # Asterisk starting/restarting

    @staticmethod
    def trusted_user_event(ev: dict[str, str]) -> bool:
        """A UserEvent is only believed when no header appears twice (caller-controlled text that smuggled CR/LF into
        CallerIDNum/Name would repeat `UserEvent:`/`Profile:`) and its `Profile` is the profile whose channel raised it:
        `Channel:` is written by Asterisk before any caller-supplied value, so it cannot be overridden."""
        if ev.get(ami.DUPLICATE_KEY):
            return False
        m = re.match(r"PJSIP/p(\d+)-(?:up|web)-", ev.get("Channel", ""))
        return bool(m) and m.group(1) == ev.get("Profile", "")

    @staticmethod
    def _is_wait_bridge(ev: dict[str, str]) -> bool:
        """BridgeEnter of a call that is waiting for a phone to wake up = somebody answered it."""
        if ev.get("Event") != "BridgeEnter":
            return False
        from .. import push

        return ev.get("Uniqueid", "") in push.offline_waits

    def forget_profile(self, pid: int) -> None:
        """The account was deleted: its voicemail counts must not follow a reused profile id."""
        self.mwi.pop(f"p{pid}@{MAILBOX_CONTEXT}", None)

    def _on_mwi(self, ev: dict[str, str]) -> None:
        mailbox = ev.get("Mailbox", "")
        if not mailbox.endswith("@" + MAILBOX_CONTEXT):
            return
        try:
            self.mwi[mailbox] = (max(int(ev.get("New", "0")), 0), max(int(ev.get("Old", "0")), 0))
        except ValueError:
            pass

    async def hangup_channel(self, channel: str, cause: int = 21) -> bool:
        """AMI Hangup of one channel (used to decline a call that is waiting for a phone to wake up)."""
        reply = await ami.command(self.ami_secret, {"Action": "Hangup", "Channel": channel, "Cause": str(cause)})
        return reply.get("Response") == "Success"

    async def _supervise(self) -> None:
        backoff = 1
        while not self._stopping:
            log.info("starting Asterisk")
            self._restart_requested_run = self._restart_requested
            self._reset_verbose()  # a (re)start comes up with the normal log levels
            if self._restart_requested:  # started with the files apply_runtime() wrote: nothing is pending any more
                self._restart_requested = False
                settings.clear_pending()
            self.proc = await asyncio.create_subprocess_exec(
                "asterisk", "-f", "-n", "-C", str(self.conf_file),
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
            )  # fmt: skip
            started = time.monotonic()
            requested = self._restart_requested_run
            assert self.proc.stdout
            async for line in self.proc.stdout:
                text = _soften(line.decode(errors="replace").rstrip())
                if text:
                    logbuffer.add_asterisk(text)
                    log.info("%s", text, extra={"asterisk_line": True})
            code = await self.proc.wait()
            if self._stopping:
                break
            if requested or time.monotonic() - started > 60:
                backoff = 1  # a healthy run or a deliberate restart: don't keep the penalty of an old crash loop
            log.error("Asterisk exited with code %s; restarting in %ss", code, backoff)
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 30)

    async def stop(self) -> None:
        self._stopping = True
        if self.proc and self.proc.returncode is None:
            # Unregister from PBXs first, so restarts don't leave stale contacts behind
            # (PBXs with a contact limit would otherwise refuse the next registration).
            try:
                await self.cli("pjsip send unregister *all", timeout=3)
                await asyncio.sleep(1.5)
            except Exception:  # noqa: BLE001
                pass
            self.proc.terminate()
            try:
                await asyncio.wait_for(self.proc.wait(), 10)
            except TimeoutError:
                self.proc.kill()
        self._close_console()
        for task in (self._task, self._events_task, self._consumer_task, self._verbose_task, self._reap_task):
            if task:
                task.cancel()

    async def cli(self, command: str, timeout: float = 10) -> str:
        """Run an Asterisk CLI command through the local control socket."""
        proc = await asyncio.create_subprocess_exec(
            "asterisk", "-C", str(self.conf_file), "-rx", command,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        )  # fmt: skip
        try:
            out, _ = await asyncio.wait_for(proc.communicate(), timeout)
        except TimeoutError:
            proc.kill()  # never leave a hung `asterisk -rx` behind
            await proc.wait()
            raise
        if proc.returncode != 0:
            raise RuntimeError(out.decode(errors="replace").strip() or f"asterisk -rx exited {proc.returncode}")
        return out.decode(errors="replace")

    # ---- temporary verbose logging (admin log viewer) -----------------------------------------------

    def verbose_status(self) -> dict:
        left = max(0, int(self._verbose_until - time.monotonic())) if self._verbose_until else 0
        return {"active": left > 0, "remaining_seconds": left, "sip": self._verbose_sip and left > 0}

    def _reset_verbose(self) -> None:
        """Forget the temporary mode and put the normal logger.conf back on disk (Asterisk reads it at start)."""
        if self._verbose_task and self._verbose_task is not asyncio.current_task():
            self._verbose_task.cancel()
        self._verbose_task = None
        self._close_console()
        if self._verbose_until and self.etc.exists():
            self._write("logger.conf", render_base(self._runtime())["logger.conf"])
        self._verbose_until = 0.0
        self._verbose_sip = False

    async def _apply_logger(self, verbose_level: int) -> None:
        """Console channel verbosity: rewrite logger.conf (`verbose(3)` is a per-channel level) and reload the logger.

        `core set verbose` over `asterisk -rx` only changes that short-lived remote console, not the stdout we read.
        """
        self._write("logger.conf", render_base(self._runtime(verbose_level))["logger.conf"])
        await self.cli("logger reload")

    def _open_console(self) -> None:
        """Attach a remote console at verbosity 3 and feed its call-step lines into the log buffer.

        The foreground `asterisk -f` process only prints at its root verbosity (0 here) and a logger.conf `verbose(3)`
        does not raise it, but a remote console has its own level. It needs a pty to print anything.
        """
        self._close_console()
        master, slave = pty.openpty()
        try:
            self._console = subprocess.Popen(
                ["asterisk", "-C", str(self.conf_file), "-rvvv"],
                stdin=slave, stdout=slave, stderr=slave, close_fds=True, start_new_session=True,
            )  # fmt: skip
        finally:
            os.close(slave)
        os.set_blocking(master, False)
        self._console_fd = master
        self._console_buf = b""
        asyncio.get_running_loop().add_reader(master, self._read_console)

    def _read_console(self) -> None:
        try:
            data = os.read(self._console_fd, 65536)
        except BlockingIOError:
            return
        except OSError:
            data = b""
        if not data:
            self._close_console()
            return
        self._console_buf += data
        *lines, self._console_buf = re.split(rb"[\r\n]+", self._console_buf)
        for raw in lines:
            text = _ANSI.sub("", raw.decode(errors="replace")).rstrip()
            if text and _VERBOSE_LINE.match(text):
                logbuffer.add_asterisk(text)

    def _close_console(self) -> None:
        if self._console_fd >= 0:
            try:
                asyncio.get_running_loop().remove_reader(self._console_fd)
            except Exception:  # noqa: BLE001
                pass
            try:
                os.close(self._console_fd)
            except OSError:
                pass
            self._console_fd = -1
        if self._console:
            if self._console.poll() is None:
                self._console.kill()
            self._console.wait()
            self._console = None

    async def start_verbose(self, minutes: int, sip: bool = False) -> dict:
        async with self._lock:
            if not (self.proc and self.proc.returncode is None):
                raise RuntimeError("Phone server is not running")
            was_sip = self._verbose_sip and self._verbose_until > 0
            self._open_console()
            await self._apply_logger(3)
            if sip:
                await self.cli("pjsip set logger on")
            elif was_sip:
                await self.cli("pjsip set logger off")
            self._verbose_sip = sip
            self._verbose_until = time.monotonic() + minutes * 60
            if self._verbose_task:
                self._verbose_task.cancel()
            self._verbose_task = asyncio.create_task(self._verbose_timer(minutes * 60))
        return self.verbose_status()

    async def _verbose_timer(self, seconds: float) -> None:
        await asyncio.sleep(seconds)
        await self.stop_verbose(_from_timer=True)

    async def stop_verbose(self, _from_timer: bool = False) -> dict:
        """Restore the normal log levels (idempotent)."""
        async with self._lock:
            if not self._verbose_until:
                return self.verbose_status()
            sip = self._verbose_sip
            task = self._verbose_task
            self._verbose_until = 0.0
            self._verbose_sip = False
            self._verbose_task = None
            self._close_console()
            if task and not _from_timer:
                task.cancel()
            try:
                if self.proc and self.proc.returncode is None:
                    if sip:
                        await self.cli("pjsip set logger off")
                    await self._apply_logger(0)
                else:
                    self._write("logger.conf", render_base(self._runtime())["logger.conf"])
            except Exception:  # noqa: BLE001
                log.exception("could not restore the Asterisk log levels")
        return self.verbose_status()

    # ---- sync ----------------------------------------------------------------------

    async def apply_profiles(self, profiles: list[ProfileConf]) -> None:
        """Rewrite per-profile config and reload PJSIP + dialplan. Keeps the old files on failure."""
        profiles = await self._with_rules(profiles)
        async with self._lock:
            files = render_profiles(profiles)
            self._video_pids = {p.id for p in profiles if p.video}
            backups = {n: (self.etc / n).read_text() for n in files if (self.etc / n).exists()}
            try:
                for name, content in files.items():
                    self._write(name, content)
                if self.proc and self.proc.returncode is None:
                    await self.cli("module reload res_pjsip.so")
                    await self.cli("dialplan reload")
                self.last_error = ""
            except Exception as exc:  # noqa: BLE001
                self.last_error = str(exc)
                log.error("config reload failed, restoring previous config: %s", exc)
                for name, content in backups.items():
                    self._write(name, content)
                try:  # make the running Asterisk match the restored files again
                    await self.cli("module reload res_pjsip.so")
                    await self.cli("dialplan reload")
                except Exception:  # noqa: BLE001
                    pass
                raise

    # ---- settings changes (Admin Settings page) -----------------------------------------------------

    async def active_calls(self) -> int:
        """Number of calls in progress ("core show channels count"); 0 when Asterisk isn't reachable."""
        if not (self.proc and self.proc.returncode is None):
            return 0
        try:
            out = await self.cli("core show channels count", timeout=5)
        except Exception:  # noqa: BLE001
            return 0
        import re

        m = re.search(r"(\d+) active call", out)
        return int(m.group(1)) if m else 0

    async def apply_runtime(self, kind: str, when_idle: bool = True) -> str:
        """Apply pending settings. `kind`: "rtp_reload" (new calls only) or "asterisk_restart".

        Base files (pjsip.conf transports, rtp.conf) are re-rendered atomically; the old copies come back if the
        reload fails. A restart never cuts live calls unless when_idle is False: "core stop when convenient" lets
        Asterisk itself wait until the last call ends, then the supervisor starts it with the new files.
        Returns "reloaded", "restarting" or "restart_pending".
        """
        async with self._lock:
            files = render_base(self._runtime())
            backups = {n: (self.etc / n).read_text() for n in files if (self.etc / n).exists()}
            for name, content in files.items():
                self._write(name, content)
            running = bool(self.proc and self.proc.returncode is None)
            if kind == "rtp_reload":
                try:
                    if running:
                        await self.cli("module reload res_rtp_asterisk.so")
                except Exception:  # noqa: BLE001
                    for name, content in backups.items():
                        self._write(name, content)
                    raise
                settings.clear_pending()
                return "reloaded"
            if not running:
                settings.clear_pending()  # nothing to restart: it starts with the new files
                return "restarting"
            self._restart_requested = True
            if when_idle:
                try:
                    await self.cli("core stop when convenient", timeout=3)
                except TimeoutError:  # the command blocks while calls are up; the shutdown stays armed in Asterisk
                    return "restart_pending"
                return "restart_pending" if await self.active_calls() else "restarting"
            try:  # unregister first, so a PBX with a contact limit does not refuse the next registration
                await self.cli("pjsip send unregister *all", timeout=3)
                await asyncio.sleep(1.5)
            except Exception:  # noqa: BLE001
                pass
            await self.cli("core stop now")
            return "restarting"

    async def cancel_restart(self) -> None:
        """Disarm a pending "restart when calls end" (core abort shutdown). The settings stay pending."""
        async with self._lock:
            self._restart_requested = False
            if self.proc and self.proc.returncode is None:
                await self.cli("core abort shutdown", timeout=5)

    # ---- status --------------------------------------------------------------------

    async def status(self) -> dict:
        """Upstream registration states and registered browser endpoints, from AMI."""
        result = {"asterisk": "down", "upstream": {}, "browsers": {}}
        if not (self.proc and self.proc.returncode is None):
            return result
        try:
            regs = await ami.action(self.ami_secret, "PJSIPShowRegistrationsOutbound", "OutboundRegistrationDetail")
            contacts = await ami.action(self.ami_secret, "PJSIPShowContacts", "ContactList")
        except (OSError, TimeoutError, ami.AMIError) as exc:
            result["asterisk"] = "starting"
            result["error"] = str(exc)
            return result
        result["asterisk"] = "up"
        for ev in regs:
            result["upstream"][ev.get("ObjectName", "")] = ev.get("Status", "Unknown")
        for ev in contacts:
            ep = ev.get("Endpoint", "")
            if ep.endswith("-web"):
                result["browsers"][ep] = result["browsers"].get(ep, 0) + 1
        return result


asterisk = AsteriskManager()
