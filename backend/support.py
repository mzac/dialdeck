"""Optional "contact your admin" shown at the top of Help (batch S1). Two live admin settings:
`settings.register(support.GROUP, support.SETTINGS)` (the integrator calls it in main.py)."""

import os
import re

from . import schemas

GROUP = ("support", "Support contact")
_EXT_RE = re.compile(r"[0-9*#+]{1,32}")


def _text(v: str) -> str:
    return schemas.validate_label(v, max_len=200)


def _extension(v: str) -> str:
    v = v.strip()
    if v and not _EXT_RE.fullmatch(v):
        raise ValueError("digits, *, # and + only (at most 32), or leave empty")
    return v


def build_settings() -> dict:
    from .settings import Spec as S

    return {
        s.key: s
        for s in [
            S(
                "SUPPORT_CONTACT",
                "str",
                "",
                "support",
                "Support contact",
                "Shown at the top of Help, e.g. 'IT desk, helpdesk@example.com'. Plain text, at most 200 characters. "
                "Empty hides it.",
                validate=_text,
                placeholder="IT desk, helpdesk@example.com",
            ),
            S(
                "SUPPORT_EXTENSION",
                "str",
                "",
                "support",
                "Support extension",
                "Optional number users can dial with one tap from Help. Calls go out on the user's active line.",
                validate=_extension,
                placeholder="2000",
            ),
        ]
    }


SETTINGS = build_settings()


def cfg(key: str) -> str:
    """Setting value: through settings.get once registered, else environment / default (so tests need no DB)."""
    from . import settings

    if key in settings.SPECS:
        return settings.get(key)
    raw = os.getenv(key)
    if raw in (None, ""):
        return SETTINGS[key].default
    try:
        return SETTINGS[key].validate(raw)
    except ValueError:
        return SETTINGS[key].default
