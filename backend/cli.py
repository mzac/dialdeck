"""Admin CLI: docker exec -it dialdeck python -m backend.cli reset-password admin"""

import asyncio
import getpass

import typer
from sqlalchemy import select

from . import database
from .auth import hash_password
from .models import User

app = typer.Typer(help="DialDeck admin commands")


@app.command("reset-password")
def reset_password(username: str):
    """Set a new password for a user (and re-enable them)."""
    pw = getpass.getpass("New password: ")
    if len(pw) < 8:
        raise typer.BadParameter("at least 8 characters")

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


if __name__ == "__main__":
    app()
