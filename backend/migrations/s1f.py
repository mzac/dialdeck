"""Sessions record how they were created, so only a real sign-in counts as "young" for adding a passkey."""

from sqlalchemy.engine import Connection

from . import add_column


def m_s1f_session_method(conn: Connection) -> None:
    add_column(conn, "user_sessions", "method", "method VARCHAR(16) NOT NULL DEFAULT ''")
