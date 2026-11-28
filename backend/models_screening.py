"""Server-side call screening: per-user block list and preferences (see backend/asterisk/render.py for enforcement)."""

import json
import logging
import re
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, UniqueConstraint, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from .asterisk.render import MAX_SCREEN_ENTRIES, Screening, validate_screening
from .database import Base
from .models import Favorite, now
from .models_contacts import Contact, ContactNumber
from .schemas import validate_block_entry

log = logging.getLogger("dialdeck.screening")

MAX_BLOCKED = 500
MAX_BYPASS_CONTACTS = 50
MAX_QUIET_WINDOWS = 7


class BlockedNumber(Base):
    __tablename__ = "blocked_numbers"
    __table_args__ = (UniqueConstraint("owner_id", "digits"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    digits: Mapped[str] = mapped_column(String(32))  # 0-9, optional trailing "*" = prefix
    label: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ScreeningPrefs(Base):
    __tablename__ = "screening_prefs"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    anonymous: Mapped[str] = mapped_column(String(8), default="allow")  # allow | silence | reject
    quiet_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    quiet_json: Mapped[str] = mapped_column(String(2000), default="[]")  # [{days:[0-6], start, end}], 0 = Monday
    timezone: Mapped[str] = mapped_column(String(64), default="")
    bypass_favorites: Mapped[bool] = mapped_column(Boolean, default=True)
    bypass_contacts_json: Mapped[str] = mapped_column(String(1000), default="[]")  # contact ids


def loads_list(s: str) -> list:
    try:
        v = json.loads(s or "[]")
    except ValueError:
        return []
    return v if isinstance(v, list) else []


async def load_screening(db: AsyncSession, owner_ids: set[int]) -> dict[int, Screening]:
    """Screening rules per owner, ready to render. Owners with nothing configured are left out.

    Anything that fails validation (hand-edited DB) is skipped rather than rendered.
    """
    if not owner_ids:
        return {}
    blocked: dict[int, list[str]] = {}
    rows = await db.execute(
        select(BlockedNumber.owner_id, BlockedNumber.digits)
        .where(BlockedNumber.owner_id.in_(owner_ids))
        .order_by(BlockedNumber.id)
    )
    for oid, digits in rows.all():
        blocked.setdefault(oid, []).append(digits)
    prefs = {
        p.user_id: p for p in await db.scalars(select(ScreeningPrefs).where(ScreeningPrefs.user_id.in_(owner_ids)))
    }
    out: dict[int, Screening] = {}
    for oid in owner_ids:
        p = prefs.get(oid)
        if not blocked.get(oid) and not (p and (p.anonymous != "allow" or p.quiet_enabled)):
            continue
        bypass: list[str] = []
        if p and p.quiet_enabled:  # bypass only matters for quiet hours
            if p.bypass_favorites:
                for (num,) in (await db.execute(select(Favorite.number).where(Favorite.owner_id == oid))).all():
                    bypass.append("".join(c for c in num if c.isdigit()))
            ids = [i for i in loads_list(p.bypass_contacts_json) if isinstance(i, int)]
            if ids:
                nums = await db.execute(
                    select(ContactNumber.digits)
                    .join(Contact, Contact.id == ContactNumber.contact_id)
                    .where(Contact.owner_id == oid, ContactNumber.owner_id == oid, Contact.id.in_(ids))
                )
                bypass += [d for (d,) in nums.all()]
        mine: list[str] = []
        for d in blocked.get(oid, []):
            try:
                mine.append(validate_block_entry(d))
            except ValueError:
                log.warning("screening: user %s has an invalid blocked entry, skipped", oid)
        # The block list is always kept; bypass numbers get what is left of the render budget.
        good = [d for d in dict.fromkeys(bypass) if re.fullmatch(r"[0-9]{3,32}", d)]
        if len(good) != len(set(bypass)):
            log.warning("screening: user %s has bypass numbers that are not 3-32 digits, skipped", oid)
        room = max(0, MAX_SCREEN_ENTRIES - len(mine))
        if len(good) > room:
            log.warning("screening: user %s has too many bypass numbers, using the first %s", oid, room)
        raw = {
            "blocked": mine,
            "anonymous": p.anonymous if p else "allow",
            "quiet_enabled": bool(p and p.quiet_enabled),
            "quiet": loads_list(p.quiet_json) if p else [],
            "timezone": p.timezone if p else "",
            "bypass": good[:room],
        }
        try:
            out[oid] = validate_screening(raw)
        except ValueError:
            # Bad preferences (hand-edited DB): keep the block list rather than silently dropping all screening.
            log.warning("screening: user %s has invalid preferences; only the block list is applied", oid)
            try:
                out[oid] = validate_screening({"blocked": mine})
            except ValueError:
                log.exception("screening: user %s block list could not be rendered", oid)
    return out
