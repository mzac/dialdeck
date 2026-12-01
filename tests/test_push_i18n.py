"""Push strings in the recipient's language (backend/i18n.py)."""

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
        assert set(cat) <= set(i18n.EN), lang
        for key, text in cat.items():  # placeholders must match English
            assert sorted(p for p in i18n.EN[key].split("{")[1:]) == sorted(p for p in text.split("{")[1:]), key


def test_untranslated_falls_back_to_english_and_params_are_literal():
    assert i18n.tr("fr", "push.note.title", name="Ann") == "Note from Ann"
    assert i18n.tr("en", "push.note.title", name="{x}") == "Note from {x}"
    assert i18n.tr("en", "no.such.key") == "no.such.key"


def test_localize_fills_title_body_and_worker_strings(monkeypatch):
    monkeypatch.setitem(i18n.CATALOGS["fr"], "push.call.answer", "Répondre")
    msg = {"type": "signin", "tk": "push.signin.title", "bk": "push.signin.body", "bp": {"device": "Firefox"}}
    out = i18n.localize(msg, "fr")
    assert out["title"] == "New sign-in" and out["body"] == "New sign-in: Firefox"
    assert "tk" not in out and "bp" not in out and "tk" in msg  # the input is not modified
    assert out["s"]["call.answer"] == "Répondre"
    assert out["s"]["call.decline"] == "Decline"
    assert out["lang"] == "fr"
