"""Per-line colour (round 3, F3)."""

from sqlalchemy.engine import Connection

from . import add_column


def m_f3_profile_color(conn: Connection) -> None:
    add_column(conn, "profile_settings", "color", "color VARCHAR(7) NOT NULL DEFAULT ''")
