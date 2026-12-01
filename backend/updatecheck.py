"""Optional "is there a newer DialDeck?" check (#67). Off by default; with it off nothing ever leaves the server.

Register in main.py next to support: `app_settings.register(updatecheck.GROUP, updatecheck.SETTINGS)`.

When an admin turns `UPDATE_CHECK` on, the first admin request to `GET /api/about/update` (never a background task, never
a user's request) asks GitHub's releases API for the latest release of mzac/dialdeck, at most once per 24 hours, and
caches the answer in memory. The request goes through backend/netguard.py with a fixed allowlist of exactly
`api.github.com` (like Web Push's fixed list: the admin need not add it to the outbound hosts, and private ranges stay
refused). It carries no cookie, no instance id and no version: only a generic `User-Agent: DialDeck` (GitHub requires
one) and the Accept header."""

import json
import re
import time

from . import config, netguard

GROUP = ("updates", "Updates")
HOST = "api.github.com"
API_URL = f"https://{HOST}/repos/mzac/dialdeck/releases/latest"
URL_PREFIX = "https://github.com/mzac/dialdeck/"
INTERVAL = 24 * 3600
_TAG_RE = re.compile(r"v?(\d{1,4})\.(\d{1,4})\.(\d{1,4})")

# Last answer: {"latest": "1.2.0", "url": "...", "checked_at": epoch seconds}; checked_at moves on a failed attempt too,
# so a failing GitHub is not hit more than once per 24 hours either.
_state: dict = {}
_attempted = 0.0


def build_settings() -> dict:
    from .settings import Spec as S

    return {
        "UPDATE_CHECK": S(
            "UPDATE_CHECK",
            "bool",
            False,
            "updates",
            "Check for updates",
            "Once a day, ask GitHub (api.github.com) whether a newer DialDeck release exists and tell admins on the "
            "About page. Sends no identifying information. Off by default: nothing is sent while this is off.",
        )
    }


SETTINGS = build_settings()


def enabled() -> bool:
    from . import settings

    if "UPDATE_CHECK" in settings.SPECS:
        return bool(settings.get("UPDATE_CHECK"))
    import os

    return os.getenv("UPDATE_CHECK", "").strip().lower() in ("1", "true", "yes", "on")


def parse_version(tag: str) -> tuple[int, int, int] | None:
    m = _TAG_RE.fullmatch((tag or "").strip())
    return (int(m[1]), int(m[2]), int(m[3])) if m else None


def is_newer(latest: str, current: str) -> bool:
    a, b = parse_version(latest), parse_version(current)
    return bool(a and b and a > b)  # a dev / unknown current version never claims an update


async def _fetch() -> dict | None:
    r = await netguard.fetch(
        API_URL,
        headers={"Accept": "application/vnd.github+json"},
        max_bytes=256 * 1024,
        timeout=8,
        purpose="update-check",
        allowed=HOST,
        allow_private=False,
        follow_redirects=False,
    )
    if r.status != 200:
        return None
    data = json.loads(r.body)
    tag = str(data.get("tag_name", ""))
    if parse_version(tag) is None:
        return None
    url = str(data.get("html_url", ""))
    if not url.startswith(URL_PREFIX):
        url = f"{URL_PREFIX}releases/tag/{tag}"
    return {"latest": tag.lstrip("v"), "url": url}


async def status() -> dict:
    """The /api/about/update payload. Makes the (single, cached) request only when enabled and 24 h have passed."""
    global _attempted
    on = enabled()
    if on and time.time() - _attempted >= INTERVAL:
        _attempted = time.time()
        try:
            found = await _fetch()
        except (netguard.NetguardError, ValueError, TypeError, AttributeError):
            found = None
        if found:
            _state.update(found, checked_at=int(_attempted))
    current = config.VERSION
    latest = _state.get("latest") if on else None
    return {
        "enabled": on,
        "current": current,
        "latest": latest,
        "url": _state.get("url") if latest else None,
        "checked_at": _state.get("checked_at") if on else None,
        "available": bool(latest and is_newer(latest, current)),
    }


def reset() -> None:
    """For tests."""
    global _attempted
    _state.clear()
    _attempted = 0.0
