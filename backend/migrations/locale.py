"""Locale preferences (batch G2)."""

from sqlalchemy.engine import Connection

from . import add_column


def m_g2_prefs_locale(conn: Connection) -> None:
    add_column(conn, "user_prefs", "language", "language VARCHAR(16) NOT NULL DEFAULT ''")
    add_column(conn, "user_prefs", "hour_cycle", "hour_cycle VARCHAR(4) NOT NULL DEFAULT ''")
    add_column(conn, "user_prefs", "week_start", "week_start INTEGER NOT NULL DEFAULT -1")
