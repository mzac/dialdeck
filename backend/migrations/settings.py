"""Batch A1 migrations (admin settings)."""

from sqlalchemy.engine import Connection


def m_a1_app_settings(conn: Connection) -> None:
    """Create app_settings on upgraded databases (create_all also does it; this documents the schema bump)."""
    conn.exec_driver_sql(
        "CREATE TABLE IF NOT EXISTS app_settings ("
        "key VARCHAR(64) NOT NULL PRIMARY KEY, value_json TEXT NOT NULL, "
        "updated_at DATETIME, updated_by INTEGER)"
    )
