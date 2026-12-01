"""Account export / import (P1, #192) and the portable UI-prefs document (#191).

Export: one JSON `dialdeck-export` v1 with the user's own data. It never holds a password, a ciphertext or any other
secret (SIP, CardDAV, LDAP...): those are listed under `re_enter` so the person knows to type them again.

Import: every section is validated with the same pydantic model its native endpoint uses, and is applied on its own
transaction (a section with any invalid item is rejected whole, the other sections still apply). Merging only adds: it
never overwrites or deletes what the importing user already has. Everything is written under the importing user's id,
whatever the file says, and nothing admin-only (shared directory, roles, profiles) can be created.
"""

import json
import re
import time
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .api.contacts import MAX_CONTACTS, ContactIn, _dups, _set_numbers
from .api.directory import ListingIn
from .api.favorites import MAX_FAVORITES, FavoriteIn
from .api.features import MAX_PER_USER as MAX_FEATURES
from .api.features import FeatureIn
from .api.prefs import HOUR_CYCLES, LANGUAGES, REGIONS, check_ringtone
from .api.speeddial import SpeedDialIn
from .models import Favorite, User
from .models_contacts import Contact, ContactNumber, bump_rev
from .models_directory import DirectoryListing
from .models_features import FeatureButton
from .models_prefs import UserPrefs
from .models_screening import MAX_BLOCKED, BlockedNumber, ScreeningPrefs, loads_list
from .models_speeddial import SpeedDial
from .models_uiprefs import MAX_UI_PREFS_BYTES, UserUiPrefs
from .schemas import BlockIn, ScreeningPrefsIn

FORMAT = "dialdeck-export"
VERSION = 1
MAX_IMPORT_BYTES = 5 * 1024 * 1024
SECTIONS = (
    "account",
    "prefs",
    "contacts",
    "favorites",
    "speed_dials",
    "feature_buttons",
    "screening",
    "directory",
    "ui_prefs",
)
RE_ENTER = [
    "SIP account passwords (each line)",
    "CardDAV account passwords",
    "LDAP bind passwords",
    "Webhook and push secrets",
    "Two-factor authentication and your DialDeck password",
]

# ---- portable UI prefs -----------------------------------------------------------------------------------------------

UI_KEY_RE = re.compile(r"^dialdeck\.[A-Za-z0-9._-]{1,80}$")
# Never synced, whatever a client sends: device ids, audio choices, app lock, permission primers, private activity.
UI_DENY_PREFIXES = (
    "dialdeck.intercom",  # who may auto-answer is a per-device decision
    "dialdeck.dev.",
    "dialdeck.audio",
    "dialdeck.applock",
    "dialdeck.kiosk",  # a kiosk device flag belongs to this browser only
    "dialdeck.lock",
    "dialdeck.primed.",
    "dialdeck.callnote.",
    "dialdeck.recents",
    "dialdeck.dial.",
    "dialdeck.mic.",
    "dialdeck.ringcheck",
    "dialdeck.settingsGroup",
)


def validate_ui_prefs(data: Any) -> dict[str, str]:
    """The prefs map, or ValueError. Keys are `dialdeck.<name>`, values strings; the whole document is <= 16 KB."""
    if not isinstance(data, dict):
        raise ValueError("settings must be an object")
    out: dict[str, str] = {}
    for k, v in data.items():
        if not isinstance(k, str) or not UI_KEY_RE.fullmatch(k):
            raise ValueError("a setting has an invalid name")
        if k == "dialdeck.dial" or k.startswith(UI_DENY_PREFIXES) or ".." in k:
            raise ValueError("that setting is device-specific and is not synced")
        if not isinstance(v, str) or len(v) > 4096 or any(ord(c) < 32 and c not in "\n\t" for c in v):
            raise ValueError("a setting has an invalid value")
        out[k] = v
    if len(json.dumps(out, separators=(",", ":")).encode()) > MAX_UI_PREFS_BYTES:
        raise ValueError("settings are larger than 16 KB")
    return out


def now_ms() -> int:
    return int(time.time() * 1000)


# ---- export ----------------------------------------------------------------------------------------------------------


