"""Login "Keep me signed in" (issue #91): the device session records that it was remembered."""

from sqlalchemy.engine import Connection

from . import add_column


def m_s91_session_remembered(conn: Connection) -> None:
    add_column(conn, "user_sessions", "remembered", "remembered BOOLEAN NOT NULL DEFAULT 0")
