"""Portable browser settings (P1, #191): one JSON document per user, last write wins on `updated_at`."""

from sqlalchemy import BigInteger, ForeignKey, Text
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base

MAX_UI_PREFS_BYTES = 16 * 1024


class UserUiPrefs(Base):
    __tablename__ = "user_ui_prefs"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    json: Mapped[str] = mapped_column(Text, default="{}")  # {"dialdeck.theme": "dark", ...}: string values only
    updated_at: Mapped[int] = mapped_column(BigInteger, default=0)  # ms since the epoch, from the writing browser
