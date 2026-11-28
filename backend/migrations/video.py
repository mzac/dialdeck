"""Video calls (batch A2)."""

from sqlalchemy.engine import Connection

from . import add_column


def m_a2_profile_video(conn: Connection) -> None:
    add_column(conn, "profile_settings", "video_enabled", "video_enabled BOOLEAN NOT NULL DEFAULT 0")
