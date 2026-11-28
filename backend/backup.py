"""Backup and restore of /data: SQLite (online backup API), secret.key, vapid_private.pem and a manifest."""

import io
import json
import logging
import os
import sqlite3
import tarfile
import tempfile
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from . import config

log = logging.getLogger("dialdeck.backup")

DB_NAME = "dialdeck.db"
FILES = ("secret.key", "vapid_private.pem")
MANIFEST = "manifest.json"
FORMAT = 1


def backup_filename(now: datetime | None = None) -> str:
    return "dialdeck-backup-" + (now or datetime.now()).strftime("%Y%m%d-%H%M") + ".tar.gz"


def create_backup(dest: Path | str, db_path: Path | None = None) -> dict:
    """Write the archive to `dest`. Returns the manifest (includes `warnings`)."""
    data = config.DATA_DIR
    db_path = db_path or data / DB_NAME
    if not db_path.exists():
        raise FileNotFoundError(f"no database at {db_path}")
    warnings = []
    included = [DB_NAME]
    with tempfile.TemporaryDirectory() as tmp:
        snap = Path(tmp) / DB_NAME
        src = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        dst = sqlite3.connect(snap)
        try:
            src.backup(dst)  # consistent even while the app is writing
        finally:
            dst.close()
            src.close()
        for name in FILES:
            if (data / name).exists():
                included.append(name)
        if "secret.key" not in included:
            if os.getenv("SECRET_KEY", "").strip():
                warnings.append(
                    "SECRET_KEY comes from the environment and is NOT in this archive. "
                    "Keep it safe separately: without it saved SIP passwords can't be decrypted."
                )
            else:
                warnings.append("no secret.key found: saved SIP passwords may not be recoverable")
        manifest = {
            "format": FORMAT,
            "app": "dialdeck",
            "version": config.VERSION,
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "files": included,
            "warnings": warnings,
        }
        raw = json.dumps(manifest, indent=2).encode()
        with tarfile.open(dest, "w:gz") as tar:
            info = tarfile.TarInfo(MANIFEST)
            info.size, info.mtime, info.mode = len(raw), int(datetime.now().timestamp()), 0o600
            tar.addfile(info, io.BytesIO(raw))
            tar.add(snap, arcname=DB_NAME, filter=_private)
            for name in included[1:]:
                tar.add(data / name, arcname=name, filter=_private)
    Path(dest).chmod(0o600)
    return manifest


def _private(info: tarfile.TarInfo) -> tarfile.TarInfo:
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    info.mode = 0o600
    return info


def app_running() -> bool:
    """Heuristic: the web port answers /health, or the database is write-locked by someone else."""
    port = os.getenv("PORT", "8000")
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2)
        return True
    except OSError:
        pass
    db = config.DATA_DIR / DB_NAME
    if db.exists():
        try:
            con = sqlite3.connect(db, timeout=0.2)
            try:
                con.execute("BEGIN EXCLUSIVE")
                con.rollback()
            finally:
                con.close()
        except sqlite3.OperationalError:
            return True
    return False


def read_manifest(archive: Path | str) -> dict:
    try:
        with tarfile.open(archive, "r:gz") as tar:
            f = tar.extractfile(MANIFEST)
            manifest = json.load(f) if f else None
    except (tarfile.TarError, OSError, KeyError, ValueError) as exc:
        raise ValueError(f"not a DialDeck backup: {exc}") from exc
    if not isinstance(manifest, dict) or manifest.get("app") != "dialdeck" or manifest.get("format") != FORMAT:
        raise ValueError("not a DialDeck backup (bad manifest)")
    if DB_NAME not in manifest.get("files", []):
        raise ValueError("backup has no database")
    return manifest


def restore_backup(archive: Path | str) -> dict:
    """Validate, then atomically replace the files in DATA_DIR. The app must be stopped."""
    manifest = read_manifest(archive)
    data = config.DATA_DIR
    data.mkdir(parents=True, exist_ok=True)
    names = [n for n in manifest["files"] if n == DB_NAME or n in FILES]
    staged: dict[str, Path] = {}
    try:
        with tarfile.open(archive, "r:gz") as tar:
            for name in names:  # exact member names only: nothing in the archive picks its own path
                f = tar.extractfile(name)
                if f is None:
                    raise ValueError(f"backup is missing {name}")
                fd, tmp = tempfile.mkstemp(dir=data, prefix=f".restore-{name}.")
                staged[name] = Path(tmp)
                with os.fdopen(fd, "wb") as out:
                    while chunk := f.read(1 << 20):
                        out.write(chunk)
                os.chmod(tmp, 0o600)
        con = sqlite3.connect(staged[DB_NAME])
        try:
            ok = con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            con.execute("SELECT 1 FROM users LIMIT 1")
        except sqlite3.DatabaseError as exc:
            raise ValueError(f"database in backup is damaged: {exc}") from exc
        finally:
            con.close()
        if not ok:
            raise ValueError("database in backup failed its integrity check")
        for name in (DB_NAME + "-wal", DB_NAME + "-shm"):  # stale journals would corrupt the restored DB
            (data / name).unlink(missing_ok=True)
        for name, tmp in staged.items():
            os.replace(tmp, data / name)
        staged.clear()
    finally:
        for tmp in staged.values():
            tmp.unlink(missing_ok=True)
    return manifest
