"""DNS SRV discovery: remember whether the user typed a port (issue #53)."""

from sqlalchemy.engine import Connection

from . import add_column


def m_h1_profile_port_explicit(conn: Connection) -> None:
    # Existing accounts keep their stored port as an explicit choice: no SRV lookup, behaviour unchanged.
    add_column(conn, "sip_profiles", "server_port_explicit", "server_port_explicit BOOLEAN NOT NULL DEFAULT 1")
