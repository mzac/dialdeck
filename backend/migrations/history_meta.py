"""Call history notes, rating, quality, tags, follow-up and pin (batch J3)."""

from sqlalchemy.engine import Connection

from . import add_column


def m_j3_history_meta(conn: Connection) -> None:
    t = "call_records"
    add_column(conn, t, "note", "note VARCHAR(1000) NOT NULL DEFAULT ''")
    add_column(conn, t, "rating", "rating INTEGER")
    add_column(conn, t, "mos", "mos REAL")
    add_column(conn, t, "quality_json", "quality_json VARCHAR(200) NOT NULL DEFAULT ''")
    add_column(conn, t, "tags", "tags VARCHAR(200) NOT NULL DEFAULT ''")
    add_column(conn, t, "follow_up", "follow_up BOOLEAN NOT NULL DEFAULT 0")
    add_column(conn, t, "pinned", "pinned BOOLEAN NOT NULL DEFAULT 0")
    # `history_prefs` is a new table: create_all() builds it on upgraded installs.
