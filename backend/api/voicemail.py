"""Voicemail indicator: new/old message counts per own account, from the PBX's MWI NOTIFYs."""

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..asterisk.manager import asterisk
from ..asterisk.render import mailbox_name
from ..database import get_db
from ..deps import current_user
from ..models import ProfileSettings, SipProfile, User

router = APIRouter(prefix="/api/voicemail", tags=["voicemail"])


@router.get("")
async def voicemail(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """One entry per own enabled account. `known` is false until the PBX has sent a message-waiting NOTIFY."""
    # own lines only: the mailbox number is the owner's setting, and a member has no business with the owner's voicemail
    q = select(SipProfile.id).where(SipProfile.owner_id == user.id, SipProfile.is_enabled.is_(True))  # owner-only
    ids = list((await db.scalars(q)).all())
    numbers = {}
    if ids:
        rows = await db.execute(
            select(ProfileSettings.profile_id, ProfileSettings.voicemail_number).where(
                ProfileSettings.owner_id == user.id, ProfileSettings.profile_id.in_(ids)
            )
        )
        numbers = dict(rows.all())
    out = []
    for pid in sorted(ids):
        state = asterisk.mwi.get(mailbox_name(pid))
        out.append(
            {
                "profile_id": pid,
                "new": state[0] if state else 0,
                "old": state[1] if state else 0,
                "known": state is not None,
                "number": numbers.get(pid, ""),
            }
        )
    return out
