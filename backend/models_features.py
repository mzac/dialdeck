"""Feature-code buttons (J2): saved dial / DTMF / transfer / pickup codes, optionally scoped to a line or a contact.
The button only stores a label and a code template; the browser dials or sends it like any number or tone."""

from sqlalchemy import ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


class FeatureButton(Base):
    __tablename__ = "feature_buttons"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    profile_id: Mapped[int | None] = mapped_column(
        ForeignKey("sip_profiles.id", ondelete="CASCADE"), index=True, nullable=True
    )
    contact_id: Mapped[int | None] = mapped_column(ForeignKey("contacts.id", ondelete="CASCADE"), nullable=True)
    label: Mapped[str] = mapped_column(String(32))
    kind: Mapped[str] = mapped_column(String(10))  # dial | dtmf | transfer | pickup
    template: Mapped[str] = mapped_column(String(32))
    position: Mapped[int] = mapped_column(Integer, default=0)
    where: Mapped[str] = mapped_column(String(8), default="both")  # phone | incall | both
