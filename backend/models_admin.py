"""M2: privacy choices, announcements, account templates and call-me-back notes."""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .models import now


class PrivacyPrefs(Base):
    """What admins may see about this user. Both default to the most private choice that still lets the board work."""

    __tablename__ = "privacy_prefs"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    hide_activity: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")  # hide on-call/devices
    admin_history_meta: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")  # opt-in, default off


class Announcement(Base):
    __tablename__ = "announcements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    text: Mapped[str] = mapped_column(String(200))  # plain text, rendered as text
    level: Mapped[str] = mapped_column(String(8), default="info")  # info | warn
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ProfileTemplate(Base):
    """Admin-defined server settings for new accounts. Holds no credentials at all."""

    __tablename__ = "profile_templates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True)
    server_host: Mapped[str] = mapped_column(String(253))
    server_port: Mapped[int | None] = mapped_column(Integer, nullable=True)
    transport: Mapped[str] = mapped_column(String(3), default="udp")
    domain: Mapped[str] = mapped_column(String(253), default="")
    codecs: Mapped[str] = mapped_column(String(64), default="ulaw,alaw")
    expiry: Mapped[int] = mapped_column(Integer, default=3600)
    voicemail_number: Mapped[str] = mapped_column(String(32), default="")
    video: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")


class CallbackNote(Base):
    __tablename__ = "callback_notes"
    __table_args__ = (Index("ix_callback_notes_to_read", "to_user", "read_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    from_user: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    to_user: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    text: Mapped[str] = mapped_column(String(280))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
