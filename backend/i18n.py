"""Server-side strings for push notifications, in the recipient's language (`user_prefs.language`).

The service worker only displays what the server sends: `localize()` adds the final `title`/`body` text (from the
`tk`/`bk` keys a caller sets) and an `s` dict of the fixed strings the worker needs (action buttons, "Unknown caller"),
so a push is rendered in the language of the user it is addressed to, not of the device's browser.

`en` is complete and the source of truth. The other languages are stubs for the translation batch: a missing key falls
back to English. Messages use `{name}` placeholders only (no ICU), replaced literally (never `str.format`).
"""

from __future__ import annotations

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
CATALOGS: dict[str, dict[str, str]] = {"en": EN, "fr": {}, "es": {}, "de": {}, "pt-BR": {}, "ar": {}}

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


def localize(message: dict, language: str | None) -> dict:
    """A copy of a push message with its text in `language`. `tk`/`bk` (+ `tp`/`bp` params) become title/body."""
    out = dict(message)
    if "tk" in out:
        out["title"] = tr(language, out.pop("tk"), **out.pop("tp", {}))
    if "bk" in out:
        out["body"] = tr(language, out.pop("bk"), **out.pop("bp", {}))
    out["s"] = {k.removeprefix("push."): tr(language, k) for k in _WORKER_KEYS}
    out["lang"] = resolve(language)
    return out