async def build_export(db: AsyncSession, user: User) -> dict:
    uid = user.id
    prefs = await db.get(UserPrefs, uid)
    prefs_out = {"ringtone": "", "ring_region": "", "language": "", "hour_cycle": "", "week_start": -1}
    if prefs:
        prefs_out = {
            "ringtone": prefs.ringtone if prefs.ringtone.startswith("builtin:") else "",  # custom tones are files
            "ring_region": prefs.ring_region,
            "language": prefs.language,
            "hour_cycle": prefs.hour_cycle,
            "week_start": prefs.week_start,
        }
    nums: dict[int, list[ContactNumber]] = {}
    for n in await db.scalars(select(ContactNumber).where(ContactNumber.owner_id == uid)):
        nums.setdefault(n.contact_id, []).append(n)
    contacts = []
    for c in await db.scalars(select(Contact).where(Contact.owner_id == uid).order_by(Contact.id)):
        contacts.append(
            {
                "name": c.name,
                "company": c.company,
                "notes": c.notes,
                "ringtone": c.ringtone if c.ringtone.startswith("builtin:") else "",
                "numbers": [
                    {"label": n.label, "number": n.number} for n in sorted(nums.get(c.id, []), key=lambda n: n.position)
                ],
            }
        )
    favorites = [
        {"name": f.name, "number": f.number}
        for f in await db.scalars(
            select(Favorite).where(Favorite.owner_id == uid).order_by(Favorite.position, Favorite.id)
        )
    ]
    speed = [
        {"digit": s.digit, "label": s.label, "number": s.number}
        for s in await db.scalars(select(SpeedDial).where(SpeedDial.owner_id == uid).order_by(SpeedDial.digit))
    ]
    buttons, scoped = [], 0
    for b in await db.scalars(
        select(FeatureButton).where(FeatureButton.owner_id == uid).order_by(FeatureButton.position, FeatureButton.id)
    ):
        if b.profile_id is not None or b.contact_id is not None:
            scoped += 1  # tied to a line or contact id of this server: not portable
            continue
        buttons.append({"label": b.label, "kind": b.kind, "template": b.template, "where": b.where})
    blocked = [
        {"number": b.digits, "label": b.label}
        for b in await db.scalars(select(BlockedNumber).where(BlockedNumber.owner_id == uid).order_by(BlockedNumber.id))
    ]
    sp = await db.get(ScreeningPrefs, uid)
    screening_prefs = {
        "anonymous": "allow",
        "quiet_enabled": False,
        "quiet": [],
        "timezone": "",
        "bypass_favorites": True,
    }
    if sp:
        screening_prefs = {
            "anonymous": sp.anonymous,
            "quiet_enabled": sp.quiet_enabled,
            "quiet": loads_list(sp.quiet_json),
            "timezone": sp.timezone,
            "bypass_favorites": sp.bypass_favorites,
        }  # bypass_contacts are contact ids of this server: left out
    dl = await db.get(DirectoryListing, uid)
    ui = await db.get(UserUiPrefs, uid)
    try:
        ui_data = json.loads(ui.json) if ui else {}
    except ValueError:
        ui_data = {}
    return {
        "format": FORMAT,
        "version": VERSION,
        "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "account": {"display_name": user.display_name, "avatar_color": user.avatar_color},
        "prefs": prefs_out,
        "contacts": contacts,
        "favorites": favorites,
        "speed_dials": speed,
        "feature_buttons": buttons,
        "screening": {"blocked": blocked, "prefs": screening_prefs},
        "directory": {
            "listed": bool(dl and dl.listed),
            "display_name": dl.display_name if dl else "",
            "extension": dl.extension if dl else "",
        },
        "ui_prefs": {"updated_at": ui.updated_at if ui else 0, "data": ui_data},
        "re_enter": RE_ENTER,
        "not_included": {"feature_buttons_tied_to_a_line_or_contact": scoped},
    }


# ---- import ----------------------------------------------------------------------------------------------------------


def _msg(e: ValidationError | ValueError) -> str:
    if isinstance(e, ValidationError):
        first = e.errors()[0]
        where = ".".join(str(p) for p in first["loc"][-2:])
        return f"{where}: {first['msg'].removeprefix('Value error, ')}"[:200]
    return str(e)[:200]


