"""Admin CLI: docker exec -it dialdeck python -m backend.cli reset-password admin"""

import asyncio
import getpass
import os
from pathlib import Path

import typer
from sqlalchemy import select

from . import backup, database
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


if __name__ == "__main__":
    app()
