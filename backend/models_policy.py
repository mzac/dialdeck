"""Per-user outbound call policy (set by admins, enforced in each of the user's pN-out dialplan contexts)."""

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


class OutboundPolicy(Base):
    __tablename__ = "outbound_policy"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    mode: Mapped[str] = mapped_column(String(12), default="open")  # open | allowlist | blocklist
    allow_numbers: Mapped[str] = mapped_column(String(4000), default="[]")  # JSON list
    blocked_prefixes: Mapped[str] = mapped_column(String(4000), default="[]")  # JSON list
    emergency_numbers: Mapped[str] = mapped_column(String(200), default='["911","112","999","000"]')  # JSON list
