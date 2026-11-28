"""Run Asterisk as a supervised child process and keep its config in sync with the database.

Asterisk's config dir lives under ASTERISK_RUN_DIR (in /tmp, not /data): it holds
decrypted SIP passwords, so it is regenerated on every start and never persisted.
"""

import asyncio
import logging
import os
import secrets
import shutil
import socket
from pathlib import Path

from .. import config
from . import ami
from .render import ProfileConf, Runtime, render_base, render_profiles

log = logging.getLogger("dialdeck.asterisk")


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
        self.last_error: str = ""

    # ---- files ---------------------------------------------------------------------

    def _write(self, name: str, content: str) -> None:
        path = self.etc / name
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(content)
        tmp.chmod(0o600)
        os.replace(tmp, path)  # atomic

    def prepare(self, profiles: list[ProfileConf]) -> None:
        if self.run_dir.exists():
            shutil.rmtree(self.run_dir)
        for sub in ("etc", "db", "spool", "run", "log"):
            (self.run_dir / sub).mkdir(parents=True, mode=0o700)
        rt = Runtime(
            run_dir=self.run_dir,
            sip_port=config.SIP_PORT,
            rtp_start=config.RTP_START,
            rtp_end=config.RTP_END,
            ami_secret=self.ami_secret,
            external_ip=config.EXTERNAL_IP,
            local_ips=_local_ips(),
            stun_host=_stun_host(config.STUN_URL),
            http_port=config.ASTERISK_HTTP_PORT,
            ami_port=config.ASTERISK_AMI_PORT,
            debug=config.LOG_LEVEL == "DEBUG",
        )
        for name, content in {**render_base(rt), **render_profiles(profiles)}.items():
            self._write(name, content)

    # ---- process -------------------------------------------------------------------

    async def start(self, profiles: list[ProfileConf]) -> None:
        self.prepare(profiles)
        self._task = asyncio.create_task(self._supervise())

    async def _supervise(self) -> None:
        backoff = 1
        while not self._stopping:
            log.info("starting Asterisk")
            self.proc = await asyncio.create_subprocess_exec(
                "asterisk", "-f", "-n", "-C", str(self.conf_file),
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
            )  # fmt: skip
            assert self.proc.stdout
            async for line in self.proc.stdout:
                text = line.decode(errors="replace").rstrip()
                if text:
                    log.info("%s", text)
            code = await self.proc.wait()
            if self._stopping:
                break
            log.error("Asterisk exited with code %s; restarting in %ss", code, backoff)
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 30)

    async def stop(self) -> None:
        self._stopping = True
        if self.proc and self.proc.returncode is None:
            self.proc.terminate()
            try:
                await asyncio.wait_for(self.proc.wait(), 10)
            except TimeoutError:
                self.proc.kill()
        if self._task:
            self._task.cancel()

    async def cli(self, command: str, timeout: float = 10) -> str:
        """Run an Asterisk CLI command through the local control socket."""
        proc = await asyncio.create_subprocess_exec(
            "asterisk", "-C", str(self.conf_file), "-rx", command,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        )  # fmt: skip
        out, _ = await asyncio.wait_for(proc.communicate(), timeout)
        if proc.returncode != 0:
            raise RuntimeError(out.decode(errors="replace").strip() or f"asterisk -rx exited {proc.returncode}")
        return out.decode(errors="replace")

    # ---- sync ----------------------------------------------------------------------

    async def apply_profiles(self, profiles: list[ProfileConf]) -> None:
        """Rewrite per-profile config and reload PJSIP + dialplan. Keeps the old files on failure."""
        async with self._lock:
            files = render_profiles(profiles)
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
                raise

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