def _validated(model: type[BaseModel], items: Any, limit: int, what: str) -> list:
    if not isinstance(items, list):
        raise ValueError(f"{what} must be a list")
    if len(items) > limit:
        raise ValueError(f"{what}: at most {limit} entries")
    out = []
    for i, it in enumerate(items):
        if not isinstance(it, dict):
            raise ValueError(f"{what} #{i + 1} is not an object")
        try:
            out.append(model.model_validate(it))
        except ValidationError as e:
            raise ValueError(f"{what} #{i + 1}: {_msg(e)}") from None
    return out


def _res(new: int = 0, duplicate: int = 0) -> dict:
    return {"new": new, "duplicate": duplicate, "error": None}


async def _account(db: AsyncSession, user: User, data: Any, apply: bool) -> dict:
    if not isinstance(data, dict):
        raise ValueError("account must be an object")
    name = str(data.get("display_name", "")).strip()
    color = str(data.get("avatar_color", ""))
    if len(name) > 80 or any(ord(c) < 32 for c in name):
        raise ValueError("display name is invalid")
    if color and not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        raise ValueError("avatar colour is invalid")
    new = 0
    if name and not user.display_name:
        new += 1
        if apply:
            user.display_name = name
    if color and not user.avatar_color and not user.avatar_file:
        new += 1
        if apply:
            user.avatar_color = color.lower()
    return _res(new)


async def _prefs(db: AsyncSession, user: User, data: Any, apply: bool) -> dict:
    if not isinstance(data, dict):
        raise ValueError("prefs must be an object")
    ringtone, region, language = data.get("ringtone", ""), data.get("ring_region", ""), data.get("language", "")
    hour, week = data.get("hour_cycle", ""), data.get("week_start", -1)
    if not all(isinstance(x, str) for x in (ringtone, region, language, hour)) or not isinstance(week, int):
        raise ValueError("prefs has a wrong type")
    if ringtone and not (ringtone.startswith("builtin:") and await check_ringtone(ringtone, user, db)):
        ringtone = ""  # unknown tone on this server: leave the default
    if region not in REGIONS or language not in LANGUAGES or hour not in HOUR_CYCLES or isinstance(week, bool):
        raise ValueError("prefs has an unknown value")
    if not -1 <= week <= 6:
        raise ValueError("prefs has an unknown first day of week")
    row = await db.get(UserPrefs, user.id)
    new = 0
    wanted = {"ringtone": ringtone, "ring_region": region, "language": language, "hour_cycle": hour, "week_start": week}
    defaults = {"ringtone": "", "ring_region": "", "language": "", "hour_cycle": "", "week_start": -1}
    fill = {k: v for k, v in wanted.items() if v != defaults[k] and (row is None or getattr(row, k) == defaults[k])}
    new = len(fill)
    if apply and fill:
        if row is None:
            row = UserPrefs(user_id=user.id, **{**defaults, **fill})
            db.add(row)
        else:
            for k, v in fill.items():
                setattr(row, k, v)
    return _res(new)


async def _contacts(db: AsyncSession, user: User, data: Any, apply: bool) -> dict:
    items = _validated(ContactIn, data, MAX_CONTACTS, "contacts")
    dups = await _dups(db, user)
    todo: list[ContactIn] = []
    skipped = 0
    for c in items:
        c.preferred_profile_id = None  # line ids belong to the exporting server
        if c.ringtone and not (c.ringtone.startswith("builtin:") and await check_ringtone(c.ringtone, user, db)):
            c.ringtone = ""
        dup = bool(c.numbers) and any(dups.has(n.number) for n in c.numbers)
        for n in c.numbers:
            dups.add(n.number)
        if dup:
            skipped += 1
        else:
            todo.append(c)
    have = await db.scalar(select(func.count()).where(Contact.owner_id == user.id)) or 0
    if have + len(todo) > MAX_CONTACTS:
        raise ValueError(f"contacts: up to {MAX_CONTACTS} in total")
    if apply:
        for c in todo:
            row = Contact(owner_id=user.id, name=c.name, company=c.company, notes=c.notes, ringtone=c.ringtone)
            db.add(row)
            await db.flush()
            _set_numbers(db, row, user, c.numbers)
        if todo:
            await bump_rev(db, user.id)
    return _res(len(todo), skipped)


