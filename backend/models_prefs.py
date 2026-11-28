"""Per-user preferences (ringtone choice, ring region) and uploaded custom ringtones."""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .models import now


class UserPrefs(Base):
    __tablename__ = "user_prefs"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    ringtone: Mapped[str] = mapped_column(String(80), default="")  # "" | builtin:<id> | custom:<id>
    ring_region: Mapped[str] = mapped_column(String(4), default="")
    language: Mapped[str] = mapped_column(String(16), default="", server_default="")  # "" = follow the browser
    hour_cycle: Mapped[str] = mapped_column(String(4), default="", server_default="")  # "" | h12 | h23
    week_start: Mapped[int] = mapped_column(Integer, default=-1, server_default="-1")  # -1 auto, 0=Sun..6=Sat
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class UserRingtone(Base):
    __tablename__ = "user_ringtones"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(64))
    stored_name: Mapped[str] = mapped_column(String(64))  # <uuid>.<ext>
    mime: Mapped[str] = mapped_column(String(32))
    size: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
