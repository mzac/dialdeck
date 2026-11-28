"""LDAP directory API (batch H2). Signed-in users can search (rate-limited, never bulk); admins can test the setup."""

import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException, Query

from .. import ldapdir
from ..deps import current_user, require_admin
from ..ldapmin import LdapError
from ..models import User

log = logging.getLogger("dialdeck.ldap")
router = APIRouter(tags=["ldap"])


def _guard(user: User, bucket: str = "search") -> None:
    try:
        ldapdir.rate_check(user.id, bucket)
    except ldapdir.RateLimited:
        raise HTTPException(429, "Too many directory searches, wait a moment") from None


@router.get("/api/directory/ldap")
async def search(q: str = Query("", max_length=200), user: User = Depends(current_user)) -> dict:
    """{enabled, results:[{name, numbers[]}]}. Empty results for short queries (min 2 characters)."""
    if not ldapdir.enabled():
        return {"enabled": False, "results": []}
    _guard(user)
    try:
        return {"enabled": True, "results": await ldapdir.search(q)}
    except LdapError as exc:
        log.warning("LDAP search failed: %s", exc)
        raise HTTPException(502, "The directory is not reachable") from None


@router.get("/api/directory/ldap/lookup")
async def lookup(number: str = Query("", max_length=40), user: User = Depends(current_user)) -> dict:
    """Reverse lookup for one number (incoming-call name fallback). {enabled, name|null}."""
    if not ldapdir.enabled():
        return {"enabled": False, "name": None}
    _guard(user, "lookup")
    try:
        hit = await ldapdir.lookup(number)
    except LdapError as exc:
        log.warning("LDAP lookup failed: %s", exc)
        raise HTTPException(502, "The directory is not reachable") from None
    return {"enabled": True, "name": hit["name"] if hit else None}


@router.post("/api/admin/ldap/test")
async def test(_: User = Depends(require_admin)) -> dict:
    ldapdir.clear_cache()
    return await asyncio.to_thread(ldapdir.test_connection)