async def _favorites(db: AsyncSession, user: User, data: Any, apply: bool) -> dict:
    items = _validated(FavoriteIn, data, MAX_FAVORITES, "favorites")
    rows = list(await db.scalars(select(Favorite).where(Favorite.owner_id == user.id)))
    seen = {f.number.lower() for f in rows}
    todo, skipped = [], 0
    for f in items:
        if f.number.lower() in seen:
            skipped += 1
        else:
            seen.add(f.number.lower())
            todo.append(f)
    if len(rows) + len(todo) > MAX_FAVORITES:
        raise ValueError(f"favorites: up to {MAX_FAVORITES} in total")
    if apply:
        for i, f in enumerate(todo):
            db.add(Favorite(owner_id=user.id, name=f.name, number=f.number, position=len(rows) + i))
    return _res(len(todo), skipped)


class _SpeedItem(SpeedDialIn):
    digit: int


async def _speed_dials(db: AsyncSession, user: User, data: Any, apply: bool) -> dict:
    items = _validated(_SpeedItem, data, 8, "speed_dials")
    have = {s.digit: s for s in await db.scalars(select(SpeedDial).where(SpeedDial.owner_id == user.id))}
    new = skipped = 0
    seen: set[int] = set()
    for s in items:
        if s.digit not in range(2, 10) or s.digit in seen:
            raise ValueError("speed_dials: slots are 2 to 9, once each")
        seen.add(s.digit)
        if s.digit in have:
            skipped += 1  # keep the slot the user already set
            continue
        new += 1
        if apply:
            db.add(SpeedDial(owner_id=user.id, digit=s.digit, label=s.label, number=s.number))
    return _res(new, skipped)


async def _feature_buttons(db: AsyncSession, user: User, data: Any, apply: bool) -> dict:
    items = _validated(FeatureIn, data, MAX_FEATURES, "feature_buttons")
    rows = list(await db.scalars(select(FeatureButton).where(FeatureButton.owner_id == user.id)))
    seen = {(b.kind, b.template, b.label.lower(), b.profile_id, b.contact_id) for b in rows}
    last = max((b.position for b in rows), default=0)
    todo, skipped = [], 0
    for b in items:
        key = (b.kind, b.template, b.label.lower(), None, None)  # imported buttons are never scoped
        if key in seen:
            skipped += 1
        else:
            seen.add(key)
            todo.append(b)
    if len(rows) + len(todo) > MAX_FEATURES:
        raise ValueError(f"feature_buttons: at most {MAX_FEATURES} in total")
    if apply:
        for i, b in enumerate(todo):
            db.add(
                FeatureButton(
                    owner_id=user.id,
                    label=b.label,
                    kind=b.kind,
                    template=b.template,
                    where=b.where,
                    position=last + 1 + i,
                )
            )
    return _res(len(todo), skipped)


async def _screening(db: AsyncSession, user: User, data: Any, apply: bool) -> dict:
    if not isinstance(data, dict):
        raise ValueError("screening must be an object")
    blocked = _validated(BlockIn, data.get("blocked", []), MAX_BLOCKED, "screening.blocked")
    prefs_raw = data.get("prefs")
    prefs = None
    if prefs_raw is not None:
        if not isinstance(prefs_raw, dict):
            raise ValueError("screening.prefs must be an object")
        try:
            prefs = ScreeningPrefsIn.model_validate({**prefs_raw, "bypass_contacts": []})
        except ValidationError as e:
            raise ValueError(f"screening.prefs: {_msg(e)}") from None
    have = set(await db.scalars(select(BlockedNumber.digits).where(BlockedNumber.owner_id == user.id)))
    todo: dict[str, BlockIn] = {}
    skipped = 0
    for b in blocked:
        if b.number in have or b.number in todo:
            skipped += 1
        else:
            todo[b.number] = b
    if len(have) + len(todo) > MAX_BLOCKED:
        raise ValueError(f"screening.blocked: up to {MAX_BLOCKED} in total")
    new = len(todo)
    existing = await db.get(ScreeningPrefs, user.id)
    if prefs is not None and existing is None and (prefs.anonymous != "allow" or prefs.quiet_enabled or prefs.quiet):
        new += 1
        if apply:
            db.add(
                ScreeningPrefs(
                    user_id=user.id,
                    anonymous=prefs.anonymous,
                    quiet_enabled=prefs.quiet_enabled,
                    quiet_json=json.dumps([w.model_dump() for w in prefs.quiet]),
                    timezone=prefs.timezone,
                    bypass_favorites=prefs.bypass_favorites,
                    bypass_contacts_json="[]",
                )
            )
    if apply:
        for b in todo.values():
            db.add(BlockedNumber(owner_id=user.id, digits=b.number, label=b.label))
    return _res(new, skipped)


