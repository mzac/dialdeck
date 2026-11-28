"""Alert-Info distinctive ring, intercom and caller-ID privacy (batch I3)."""

from sqlalchemy.engine import Connection

from . import add_column


def m_i3_profile_alert(conn: Connection) -> None:
    add_column(conn, "profile_settings", "alert_info", "alert_info VARCHAR(8) NOT NULL DEFAULT 'off'")
    add_column(conn, "profile_settings", "cid_privacy", "cid_privacy VARCHAR(8) NOT NULL DEFAULT 'none'")
    add_column(conn, "profile_settings", "cid_prefix", "cid_prefix VARCHAR(8) NOT NULL DEFAULT ''")
    # `contact_flags` is a new table: create_all() builds it on upgraded installs.
