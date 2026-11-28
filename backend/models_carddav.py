"""Read-only CardDAV address books: one account row per remote book, one cached card row per remote vCard."""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .models import now


class CarddavAccount(Base):
    __tablename__ = "carddav_accounts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(64))
    url: Mapped[str] = mapped_column(String(512))
    username: Mapped[str] = mapped_column(String(128), default="")
    secret_ciphertext: Mapped[str] = mapped_column(Text, default="")  # crypto.encrypt(password); never returned
    book_url: Mapped[str] = mapped_column(String(512), default="")  # discovered addressbook collection
    sync_token: Mapped[str] = mapped_column(String(512), default="")
    ctag: Mapped[str] = mapped_column(String(256), default="")
    rev: Mapped[int] = mapped_column(Integer, default=0)  # bumped when cards change (list ETag)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str] = mapped_column(String(300), default="")
    card_count: Mapped[int] = mapped_column(Integer, default=0)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class CarddavCard(Base):
    __tablename__ = "carddav_cards"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("carddav_accounts.id", ondelete="CASCADE"), index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    href: Mapped[str] = mapped_column(String(512))
    etag: Mapped[str] = mapped_column(String(128), default="")
    name: Mapped[str] = mapped_column(String(80), default="")  # "" = card without a name or number (kept for the etag)
    company: Mapped[str] = mapped_column(String(80), default="")
    numbers_json: Mapped[str] = mapped_column(Text, default="[]")  # [{"label","number","digits"}]
    digits_idx: Mapped[str] = mapped_column(Text, default="")  # "|d1|d2|" for LIKE lookups
