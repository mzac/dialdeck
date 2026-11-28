"""Per-user address book: contacts with several labelled numbers. Favorites stay a separate speed-dial list."""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .models import now


class Contact(Base):
    __tablename__ = "contacts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    company: Mapped[str] = mapped_column(String(80), default="")
    notes: Mapped[str] = mapped_column(String(1000), default="")
    ringtone: Mapped[str] = mapped_column(String(80), default="")  # "" = default; builtin:<id> | custom:<id>
    preferred_profile_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # caller's own profile
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class ContactNumber(Base):
    __tablename__ = "contact_numbers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    contact_id: Mapped[int] = mapped_column(ForeignKey("contacts.id", ondelete="CASCADE"), index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(16), default="mobile")  # mobile|work|home|other|sip
    number: Mapped[str] = mapped_column(String(64))
    digits: Mapped[str] = mapped_column(String(32), index=True)  # 0-9 only, last 32, for matching
    position: Mapped[int] = mapped_column(Integer, default=0)
