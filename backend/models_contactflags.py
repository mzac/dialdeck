"""Per-contact flags (batch I3): auto-answer when this contact calls (#47)."""

from sqlalchemy import ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base

AUTO_ANSWER_MODES = ("off", "muted", "open")


class ContactFlags(Base):
    __tablename__ = "contact_flags"

    contact_id: Mapped[int] = mapped_column(ForeignKey("contacts.id", ondelete="CASCADE"), primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    auto_answer: Mapped[str] = mapped_column(String(8), default="off", server_default="off")  # off | muted | open
