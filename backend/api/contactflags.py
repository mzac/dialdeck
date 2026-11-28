"""Per-contact flags (batch I3): auto-answer when this contact calls (#47). Every query filters on owner_id."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_db
from ..deps import current_user
from ..models import User
from ..models_contactflags import AUTO_ANSWER_MODES, ContactFlags
from ..models_contacts import Contact

router = APIRouter(prefix="/api/contact-flags", tags=["contacts"])


class FlagsIn(BaseModel):
    auto_answer: str = "off"  # off | muted | open


@router.get("")
async def list_flags(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)) -> dict[str, str]:
    """{contact_id: auto_answer} for this user's contacts that have it on."""
    rows = await db.scalars(
        select(ContactFlags).where(ContactFlags.owner_id == user.id, ContactFlags.auto_answer != "off")
    )
    return {str(r.contact_id): r.auto_answer for r in rows}


@router.put("/{contact_id}")
async def put_flags(
    contact_id: int, body: FlagsIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
) -> dict[str, str]:
    if body.auto_answer not in AUTO_ANSWER_MODES:
        raise HTTPException(422, "auto_answer must be off, muted or open")
    contact = await db.get(Contact, contact_id)
    if not contact or contact.owner_id != user.id:
        raise HTTPException(404, "Contact not found")
    row = await db.get(ContactFlags, contact_id)
    if row is None:
        row = ContactFlags(contact_id=contact_id, owner_id=user.id)
        db.add(row)
    row.owner_id = user.id
    row.auto_answer = body.auto_answer
    await db.commit()
    return {"auto_answer": row.auto_answer}
