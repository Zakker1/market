"""Automatic translation of a listing to the other language (Russian <-> Kazakh), marked as automatic.

The provider speaks the LibreTranslate API (POST /translate {q, source, target, format}), so a self-hosted
server in Kazakhstan can be used and texts never leave the country. The model must support Kazakh
(for example NLLB or a LibreTranslate build with kk). Not configured: no «Перевести» button.
Results are cached per listing, language and text, so a listing is translated once until it changes.
"""
from __future__ import annotations

import hashlib
import logging
import re

import httpx
from sqlalchemy import select

from .config import settings
from .db import SessionLocal, TranslationRow

log = logging.getLogger("sauda.translate")
KK_LETTERS = re.compile(r"[әғқңөұүһіӘҒҚҢӨҰҮҺІ]")


class NotAvailable(Exception):
    pass


def configured() -> bool:
    return bool(settings.translate_url)


def language_of(text: str) -> str:
    """'kk' when the text has Kazakh letters often enough, otherwise 'ru'."""
    letters = sum(ch.isalpha() for ch in text) or 1
    return "kk" if len(KK_LETTERS.findall(text)) / letters > 0.02 else "ru"


def _call(text: str, source: str, target: str) -> str:
    if not text.strip():
        return text
    body = {"q": text, "source": source, "target": target, "format": "text"}
    if settings.translate_key:
        body["api_key"] = settings.translate_key
    r = httpx.post(settings.translate_url.rstrip("/") + "/translate", json=body, timeout=20)
    if r.status_code != 200:
        raise NotAvailable(f"translate {r.status_code}")
    return str(r.json().get("translatedText", ""))[:6000]


def listing(listing_id: str, title: str, description: str, target: str) -> dict:
    """{title, description, source, target}; raises NotAvailable when there is no provider or it failed."""
    if not configured():
        raise NotAvailable("not configured")
    source = language_of(f"{title} {description}")
    if source == target:
        return {"title": title, "description": description, "source": source, "target": target}
    digest = hashlib.sha256(f"{title}\n{description}".encode()).hexdigest()[:32]
    with SessionLocal() as s:
        hit = s.scalar(select(TranslationRow).where(TranslationRow.listing_id == listing_id,
                                                    TranslationRow.lang == target, TranslationRow.digest == digest))
        if hit:
            return {"title": hit.title, "description": hit.description, "source": source, "target": target}
    try:
        out_title, out_desc = _call(title, source, target), _call(description, source, target)
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("translation failed: %s", exc)
        raise NotAvailable(str(exc)) from exc
    with SessionLocal.begin() as s:
        s.query(TranslationRow).filter(TranslationRow.listing_id == listing_id, TranslationRow.lang == target).delete()
        s.add(TranslationRow(listing_id=listing_id, lang=target, digest=digest, title=out_title[:200],
                             description=out_desc))
    return {"title": out_title, "description": out_desc, "source": source, "target": target}
