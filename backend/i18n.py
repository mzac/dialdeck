"""Server-side strings for push notifications, in the recipient's language (`user_prefs.language`).

The service worker only displays what the server sends: `localize()` adds the final `title`/`body` text (from the
`tk`/`bk` keys a caller sets) and an `s` dict of the fixed strings the worker needs (action buttons, "Unknown caller"),
so a push is rendered in the language of the user it is addressed to, not of the device's browser.

`en` is complete and the source of truth. The other languages are stubs for the translation batch: a missing key falls
back to English. Messages use `{name}` placeholders only (no ICU), replaced literally (never `str.format`).
"""

from __future__ import annotations

import json
from pathlib import Path

SUPPORTED = ("en", "fr", "es", "de", "pt-BR", "ar")
DEFAULT = "en"

EN: dict[str, str] = {
    "push.call.unknown": "Unknown caller",
    "push.call.incoming": "Incoming call",
    "push.call.tap": "Tap to answer",
    "push.call.answer": "Answer",
    "push.call.decline": "Decline",
    "push.call.answeredElsewhere": "Answered on another device",
    "push.missed.from": "Missed call from {who}",
    "push.missed.digest.one": "{count} missed call{names}",
    "push.missed.digest.other": "{count} missed calls{names}",
    "push.signin.title": "New sign-in",
    "push.signin.body": "New sign-in: {device}",
    "push.signin.generic": "A new device signed in to your DialDeck account.",
    "push.note.title": "Note from {name}",
    "push.note.fallback": "New note",
    "push.reminder.title": "Call back {who}",
    "push.reminder.fallback": "Call back",
    "push.test.title": "DialDeck",
    "push.test.body": "Notifications are working on this device.",
}


# TODO(translation batch): fill these in; until then every key falls back to English.
def _load_locale(lang: str) -> dict[str, str]:
    """Translations live in backend/locales/<lang>.json (one file per language, so translators never collide)."""
    path = Path(__file__).with_name("locales") / f"{lang}.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, str) and _known_key(k)}


def _known_key(key: str) -> bool:
    """A translated key is kept only if English has it, or it is a plural form of one English has."""
    return key in EN or key.rsplit(".", 1)[0] + ".other" in EN


CATALOGS: dict[str, dict[str, str]] = {"en": EN, **{lang: _load_locale(lang) for lang in SUPPORTED if lang != "en"}}

# Strings the service worker needs for every push type, sent as `s` (without the "push." prefix).
_WORKER_KEYS = (
    "push.call.unknown",
    "push.call.incoming",
    "push.call.tap",
    "push.call.answer",
    "push.call.decline",
    "push.call.answeredElsewhere",
    "push.missed.from",
    "push.signin.generic",
    "push.note.fallback",
    "push.reminder.fallback",
    "push.test.title",
    "push.test.body",
)


def resolve(language: str | None) -> str:
    """Map a stored preference ("" = follow the browser, which the server cannot see) onto a supported language."""
    if not language:
        return DEFAULT
    low = language.lower()
    for code in SUPPORTED:
        if code.lower() == low:
            return code
    base = low.split("-")[0]
    return next((c for c in SUPPORTED if c.lower().split("-")[0] == base), DEFAULT)


def tr(language: str | None, key: str, **params: object) -> str:
    lang = resolve(language)
    text = CATALOGS.get(lang, {}).get(key) or EN.get(key) or key
    for name, value in params.items():
        text = text.replace("{" + name + "}", str(value))
    return text


def plural_category(language: str | None, n: int) -> str:
    """CLDR plural category for an integer: Arabic has all six, French/Portuguese treat 0 as singular."""
    lang = resolve(language)
    if lang == "ar":
        if n == 0:
            return "zero"
        if n == 1:
            return "one"
        if n == 2:
            return "two"
        if 3 <= n % 100 <= 10:
            return "few"
        if 11 <= n % 100 <= 99:
            return "many"
        return "other"
    if lang in ("fr", "pt-BR"):
        return "one" if n in (0, 1) else "other"
    return "one" if n == 1 else "other"


def tr_n(language: str | None, key: str, n: int, **params: object) -> str:
    """Plural message: looks up `key.<category>` in the language, then `key.other`, then English."""
    lang = resolve(language)
    cat = plural_category(language, n)
    for k in (f"{key}.{cat}", f"{key}.other"):
        if CATALOGS.get(lang, {}).get(k):
            return tr(language, k, count=n, **params)
    return tr("en", f"{key}.{plural_category('en', n)}", count=n, **params)


def localize(message: dict, language: str | None) -> dict:
    """A copy of a push message with its text in `language`. `tk`/`bk` (+ `tp`/`bp` params) become title/body.

    With `tn` (a count) `tk` names a plural message (`<tk>.one`, `<tk>.other`...) and `count` is added to its params."""
    out = dict(message)
    if "tk" in out:
        if "tn" in out:
            out["title"] = tr_n(language, out.pop("tk"), int(out.pop("tn")), **out.pop("tp", {}))
        else:
            out["title"] = tr(language, out.pop("tk"), **out.pop("tp", {}))
    if "bk" in out:
        out["body"] = tr(language, out.pop("bk"), **out.pop("bp", {}))
    out["s"] = {k.removeprefix("push."): tr(language, k) for k in _WORKER_KEYS}
    out["lang"] = resolve(language)
    return out
