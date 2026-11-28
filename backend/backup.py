"""Backup and restore of /data: SQLite (online backup API), secret.key, vapid_private.pem and a manifest."""

import io
import fcntl
import json
import logging
import os
import re
import shutil
import sqlite3
import tarfile
import tempfile
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from . import config

log = logging.getLogger("dialdeck.backup")

DB_NAME = "dialdeck.db"
FILES = ("secret.key", "vapid_private.pem")
MANIFEST = "manifest.json"
RINGTONES_DIR = "ringtones"  # DATA_DIR/ringtones/<user_id>/<uuid>.<ext>, custom ringtones
RINGTONE_RE = re.compile(r"ringtones/[0-9]{1,9}/[0-9a-f]{32}\.(mp3|m4a|wav|ogg)")
FORMAT = 1


def backup_filename(now: datetime | None = None, encrypted: bool = False) -> str:
    return (
        "dialdeck-backup-" + (now or datetime.now()).strftime("%Y%m%d-%H%M") + ".tar.gz" + (".enc" if encrypted else "")
    )


def create_backup(dest: Path | str, db_path: Path | None = None, passphrase: str | None = None) -> dict:
    """Write the archive to `dest` (AES-256-GCM encrypted, see below, when `passphrase` is given).

    Returns the manifest (includes `warnings`)."""
    if passphrase:
        with tempfile.TemporaryDirectory() as tmp:
            plain = Path(tmp) / "plain.tar.gz"
            manifest = create_backup(plain, db_path)
            encrypt_archive(plain, dest, passphrase)
        return manifest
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
        ringtones = sorted(
            p.relative_to(data).as_posix()
            for p in (data / RINGTONES_DIR).glob("*/*")
            if p.is_file() and RINGTONE_RE.fullmatch(p.relative_to(data).as_posix())
        )
        manifest = {
            "format": FORMAT,
            "app": "dialdeck",
            "version": config.VERSION,
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "files": included,
            "ringtones": ringtones,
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
            for name in ringtones:
                tar.add(data / name, arcname=name, filter=_private)
    Path(dest).chmod(0o600)
    return manifest


def _private(info: tarfile.TarInfo) -> tarfile.TarInfo:
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    info.mode = 0o600
    return info


LOCK_NAME = ".dialdeck.lock"
MAX_RESTORE_BYTES = 512 * 1024 * 1024
_app_lock = None


def acquire_app_lock() -> bool:
    """The running app holds an exclusive flock on DATA_DIR/.dialdeck.lock so `restore` can tell it is up, even from
    another container sharing the volume. Returns False if someone else already holds it."""
    global _app_lock
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    f = open(config.DATA_DIR / LOCK_NAME, "a+")  # noqa: SIM115  (kept open for the process lifetime)
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return False
    _app_lock = f
    return True


def release_app_lock() -> None:
    global _app_lock
    if _app_lock:
        _app_lock.close()  # closing releases the flock
        _app_lock = None


def app_running() -> bool:
    """True when the app holds the data-dir lock, the web port answers /health, or the database is write-locked."""
    lock = config.DATA_DIR / LOCK_NAME
    if lock.exists():
        with open(lock, "a+") as f:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                return True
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
        except sqlite3.OperationalError as exc:
            return "locked" in str(exc)
        except sqlite3.DatabaseError:
            return False  # a damaged file is exactly what a restore is for
    return False


# ---- passphrase-encrypted archives ---------------------------------------------------------
#
# Container format ("DDBKENC1"), everything after the magic is fixed-size until the ciphertext:
#   offset 0   8 bytes   magic  b"DDBKENC1"
#   offset 8   1 byte    log2(N) for scrypt
#   offset 9   1 byte    r
#   offset 10  1 byte    p
#   offset 11  16 bytes  salt
#   offset 27  12 bytes  AES-GCM nonce
#   offset 39  ...       AES-256-GCM ciphertext + 16-byte tag of the whole .tar.gz
# Key = scrypt(passphrase, salt, N, r, p, 32 bytes). The first 39 bytes are authenticated as AAD.
ENC_MAGIC = b"DDBKENC1"
_HEADER_LEN = 39
_SCRYPT = (15, 8, 1)  # N=2**15 (32 MiB), r=8, p=1


def _scrypt_key(passphrase: str, salt: bytes, log_n: int, r: int, p: int) -> bytes:
    return Scrypt(salt=salt, length=32, n=1 << log_n, r=r, p=p).derive(passphrase.encode())


def is_encrypted(path: Path | str) -> bool:
    try:
        with open(path, "rb") as f:
            return f.read(len(ENC_MAGIC)) == ENC_MAGIC
    except OSError:
        return False


def encrypt_archive(src: Path | str, dest: Path | str, passphrase: str) -> None:
    if not passphrase:
        raise ValueError("a passphrase is required")
    plain = Path(src).read_bytes()
    salt, nonce = os.urandom(16), os.urandom(12)
    log_n, r, p = _SCRYPT
    header = ENC_MAGIC + bytes([log_n, r, p]) + salt + nonce
    blob = AESGCM(_scrypt_key(passphrase, salt, log_n, r, p)).encrypt(nonce, plain, header)
    fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as out:
        out.write(header + blob)


def decrypt_archive(src: Path | str, dest: Path | str, passphrase: str) -> None:
    raw = Path(src).read_bytes()
    if raw[: len(ENC_MAGIC)] != ENC_MAGIC or len(raw) < _HEADER_LEN + 16:
        raise ValueError("not an encrypted DialDeck backup")
    log_n, r, p = raw[8], raw[9], raw[10]
    if not (10 <= log_n <= 20 and 1 <= r <= 16 and 1 <= p <= 4):
        raise ValueError("unsupported encryption parameters")
    header, blob = raw[:_HEADER_LEN], raw[_HEADER_LEN:]
    key = _scrypt_key(passphrase or "", raw[11:27], log_n, r, p)
    try:
        plain = AESGCM(key).decrypt(raw[27:39], blob, header)
    except InvalidTag as exc:
        raise ValueError("wrong passphrase, or the backup is corrupted") from exc
    fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as out:
        out.write(plain)


def read_manifest(archive: Path | str) -> dict:
    try:
        with tarfile.open(archive, "r:gz") as tar:
            f = tar.extractfile(MANIFEST)
            manifest = json.load(f) if f else None
    except (tarfile.TarError, OSError, KeyError, ValueError, EOFError) as exc:
        raise ValueError(f"not a DialDeck backup: {exc}") from exc
    if not isinstance(manifest, dict) or manifest.get("app") != "dialdeck" or manifest.get("format") != FORMAT:
        raise ValueError("not a DialDeck backup (bad manifest)")
    if DB_NAME not in manifest.get("files", []):
        raise ValueError("backup has no database")
    return manifest


def restore_backup(archive: Path | str, passphrase: str | None = None) -> dict:
    """Validate, stage everything, then swap (DB last, with rollback). Refuses while the app is running."""
    if app_running():
        raise ValueError("DialDeck seems to be running. Stop it first (docker compose stop dialdeck)")
    data = config.DATA_DIR
    data.mkdir(parents=True, exist_ok=True)
    if not Path(archive).is_file():
        raise ValueError(f"{archive} not found")
    with tempfile.TemporaryDirectory(dir=data, prefix=".restore-dec-") as tmpdir:
        if is_encrypted(archive):
            if not passphrase:
                raise ValueError("this backup is encrypted: a passphrase is required (--passphrase)")
            plain = Path(tmpdir) / "archive.tar.gz"
            decrypt_archive(archive, plain, passphrase)
            archive = plain
        return _restore_plain(archive, data)


def _restore_plain(archive: Path | str, data: Path) -> dict:
    manifest = read_manifest(archive)
    names = [n for n in manifest["files"] if n == DB_NAME or n in FILES]
    rt_names = [n for n in manifest.get("ringtones", []) if isinstance(n, str) and RINGTONE_RE.fullmatch(n)]
    allowed = set(names) | {MANIFEST} | set(rt_names)
    staged: dict[str, Path] = {}
    rt_stage = Path(tempfile.mkdtemp(dir=data, prefix=".restore-ringtones."))
    try:
        total = 0
        try:
            with tarfile.open(archive, "r:gz") as tar:
                seen: set[str] = set()
                for member in tar:  # exact member names only: nothing in the archive picks its own path
                    if member.name not in allowed or member.name in seen:
                        raise ValueError(f"unexpected member {member.name!r} in backup")
                    seen.add(member.name)
                    if not member.isreg():
                        raise ValueError(f"member {member.name!r} is not a regular file")
                    total += member.size
                    if total > MAX_RESTORE_BYTES:
                        raise ValueError("backup is too large to restore")
                    if member.name == MANIFEST:
                        continue
                    f = tar.extractfile(member)
                    if f is None:
                        raise ValueError(f"backup is missing {member.name}")
                    if member.name in rt_names:
                        dest = rt_stage / member.name
                        dest.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                        with os.fdopen(os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as out:
                            while chunk := f.read(1 << 20):
                                out.write(chunk)
                        os.chmod(dest, 0o600)
                        continue
                    fd, tmp = tempfile.mkstemp(dir=data, prefix=f".restore-{member.name}.")
                    staged[member.name] = Path(tmp)
                    with os.fdopen(fd, "wb") as out:
                        while chunk := f.read(1 << 20):
                            out.write(chunk)
                    os.chmod(tmp, 0o600)
        except (tarfile.TarError, EOFError, OSError, KeyError) as exc:
            raise ValueError(f"backup archive is damaged: {exc}") from exc
        for name in names:
            if name not in staged:
                raise ValueError(f"backup is missing {name}")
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
        _swap(staged, data)
        _swap_ringtones(rt_stage / RINGTONES_DIR, data)
    finally:
        for tmp in staged.values():
            tmp.unlink(missing_ok=True)
        shutil.rmtree(rt_stage, ignore_errors=True)
    return manifest


def _swap_ringtones(new: Path, data: Path) -> None:
    """Replace DATA_DIR/ringtones with the restored tree (an empty one when the backup had none)."""
    live = data / RINGTONES_DIR
    old = data / f".restore-old-{RINGTONES_DIR}"
    shutil.rmtree(old, ignore_errors=True)
    if live.exists():
        os.replace(live, old)
    if new.is_dir():
        os.replace(new, live)
    shutil.rmtree(old, ignore_errors=True)


def _swap(staged: dict[str, Path], data: Path) -> None:
    """Replace the live files with the staged ones, the database last; undo everything if any step fails."""
    order = [n for n in FILES if n in staged] + [DB_NAME]
    saved: dict[str, Path | None] = {}  # name -> copy of the old file (None: there was none)
    stale = [data / (DB_NAME + "-wal"), data / (DB_NAME + "-shm")]  # stale journals would corrupt the restored DB
    stale_saved: list[tuple[Path, Path]] = []
    done: list[str] = []
    try:
        for name in order:
            target = data / name
            if target.exists():
                fd, bak = tempfile.mkstemp(dir=data, prefix=f".restore-old-{name}.")
                os.close(fd)
                shutil.copy2(target, bak)
                saved[name] = Path(bak)
            else:
                saved[name] = None
        for s in stale:
            if s.exists():
                fd, bak = tempfile.mkstemp(dir=data, prefix=".restore-old-journal.")
                os.close(fd)
                os.replace(s, bak)
                stale_saved.append((s, Path(bak)))
        for name in order:
            os.replace(staged[name], data / name)
            done.append(name)
    except BaseException:
        for name in done:
            old = saved.get(name)
            if old:
                os.replace(old, data / name)
                saved[name] = None
            else:
                (data / name).unlink(missing_ok=True)
        for s, bak in stale_saved:
            os.replace(bak, s)
        stale_saved.clear()
        raise
    finally:
        for old in saved.values():
            if old:
                old.unlink(missing_ok=True)
        for _, bak in stale_saved:
            bak.unlink(missing_ok=True)
