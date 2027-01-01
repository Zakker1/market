"""Interface languages: Russian (source) and Kazakh (concept 3, Roadmap F).

Templates mark text with `{{ _("Русский текст") }}`; the Russian string is the key. Translations live in
app/i18n/kk.json. A missing translation falls back to Russian, so the site never shows an empty label.
scripts/i18n_check.py lists untranslated keys.

The language comes from the `lang` cookie (set by /lang/{code}), then from Accept-Language.
"""
from __future__ import annotations

import json
import re
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path

LANGS = {"ru": "Русский", "kk": "Қазақ тілі"}
DEFAULT = "ru"
COOKIE = "lang"

_current: ContextVar[str] = ContextVar("lang", default=DEFAULT)
_catalogs: dict[str, dict[str, str]] = {}


def catalog(lang: str) -> dict[str, str]:
    if lang not in _catalogs:
        path = Path(__file__).resolve().parent.parent / "i18n" / f"{lang}.json"
        _catalogs[lang] = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    return _catalogs[lang]


def pick(cookie: str | None, accept_language: str | None) -> str:
    if cookie in LANGS:
        return cookie
    for part in (accept_language or "").split(","):
        code = part.split(";")[0].strip().lower()[:2]
        if code in LANGS:
            return code
    return DEFAULT


def of_request(request) -> str:
    """The language of a page: its address (/kk/…), then ?hl=, then the cookie, then the browser."""
    for asked in (getattr(request.state, "lang", None), request.query_params.get("hl")):
        if asked in LANGS:
            return asked
    return pick(request.cookies.get(COOKIE), request.headers.get("accept-language"))


def set_lang(lang: str) -> None:
    _current.set(lang if lang in LANGS else DEFAULT)


def current() -> str:
    return _current.get()


def gettext(text: str) -> str:
    lang = _current.get()
    if lang == DEFAULT:
        return text
    return catalog(lang).get(text) or text


@lru_cache(maxsize=8)
def _patterns(lang: str) -> list[tuple[re.Pattern[str], str]]:
    """Catalog keys with {} in them: messages that carry a number or a name."""
    return [(re.compile("(.+?)".join(map(re.escape, k.split("{}"))), re.DOTALL), v)
            for k, v in catalog(lang).items() if "{}" in k]


def message(text: str) -> str:
    """A finished message (an error from the API layer) in the current language, values kept in place."""
    lang = _current.get()
    if lang == DEFAULT or not text:
        return text
    done = catalog(lang).get(text)
    if done:
        return done
    for pattern, translated in _patterns(lang):
        if m := pattern.fullmatch(text):
            return translated.format(*(gettext(g) for g in m.groups()))
    return text


def ngettext(singular: str, plural: str, n: int) -> str:
    return gettext(singular if n == 1 else plural)
