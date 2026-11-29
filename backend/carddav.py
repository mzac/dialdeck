"""Read-only CardDAV sync. All network I/O goes through `netguard.fetch`.

Per user: up to 3 accounts, 5000 cards each. Discovery finds the addressbook (well-known, principal, home-set), then
`sync-collection` (RFC 6578) keeps a token; servers without it fall back to getctag + addressbook-query (etag diff).
Changed cards come through `addressbook-multiget`, are parsed with `contacts_io.parse_vcard` and cached in
`carddav_cards`. The user's own contacts are never touched: remote cards are a separate read-only source.
"""

import asyncio
import base64
import hashlib
import json
import logging
import random
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from urllib.parse import quote, unquote, urljoin, urlsplit

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from . import contacts_io, crypto, netguard, settings
from .models_carddav import CarddavAccount, CarddavCard
from .models_contacts import bump_rev

log = logging.getLogger("dialdeck.carddav")

MAX_ACCOUNTS = 3
MAX_CARDS = 5000
MAX_CARD_BYTES = 256 * 1024
MAX_RESPONSE = 10 * 1024 * 1024
MAX_LISTING = 4 * 1024 * 1024  # sync-collection / etag listings
MAX_PROPFIND = 2 * 1024 * 1024
MAX_ELEMENTS = 200_000
SYNC_DEADLINE = 300.0  # seconds for one account
MULTIGET_BATCH = 50
GROUP = ("directories", "Address books & directories")

D = "{DAV:}"
C = "{urn:ietf:params:xml:ns:carddav}"
CS = "{http://calendarserver.org/ns/}"


class DavError(Exception):
    """A CardDAV-level failure. The message is shown to the user."""


def _ca_pem(v: str) -> str:
    v = v.strip()
    if v and not v.startswith("/") and "BEGIN CERTIFICATE" not in v:
        raise ValueError("paste a PEM certificate (or give a file path)")
    return v


def settings_specs() -> dict:
    from .settings import Spec

    specs = {
        s.key: s
        for s in [
            Spec("CARDDAV_ENABLED", "bool", True, "directories", "CardDAV address books",
                 "Let users add read-only CardDAV address books (Nextcloud, Radicale, iCloud...). Servers must also "
                 "be on the allowed outbound hosts list."),
            Spec("CARDDAV_SYNC_MINUTES", "int", 60, "directories", "CardDAV sync interval (minutes)",
                 "How often address books refresh in the background (15 to 1440). Users can also sync on demand.",
                 min=15, max=1440),
            Spec("CARDDAV_CA_PEM", "str", "", "directories", "CardDAV CA certificate",
                 "Optional extra CA (PEM text or a file path) trusted for CardDAV servers with a private CA.",
                 validate=_ca_pem),
        ]
    }  # fmt: skip
    specs.update(netguard.settings_specs())
    return specs


def _cfg(key: str, default):
    return settings.get(key) if key in settings.SPECS else default


def enabled() -> bool:
    return bool(_cfg("CARDDAV_ENABLED", True))


def _ca() -> str | None:
    v = str(_cfg("CARDDAV_CA_PEM", "") or "").strip()
    if v.startswith("/"):
        try:
            return open(v).read()
        except OSError:
            raise DavError("the CardDAV CA file cannot be read") from None
    return v or None


# ---- XML ---------------------------------------------------------------------------------------------------------


def parse_xml(body: bytes) -> ET.Element:
    """Refuse DTDs/entities outright (billion laughs, XXE), then parse with an element-count cap (tiny-element bombs
    cost ~30 bytes of RSS per byte of input otherwise). Callers have already capped the size."""
    probe = body.replace(b"\x00", b"").lower()
    if b"<!doctype" in probe or b"<!entity" in probe:
        raise DavError("the server sent XML with a DTD, which is refused")
    parser = ET.XMLPullParser(events=("start",))
    root: ET.Element | None = None
    count = 0
    try:
        for i in range(0, len(body), 16384):
            parser.feed(body[i : i + 16384])
            for _, el in parser.read_events():
                root = el if root is None else root
                count += 1
            if count > MAX_ELEMENTS:
                raise DavError("the server sent an oversized XML document, which is refused")
        parser.close()
    except ET.ParseError:
        raise DavError("the server sent invalid XML") from None
    if root is None:
        raise DavError("the server sent invalid XML")
    return root


