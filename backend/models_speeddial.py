"""Speed dial slots (I1, #28): long-press 2..9 on the dialer. One row per (owner, digit)."""

from sqlalchemy import ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


class SpeedDial(Base):
    __tablename__ = "speed_dials"
    __table_args__ = (UniqueConstraint("owner_id", "digit", name="uq_speed_dials_owner_digit"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    digit: Mapped[int] = mapped_column(Integer)  # 2..9 (1 is voicemail)
    label: Mapped[str] = mapped_column(String(64), default="")
    number: Mapped[str] = mapped_column(String(64))
