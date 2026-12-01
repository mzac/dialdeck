"""Self-service profile (round 4, P1): display name and avatar on users. user_ui_prefs is a new table (create_all)."""

from sqlalchemy.engine import Connection

from . import add_column


def m_p1_user_display_name(conn: Connection) -> None:
    add_column(conn, "users", "display_name", "display_name VARCHAR(80) NOT NULL DEFAULT ''")
    add_column(conn, "users", "avatar_color", "avatar_color VARCHAR(7) NOT NULL DEFAULT ''")
    add_column(conn, "users", "avatar_file", "avatar_file VARCHAR(64) NOT NULL DEFAULT ''")
    add_column(conn, "users", "avatar_mime", "avatar_mime VARCHAR(32) NOT NULL DEFAULT ''")
