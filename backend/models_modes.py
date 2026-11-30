"""Per-user UI/access mode (M3) and the app-lock PIN. New tables only: create_all builds them, no migration needed."""

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base

MODES = ("normal", "simple", "kiosk", "guest")
RESTRICTED_MODES = ("kiosk", "guest")  # the server refuses writes for these (deps.py)


def now() -> datetime:
    return datetime.now(timezone.utc)


class UserMode(Base):
    """`user_policy` in the plan. A missing row means normal. `set_by_admin` locks the mode against self-service."""

    __tablename__ = "user_policy"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    mode: Mapped[str] = mapped_column(String(8), default="normal")  # normal | simple | kiosk | guest
    set_by_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # guests only
    cleaned: Mapped[bool] = mapped_column(Boolean, default=False)  # an expired guest's clean-up has finished


class AppLockPin(Base):
    __tablename__ = "app_lock"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    pin_hash: Mapped[str] = mapped_column(String(128))  # bcrypt, same as passwords
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