def _multistatus(body: bytes) -> tuple[list[dict], str]:
    """-> (responses, sync_token). Each response: {href, status, props{tag: Element}} (only 200 propstats)."""
    root = parse_xml(body)
    out = []
    for r in root.findall(f"{D}response"):
        href = (r.findtext(f"{D}href") or "").strip()
        st = r.findtext(f"{D}status") or ""
        props: dict[str, ET.Element] = {}
        for ps in r.findall(f"{D}propstat"):
            if " 200" in (ps.findtext(f"{D}status") or ""):
                for p in ps.findall(f"{D}prop"):
                    for el in p:
                        props[el.tag] = el
        out.append({"href": href, "status": st, "props": props})
    return out, (root.findtext(f"{D}sync-token") or "").strip()


def _is_book(props: dict) -> bool:
    rt = props.get(f"{D}resourcetype")
    return rt is not None and rt.find(f"{C}addressbook") is not None


def _prop_href(props: dict, tag: str) -> str:
    el = props.get(tag)
    return ((el.findtext(f"{D}href") or "") if el is not None else "").strip()


def _xml_text(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


_NS = f'xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:carddav" xmlns:cs="http://calendarserver.org/ns/"'
PROPFIND = (
    f'<?xml version="1.0"?><d:propfind {_NS}><d:prop><d:resourcetype/><d:current-user-principal/>'
    "<c:addressbook-home-set/><cs:getctag/><d:sync-token/></d:prop></d:propfind>"
)


# ---- protocol ----------------------------------------------------------------------------------------------------


def _origin(u) -> tuple:
    """(scheme, host, port) with default ports filled in, so https://h and https://h:443 are one origin."""
    sch = u.scheme.lower()
    try:
        port = u.port or (443 if sch == "https" else 80)
    except ValueError:
        port = -1
    return sch, (u.hostname or "").lower(), port


class _Session:
    def __init__(self, acc: CarddavAccount, password: str):
        self.acc = acc
        self.ca = _ca()
        tok = base64.b64encode(f"{acc.username}:{password}".encode()).decode()
        self.auth = f"Basic {tok}"
        self.base = acc.url

    def abs(self, href: str, base: str | None = None) -> str:
        """Absolute URL for an href, which must stay on the account's origin (credentials never leave it)."""
        u = urljoin(base or self.base, href)
        if _origin(urlsplit(self.acc.url)) != _origin(urlsplit(u)):
            raise DavError("the server pointed to a different host, which is refused")
        return u

    async def dav(
        self, method: str, url: str, body: str, depth: str = "0", max_bytes: int = MAX_RESPONSE
    ) -> netguard.Response:
        r = await netguard.fetch(
            url, method=method, body=body.encode(), max_bytes=max_bytes, purpose="carddav", ca_pem=self.ca,
            headers={"Authorization": self.auth, "Content-Type": "application/xml; charset=utf-8", "Depth": depth},
        )  # fmt: skip
        if r.status == 401:
            raise DavError("sign-in refused: check the username and app password")
        if r.status == 403 and method == "PROPFIND":
            raise DavError("access denied by the server")
        if r.status == 404:
            raise DavError("address book not found (404): check the URL")
        if r.status not in (200, 207):
            raise DavError(f"the server answered {r.status}")
        return r

    async def propfind(self, url: str, depth: str) -> list[dict]:
        r = await self.dav("PROPFIND", url, PROPFIND, depth, MAX_PROPFIND)
        return _multistatus(r.body)[0]

    async def discover(self) -> str:
        url = self.acc.url
        if urlsplit(url).path in ("", "/"):
            url = urljoin(url, "/.well-known/carddav")
        first = await self.propfind(url, "0")
        if not first:
            raise DavError("no address book found at this URL")
        props = first[0]["props"]
        if _is_book(props):
            return url
        home = _prop_href(props, f"{C}addressbook-home-set")
        if not home:
            principal = _prop_href(props, f"{D}current-user-principal")
            if not principal:
                raise DavError("no address book found at this URL")
            p2 = await self.propfind(self.abs(principal, url), "0")
            home = _prop_href(p2[0]["props"], f"{C}addressbook-home-set") if p2 else ""
            if not home:
                raise DavError("the server did not list an address book home")
        home_url = self.abs(home, url)
        for e in await self.propfind(home_url, "1"):
            if _is_book(e["props"]):
                return self.abs(e["href"], home_url)
        raise DavError("this account has no address book")

    def _book_path(self) -> str:
        return urlsplit(self.acc.book_url).path.rstrip("/")

    def _href(self, raw: str) -> str | None:
        """Card path inside the book (never the book itself), else None."""
        p = urlsplit(self.abs(raw, self.acc.book_url)).path
        if not p.startswith(self._book_path() + "/") or p.rstrip("/") == self._book_path():
            return None
        return p

    async def sync_collection(self, token: str) -> tuple[dict[str, str], set[str], str]:
        body = (
            f'<?xml version="1.0"?><d:sync-collection xmlns:d="DAV:"><d:sync-token>{_xml_text(token)}</d:sync-token>'
            "<d:sync-level>1</d:sync-level><d:prop><d:getetag/></d:prop></d:sync-collection>"
        )
        r = await self.dav("REPORT", self.acc.book_url, body, "1", MAX_LISTING)
        resp, new_token = _multistatus(r.body)
        if not new_token:
            raise DavError("no sync token")
        changed, gone = {}, set()
        for e in resp:
            h = self._href(e["href"])
            if h is None:
                continue
            if " 404" in e["status"]:
                gone.add(h)
            else:
                et = e["props"].get(f"{D}getetag")
                changed[h] = (et.text or "").strip() if et is not None else ""
        return changed, gone, new_token

    async def book_state(self) -> tuple[str, str]:
        resp = await self.propfind(self.acc.book_url, "0")
        props = resp[0]["props"] if resp else {}
        txt = lambda t: ((props[t].text or "").strip() if t in props else "")  # noqa: E731
        return txt(f"{CS}getctag"), txt(f"{D}sync-token")

    async def list_etags(self) -> dict[str, str]:
        body = f'<?xml version="1.0"?><c:addressbook-query {_NS}><d:prop><d:getetag/></d:prop></c:addressbook-query>'
        r = await self.dav("REPORT", self.acc.book_url, body, "1", MAX_LISTING)
        out = {}
        for e in _multistatus(r.body)[0]:
            h = self._href(e["href"])
            if h is not None:
                et = e["props"].get(f"{D}getetag")
                out[h] = (et.text or "").strip() if et is not None else ""
        return out

    async def multiget(self, hrefs: list[str]) -> dict[str, tuple[str, str]]:
        hs = "".join(f"<d:href>{_xml_text(quote(h, safe='/%:@!$&()*+,;=-._~'))}</d:href>" for h in hrefs)
        body = (
            f'<?xml version="1.0"?><c:addressbook-multiget {_NS}><d:prop><d:getetag/><c:address-data/></d:prop>'
            f"{hs}</c:addressbook-multiget>"
        )
        r = await self.dav("REPORT", self.acc.book_url, body, "1")
        asked = {unquote(h): h for h in hrefs}
        out = {}
        for e in _multistatus(r.body)[0]:
            h = self._href(e["href"])
            data = e["props"].get(f"{C}address-data")
            if h is None or data is None or unquote(h) not in asked:  # only what this batch asked for
                continue
            h = asked[unquote(h)]
            et = e["props"].get(f"{D}getetag")
            out[h] = ((et.text or "").strip() if et is not None else "", data.text or "")
        return out


# ---- cards -------------------------------------------------------------------------------------------------------


def _card_fields(vcard: str) -> tuple[str, str, list[dict]]:
    """(name, company, numbers) for one remote card; ("", "", []) when it has no usable name or number."""
    from .api.contacts import NumberIn, number_digits

    if len(vcard.encode()) > MAX_CARD_BYTES:
        return "", "", []
    try:
        cards, _ = contacts_io.parse_vcard(vcard)
    except ValueError:
        return "", "", []
    if not cards:
        return "", "", []
    c = cards[0]
    nums: list[dict] = []
    for n in c["numbers"][:30]:
        num = n["number"].strip()
        if num.lower().startswith(("sip:", "sips:")):
            num = num.split(":", 1)[1]
        try:
            ni = NumberIn(
                label=n["label"] if n["label"] in ("mobile", "work", "home", "other", "sip") else "other", number=num
            )
        except ValueError:
            continue
        if all(x["number"] != ni.number for x in nums):
            nums.append({"label": ni.label, "number": ni.number, "digits": number_digits(ni.number)})
    clean = lambda s: re.sub(r"[\x00-\x1f]", "", s).strip()[:80]  # noqa: E731
    name = clean(c["name"])
    return (name, clean(c["company"]), nums[:10]) if name and nums else ("", "", [])


def _digits_idx(nums: list[dict]) -> str:
    ds = [n["digits"] for n in nums if n["digits"]]
    return "|" + "|".join(ds) + "|" if ds else ""


# ---- sync --------------------------------------------------------------------------------------------------------

_locks: dict[int, asyncio.Lock] = {}


def forget_account(account_id: int) -> None:
    """Drop the per-account lock once the account is deleted."""
    _locks.pop(account_id, None)


async def sync_account(db: AsyncSession, account_id: int) -> CarddavAccount | None:
    """Sync one account. Errors are recorded on the account (last_error) rather than raised."""
    lock = _locks.setdefault(account_id, asyncio.Lock())
    async with lock:
        acc = await db.get(CarddavAccount, account_id)
        if not acc:
            return None
        try:
            if not enabled():
                raise DavError("CardDAV is turned off by the admin")
            try:
                async with asyncio.timeout(SYNC_DEADLINE):
                    await _sync(db, acc)
            except TimeoutError:
                raise DavError("the sync took too long and was stopped") from None
            acc.last_error = ""
        except (DavError, netguard.NetguardError) as e:
            await db.rollback()
            acc = await db.get(CarddavAccount, account_id)
            if acc:
                acc.last_error = str(e)[:300]
        except Exception:  # never let one account break the loop
            log.exception("carddav sync failed")
            await db.rollback()
            acc = await db.get(CarddavAccount, account_id)
            if acc:
                acc.last_error = "unexpected error while syncing (see the server log)"
        if acc:
            acc.last_sync_at = datetime.now(timezone.utc)
            await db.commit()
        return acc


async def _sync(db: AsyncSession, acc: CarddavAccount) -> None:
    s = _Session(
        acc, crypto.decrypt(acc.secret_ciphertext, crypto.ctx_carddav(acc.owner_id)) if acc.secret_ciphertext else ""
    )
    if not acc.book_url:
        acc.book_url = await s.discover()
    existing = {c.href: c for c in await db.scalars(select(CarddavCard).where(CarddavCard.account_id == acc.id))}

    listing: dict[str, str]
    gone: set[str] = set()
    token, ctag = "", ""
    full = True
    try:
        listing, gone, token = await s.sync_collection(acc.sync_token)
        full = not acc.sync_token
    except DavError as e:
        if "sign-in" in str(e) or "denied" in str(e):
            raise
        # no usable sync-collection (or a stale token): ctag + etag diff
        ctag, token = await s.book_state()
        if ctag and ctag == acc.ctag and existing:
            acc.sync_token = token or acc.sync_token
            return
        listing = await s.list_etags()
    if full:
        gone = set(existing) - set(listing)
    if len(existing) - len(gone & set(existing)) + len([h for h in listing if h not in existing]) > MAX_CARDS:
        raise DavError(f"this address book has more than {MAX_CARDS} contacts")
    want = [h for h, et in listing.items() if h not in existing or not et or existing[h].etag != et]

    fetched: dict[str, tuple[str, str]] = {}
    for i in range(0, len(want), MULTIGET_BATCH):
        fetched.update(await s.multiget(want[i : i + MULTIGET_BATCH]))

    if len(existing) - len(gone & set(existing)) + len([h for h in fetched if h not in existing]) > MAX_CARDS:
        raise DavError(f"this address book has more than {MAX_CARDS} contacts")
    changed = bool(gone & set(existing))
    for h in gone & set(existing):
        await db.delete(existing[h])
    for h, (etag, data) in fetched.items():
        name, company, nums = _card_fields(data)
        etag = etag or hashlib.sha1(data.encode()).hexdigest()
        row = existing.get(h)
        if row is None:
            row = CarddavCard(account_id=acc.id, owner_id=acc.owner_id, href=h)
            db.add(row)
        row.etag, row.name, row.company = etag, name, company
        row.numbers_json, row.digits_idx = json.dumps(nums), _digits_idx(nums)
        changed = True
    await db.flush()
    acc.card_count = (
        await db.scalar(
            select(func.count())
            .select_from(CarddavCard)
            .where(CarddavCard.account_id == acc.id, CarddavCard.name != "")
        )
        or 0
    )
    acc.sync_token = token if token else ""
    acc.ctag = ctag
    if changed:
        acc.rev += 1
        await bump_rev(db, acc.owner_id)


async def clear_cards(db: AsyncSession, acc: CarddavAccount) -> None:
    await db.execute(delete(CarddavCard).where(CarddavCard.account_id == acc.id))
    acc.book_url = acc.sync_token = acc.ctag = ""
    acc.card_count = 0
    acc.rev += 1
    await bump_rev(db, acc.owner_id)


async def lookup_name(db: AsyncSession, owner_id: int, number: str) -> str | None:
    """Name of the CardDAV card holding `number` (suffix match on 7+ digits), for caller-ID fallbacks."""
    digits = re.sub(r"\D", "", number.split("@")[0])
    if len(digits) < 3:
        return None
    tail = digits[-7:]
    rows = await db.scalars(
        select(CarddavCard).where(CarddavCard.owner_id == owner_id, CarddavCard.digits_idx.contains(tail))
    )
    for c in rows:
        for d in c.digits_idx.strip("|").split("|"):
            if d and (d == digits or (len(d) >= 7 and len(digits) >= 7 and (d.endswith(digits) or digits.endswith(d)))):
                return c.name
    return None


# ---- background loop ---------------------------------------------------------------------------------------------


async def sync_all_due() -> None:
    from . import database

    if not enabled():
        return
    interval = max(15, int(_cfg("CARDDAV_SYNC_MINUTES", 60)))
    async with database.SessionLocal() as db:
        ids = list(await db.scalars(select(CarddavAccount.id).where(CarddavAccount.enabled.is_(True))))
    for aid in ids:  # one account at a time
        async with database.SessionLocal() as db:
            acc = await db.get(CarddavAccount, aid)
            if not acc:
                continue
            if acc.last_sync_at:
                last = acc.last_sync_at if acc.last_sync_at.tzinfo else acc.last_sync_at.replace(tzinfo=timezone.utc)
                if (datetime.now(timezone.utc) - last).total_seconds() < interval * 60 * 0.8:
                    continue
            await sync_account(db, aid)
        await asyncio.sleep(random.uniform(0, 3))


async def sync_loop() -> None:
    """Lifespan hook: `task = asyncio.create_task(carddav.sync_loop())`; cancel it on shutdown."""
    await asyncio.sleep(random.uniform(30, 90))
    while True:
        try:
            await sync_all_due()
        except Exception:
            log.exception("carddav loop")
        minutes = max(15, int(_cfg("CARDDAV_SYNC_MINUTES", 60)))
        await asyncio.sleep(minutes * 60 * random.uniform(0.9, 1.1) / 4)  # wakes 4x per interval, syncs what is due