async def _directory(db: AsyncSession, user: User, data: Any, apply: bool) -> dict:
    if not isinstance(data, dict):
        raise ValueError("directory must be an object")
    try:
        body = ListingIn.model_validate({**data, "profile_id": None})
    except ValidationError as e:
        raise ValueError(_msg(e)) from None
    if body.listed and not body.extension:
        raise ValueError("directory: an extension is needed to be listed")
    if await db.get(DirectoryListing, user.id) is not None or not (body.listed or body.display_name or body.extension):
        return _res(0, 1 if body.listed else 0)  # the user's own listing wins
    if apply:
        db.add(
            DirectoryListing(
                user_id=user.id, listed=body.listed, display_name=body.display_name, extension=body.extension
            )
        )
    return _res(1)


async def _ui_prefs(db: AsyncSession, user: User, data: Any, apply: bool) -> dict:
    if not isinstance(data, dict):
        raise ValueError("ui_prefs must be an object")
    incoming = validate_ui_prefs(data.get("data", {}))
    row = await db.get(UserUiPrefs, user.id)
    try:
        cur = json.loads(row.json) if row else {}
    except ValueError:
        cur = {}
    add = {k: v for k, v in incoming.items() if k not in cur}
    if add and apply:
        merged = validate_ui_prefs({**cur, **add})
        if row is None:
            row = UserUiPrefs(user_id=user.id)
            db.add(row)
        row.json = json.dumps(merged, separators=(",", ":"))
        row.updated_at = now_ms()
    return _res(len(add), len(incoming) - len(add))


HANDLERS = {
    "account": _account,
    "prefs": _prefs,
    "contacts": _contacts,
    "favorites": _favorites,
    "speed_dials": _speed_dials,
    "feature_buttons": _feature_buttons,
    "screening": _screening,
    "directory": _directory,
    "ui_prefs": _ui_prefs,
}


def parse_document(raw: bytes) -> dict:
    """The decoded export, or ValueError. The size cap is enforced by the caller before this runs."""
    try:
        doc = json.loads(raw)
    except (ValueError, RecursionError):
        raise ValueError("This is not a DialDeck export file") from None
    if not isinstance(doc, dict) or doc.get("format") != FORMAT:
        raise ValueError("This is not a DialDeck export file")
    if doc.get("version") != VERSION:
        raise ValueError("This export was made by a newer or unknown version")
    return doc


async def run_import(db: AsyncSession, user: User, doc: dict, apply: bool) -> dict:
    """Per-section counts. With apply=False nothing is written. Each section commits (or rolls back) by itself."""
    sections: dict[str, dict] = {}
    changed = False
    for name in SECTIONS:
        if name not in doc:
            continue
        try:
            res = await HANDLERS[name](db, user, doc[name], apply)
            if apply:
                await db.commit()
                changed = changed or bool(res["new"])
            else:
                await db.rollback()
        except (ValueError, ValidationError) as e:
            await db.rollback()
            res = {"new": 0, "duplicate": 0, "error": _msg(e)}
        except Exception:  # noqa: BLE001  (a database error must not leave a half-written section)
            await db.rollback()
            res = {"new": 0, "duplicate": 0, "error": "could not be saved"}
        await db.refresh(user)  # commit / rollback expired it; the next section needs its id
        sections[name] = res
    return {"applied": apply, "sections": sections, "changed": changed}
