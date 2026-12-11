"""Legal documents, their versions and the history of consents (ТЗ section 16).

A new version of a document is published by changing its version here; people who accepted an older one
are asked again before they publish a listing (the feature the documents govern).
The texts are drafts for the lawyer's review: ТЗ 16 requires a check of the current law of Kazakhstan.
"""
from __future__ import annotations

from sqlalchemy import select

from .db import ConsentRow, SessionLocal

DOCS = {
    "terms": ("Пользовательское соглашение", "2026-12-12"),
    "privacy": ("Политика конфиденциальности", "2026-12-12"),
    "rules": ("Правила публикации, модерации, отзывов и платежей", "2026-12-12"),
}


def accept(account_id: str, docs: list[str] | None = None) -> None:
    with SessionLocal.begin() as s:
        for doc in docs or list(DOCS):
            if doc in DOCS:
                s.add(ConsentRow(account_id=account_id, doc=doc, version=DOCS[doc][1]))


def history(account_id: str) -> list[dict]:
    with SessionLocal() as s:
        rows = s.scalars(select(ConsentRow).where(ConsentRow.account_id == account_id)
                         .order_by(ConsentRow.at.desc())).all()
        return [{"doc": r.doc, "title": DOCS.get(r.doc, (r.doc,))[0], "version": r.version, "at": r.at} for r in rows]


def needs_reconsent(account_id: str) -> bool:
    """A document the person accepted earlier has a new version they have not accepted yet."""
    with SessionLocal() as s:
        had = set(s.scalars(select(ConsentRow.doc).where(ConsentRow.account_id == account_id)))
    return bool(had & set(missing(account_id)))


def missing(account_id: str) -> list[str]:
    """Documents whose current version the person has not accepted yet."""
    with SessionLocal() as s:
        have = {(r.doc, r.version) for r in s.scalars(select(ConsentRow).where(ConsentRow.account_id == account_id))}
    return [doc for doc, (_, version) in DOCS.items() if (doc, version) not in have]
