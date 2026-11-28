"""Household directory (admin-curated, readable by every user) and the opt-in directory of DialDeck users."""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .models import now


class SharedContact(Base):
    __tablename__ = "shared_contacts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    company: Mapped[str] = mapped_column(String(80), default="")
    notes: Mapped[str] = mapped_column(String(1000), default="")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class SharedNumber(Base):
    __tablename__ = "shared_numbers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shared_id: Mapped[int] = mapped_column(ForeignKey("shared_contacts.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(16), default="mobile")
    number: Mapped[str] = mapped_column(String(64))
    digits: Mapped[str] = mapped_column(String(32), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)


class DirectoryListing(Base):
    """Opt-in entry in the user directory. Only display_name and extension are ever shown to other users."""

    __tablename__ = "directory_listing"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    listed: Mapped[bool] = mapped_column(Boolean, default=False)
    display_name: Mapped[str] = mapped_column(String(80), default="")
    extension: Mapped[str] = mapped_column(String(32), default="")
    profile_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # own profile the extension came from
