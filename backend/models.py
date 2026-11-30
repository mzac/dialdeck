from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


def now() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)  # stored lower-case
    password_hash: Mapped[str] = mapped_column(String(128))
    role: Mapped[str] = mapped_column(String(16), default="user")  # admin | user
    is_disabled: Mapped[bool] = mapped_column(Boolean, default=False)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)
    token_version: Mapped[int] = mapped_column(Integer, default=0)  # bump to sign out everywhere
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Self-service profile (P1, #190). display_name "" = show the username. Avatar: a colour (#rrggbb or "") and/or an
    # uploaded image kept under DATA_DIR/avatars/<user id>/ (avatar_file is the stored name, avatar_mime its type).
    display_name: Mapped[str] = mapped_column(String(80), default="", server_default="")
    avatar_color: Mapped[str] = mapped_column(String(7), default="", server_default="")
    avatar_file: Mapped[str] = mapped_column(String(64), default="", server_default="")
    avatar_mime: Mapped[str] = mapped_column(String(32), default="", server_default="")


class SipProfile(Base):
    """One upstream SIP account (PBX extension or provider account)."""

    __tablename__ = "sip_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(64))
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True)

    server_host: Mapped[str] = mapped_column(String(253))
    server_port: Mapped[int] = mapped_column(Integer, default=5060)
    # False: the user left the port empty (server_port holds the 5060 default) and DNS SRV may decide it.
    # Rows from before this column existed count as explicit, so their behaviour is unchanged.
    server_port_explicit: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    transport: Mapped[str] = mapped_column(String(8), default="udp")
    username: Mapped[str] = mapped_column(String(64))
    auth_username: Mapped[str] = mapped_column(String(64), default="")
    domain: Mapped[str] = mapped_column(String(253), default="")
    display_name: Mapped[str] = mapped_column(String(64), default="")
    codecs: Mapped[str] = mapped_column(String(64), default="ulaw,alaw")
    expiry: Mapped[int] = mapped_column(Integer, default=3600)
    secret_ciphertext: Mapped[str] = mapped_column(String(512), default="")

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class PushSubscription(Base):
    """One browser/device that wants a push when a call arrives while it's offline."""

    __tablename__ = "push_subscriptions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    endpoint: Mapped[str] = mapped_column(String(1000), unique=True)
    p256dh: Mapped[str] = mapped_column(String(200))
    auth: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Favorite(Base):
    """A user's speed-dial entry, shown on the phone screen. Synced across their devices."""

    __tablename__ = "favorites"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(64))
    number: Mapped[str] = mapped_column(String(64))
    position: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class CallRecord(Base):
    """One call on one profile, written from dialplan UserEvents (so calls made while no tab is open count too)."""

    __tablename__ = "call_records"
    __table_args__ = (
        Index("ix_call_records_owner_started", "owner_id", "started_at"),
        # one row per Asterisk channel: Start and End events for the same call must meet in the same row
        Index("ix_call_records_owner_uniqueid", "owner_id", "uniqueid", unique=True),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    profile_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    uniqueid: Mapped[str] = mapped_column(String(64), default="", index=True)  # Asterisk channel id
    direction: Mapped[str] = mapped_column(String(3))  # in | out
    remote_number: Mapped[str] = mapped_column(String(128), default="")
    remote_name: Mapped[str] = mapped_column(String(128), default="")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # answered | missed | busy | failed | cancelled | answered_elsewhere (null while the call is in progress)
    disposition: Mapped[str | None] = mapped_column(String(24), nullable=True)
    hangup_cause: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # J3: annotations and call quality (written by /api/history/annotate and PATCH)
    note: Mapped[str] = mapped_column(String(1000), default="", server_default="")
    rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    mos: Mapped[float | None] = mapped_column(Float, nullable=True)
    quality_json: Mapped[str] = mapped_column(String(200), default="", server_default="")
    tags: Mapped[str] = mapped_column(String(200), default="", server_default="")  # comma list
    follow_up: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    pinned: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")


class HistoryPrefs(Base):
    """Per-user history settings: retention (0 = keep up to the row cap) and the missed-call digest push."""

    __tablename__ = "history_prefs"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    retention_days: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    digest: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")


class ProfileSettings(Base):
    """Per-account phone settings that don't belong in the SIP config row: voicemail number and dialing rules.

    `owner_id` guards against SQLite reusing a deleted profile's id: a row whose owner differs is ignored.
    """

    __tablename__ = "profile_settings"

    profile_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    voicemail_number: Mapped[str] = mapped_column(String(32), default="")
    dial_rules_json: Mapped[str] = mapped_column(String(1000), default="")
    video_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    color: Mapped[str] = mapped_column(String(7), default="", server_default="")
    alert_info: Mapped[str] = mapped_column(String(8), default="off", server_default="off")  # off | ring | intercom
    cid_privacy: Mapped[str] = mapped_column(String(8), default="none", server_default="none")  # none | header | prefix
    cid_prefix: Mapped[str] = mapped_column(String(8), default="", server_default="")
