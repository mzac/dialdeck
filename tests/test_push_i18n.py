"""Push strings in the recipient's language (backend/i18n.py)."""

import re

from backend import i18n


def test_resolve_languages():
    assert i18n.resolve("") == "en"
    assert i18n.resolve(None) == "en"
    assert i18n.resolve("fr") == "fr"
    assert i18n.resolve("pt-BR") == "pt-BR"
    assert i18n.resolve("pt") == "pt-BR"
    assert i18n.resolve("ar-EG") == "ar"
    assert i18n.resolve("en-XA") == "en"  # the pseudo locale has no server strings
    assert i18n.resolve("xx") == "en"


def test_every_language_has_a_catalog_and_only_known_keys():
    assert set(i18n.CATALOGS) == set(i18n.SUPPORTED)
    for lang, cat in i18n.CATALOGS.items():
        for key, text in cat.items():  # placeholders must match English (plural forms: the `.other` source)
            src = i18n.EN.get(key) or i18n.EN.get(key.rsplit(".", 1)[0] + ".other")
            assert src is not None, (lang, key)
            assert sorted(re.findall(r"\{(\w+)\}", src)) == sorted(re.findall(r"\{(\w+)\}", text)), key


def test_plural_categories_and_digest_title(monkeypatch):
    assert [i18n.plural_category("ar", n) for n in (0, 1, 2, 3, 11, 100)] == [
        "zero",
        "one",
        "two",
        "few",
        "many",
        "other",
    ]
    assert i18n.plural_category("fr", 0) == "one" and i18n.plural_category("de", 0) == "other"
    msg = {"type": "missed", "tk": "push.missed.digest", "tn": 4, "tp": {"names": " (Ann)"}}
    monkeypatch.setitem(i18n.CATALOGS, "fr", {})  # an untranslated language falls back to English
    assert i18n.localize(msg, "fr")["title"] == "4 missed calls (Ann)"
    monkeypatch.setitem(i18n.CATALOGS["ar"], "push.missed.digest.few", "{count} few{names}")
    assert i18n.localize({**msg, "tn": 3}, "ar")["title"] == "3 few (Ann)"
    assert i18n.localize({**msg, "tn": 1}, "en")["title"] == "1 missed call (Ann)"


def test_untranslated_falls_back_to_english_and_params_are_literal(monkeypatch):
    monkeypatch.setitem(i18n.CATALOGS, "fr", {})
    assert i18n.tr("fr", "push.note.title", name="Ann") == "Note from Ann"
    assert i18n.tr("en", "push.note.title", name="{x}") == "Note from {x}"
    assert i18n.tr("en", "no.such.key") == "no.such.key"


def test_localize_fills_title_body_and_worker_strings(monkeypatch):
    monkeypatch.setitem(i18n.CATALOGS, "fr", {"push.call.answer": "Répondre"})  # only this one translated
    msg = {"type": "signin", "tk": "push.signin.title", "bk": "push.signin.body", "bp": {"device": "Firefox"}}
    out = i18n.localize(msg, "fr")
    assert out["title"] == "New sign-in" and out["body"] == "New sign-in: Firefox"
    assert "tk" not in out and "bp" not in out and "tk" in msg  # the input is not modified
    assert out["s"]["call.answer"] == "Répondre"
    assert out["s"]["call.decline"] == "Decline"
    assert out["lang"] == "fr"
