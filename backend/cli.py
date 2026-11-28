"""Admin CLI: docker exec -it dialdeck python -m backend.cli reset-password admin"""

import asyncio
import getpass
import os
from pathlib import Path

import typer
from sqlalchemy import select

from . import backup, crypto, database
from .auth import hash_password
from .models import User

app = typer.Typer(help="DialDeck admin commands")


@app.command("reset-password")
def reset_password(username: str):
    """Set a new password for a user (and re-enable them)."""
    pw = getpass.getpass("New password: ")
    if not pw:
        raise typer.BadParameter("password can't be empty")

    async def run():
        database.init_engine()
        async with database.SessionLocal() as db:
            user = await db.scalar(select(User).where(User.username == username.lower()))
            if not user:
                raise typer.BadParameter(f"no user {username!r}")
            user.password_hash = hash_password(pw)
            user.is_disabled = False
            user.must_change_password = False
            user.token_version += 1
            await db.commit()

    asyncio.run(run())
    typer.echo("Password updated.")


@app.command("backup")
def backup_cmd(
    out: Path = typer.Option(None, "--out", help="Archive path (default: ./dialdeck-backup-DATE.tar.gz)"),
    passphrase: str = typer.Option(
        None, "--passphrase", envvar="BACKUP_PASSPHRASE", help="Encrypt the archive (AES-256-GCM). Prefer the env var"
    ),
):
    """Write a .tar.gz with the database, secret.key, VAPID key and a manifest. It holds the encryption key!"""
    dest = out or Path(backup.backup_filename(encrypted=bool(passphrase)))
    try:
        manifest = backup.create_backup(dest, passphrase=passphrase or None)
    except FileNotFoundError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1)
    for w in manifest["warnings"]:
        typer.echo(f"WARNING: {w}", err=True)
    typer.echo(f"Wrote {dest} ({', '.join(manifest['files'])}).")
    if passphrase:
        typer.echo("The archive is encrypted with your passphrase; restore needs it (--passphrase).")
    else:
        typer.echo(
            "This archive contains the encryption key, so it exposes every saved SIP password. Store it securely."
        )


@app.command("restore")
def restore_cmd(
    path: Path,
    passphrase: str = typer.Option(
        None, "--passphrase", envvar="BACKUP_PASSPHRASE", help="Passphrase of an encrypted archive"
    ),
):
    """Replace the database and keys in DATA_DIR with a backup. Stop DialDeck first (it refuses while it runs)."""
    if not path.is_file():
        raise typer.BadParameter(f"{path} not found")
    try:
        manifest = backup.restore_backup(path, passphrase or None)
    except ValueError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1)
    typer.echo(f"Restored {', '.join(manifest['files'])} from a backup made {manifest.get('created_at', '?')}.")
    if "secret.key" in manifest["files"] and os.getenv("SECRET_KEY", "").strip():
        typer.echo("NOTE: SECRET_KEY is set in the environment and overrides the restored secret.key.", err=True)
    elif "secret.key" not in manifest["files"] and not os.getenv("SECRET_KEY", "").strip():
        typer.echo("WARNING: the backup has no secret.key and SECRET_KEY isn't set.", err=True)


async def rekey_all(db, old: bytes, new: bytes) -> dict[str, int]:
    """Re-encrypt every stored secret from key `old` to key `new` in the current (v2, context-bound) format."""
    import json

    from .models import SipProfile
    from .models_carddav import CarddavAccount
    from .models_ops import UserTotp
    from .models_settings import AppSetting
    from .settings import SPECS

    def move(token: str, ctx: str) -> str:
        return crypto.encrypt(crypto.decrypt(token, ctx, old), ctx, new)

    n = {"profiles": 0, "address_books": 0, "totp": 0, "settings": 0}
    for p in (await db.scalars(select(SipProfile))).all():
        if p.secret_ciphertext:
            p.secret_ciphertext = move(p.secret_ciphertext, crypto.ctx_profile(p.owner_id))
            n["profiles"] += 1
    for a in (await db.scalars(select(CarddavAccount))).all():
        if a.secret_ciphertext:
            a.secret_ciphertext = move(a.secret_ciphertext, crypto.ctx_carddav(a.owner_id))
            n["address_books"] += 1
    for t in (await db.scalars(select(UserTotp))).all():
        t.secret_encrypted = move(t.secret_encrypted, crypto.ctx_totp(t.user_id))
        n["totp"] += 1
    for row in (await db.scalars(select(AppSetting))).all():
        spec = SPECS.get(row.key)
        if spec and spec.type == "secret":
            v = json.loads(row.value_json)
            if v:
                row.value_json = json.dumps(move(v, crypto.ctx_setting(row.key)))
                n["settings"] += 1
    await db.commit()
    return n


@app.command("rekey")
def rekey_cmd(
    old_key: str = typer.Option(..., "--old-key", envvar="OLD_SECRET_KEY", help="The SECRET_KEY the data is under now"),
    new_key: str = typer.Option(
        None,
        "--new-key",
        envvar="NEW_SECRET_KEY",
        help="The new SECRET_KEY (default: keep the key, upgrade the format)",
    ),
):
    """Re-encrypt all saved secrets (SIP and address-book passwords, 2-step seeds, secret settings) under a new key.

    Stop DialDeck and take a backup first. Afterwards set SECRET_KEY to the new value; everyone is signed out
    (sessions are signed with the key). Prefer the environment variables so keys stay out of shell history.
    """
    if backup.app_running():
        typer.echo("Error: DialDeck seems to be running on this data directory; stop it first.", err=True)
        raise typer.Exit(1)
    old, new = old_key.strip().encode(), (new_key or old_key).strip().encode()
    if len(new) < 32:
        raise typer.BadParameter("the new key must be at least 32 characters")

    async def run():
        database.init_engine()
        async with database.SessionLocal() as db:
            return await rekey_all(db, old, new)

    try:
        n = asyncio.run(run())
    except Exception as exc:  # noqa: BLE001
        typer.echo(f"Error: {type(exc).__name__}: {exc}. Nothing was changed (wrong old key?).", err=True)
        raise typer.Exit(1)
    typer.echo("Re-encrypted " + ", ".join(f"{v} {k}" for k, v in n.items()) + ".")
    if new_key:
        typer.echo("Now set SECRET_KEY to the new value (and remove data/secret.key if you used that) before starting.")


if __name__ == "__main__":
    app()
