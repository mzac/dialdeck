"""Intercom / Page buttons (I4). Own buttons belong to one of the user's lines; household buttons (owner_id NULL) are
shared defaults an admin defines and every user sees read-only."""

from sqlalchemy import ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


class PageButton(Base):
    __tablename__ = "page_buttons"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=True)
    profile_id: Mapped[int | None] = mapped_column(
        ForeignKey("sip_profiles.id", ondelete="CASCADE"), index=True, nullable=True
    )
    label: Mapped[str] = mapped_column(String(64), default="")
    target: Mapped[str] = mapped_column(String(64))
