"""Full-text search for the catalog: a built-in matcher or OpenSearch (ADR-0005).

`settings.search_backend`:
- "sql" (default): words are matched in the database rows with light normalisation: case, ё, Kazakh and
  Russian synonyms (айфон → iphone, теледидар → телевизор) and word stems ("ноутбуки" finds "ноутбук").
- "opensearch": the same synonyms in an index with Russian stemming; the index is kept in step with the
  listings table by SQLAlchemy session events, and `scripts/reindex.py` rebuilds it from scratch.

Either way the index only orders and selects ids. Status, city, price and the other filters are still
checked against the database, so a stale index can never show a sold or hidden listing.
"""
from __future__ import annotations

import logging
import re
from concurrent.futures import ThreadPoolExecutor

import httpx
from sqlalchemy import event
from sqlalchemy.orm import Session

from .config import settings
from .models import Listing

log = logging.getLogger("sauda.search")

SYNONYMS = [
    "айфон, iphone", "самсунг, samsung", "сяоми, xiaomi", "макбук, macbook", "плейстейшн, playstation, ps",
    "телевизор, теледидар, tv", "ноутбук, laptop, ноутбуктер", "телефон, смартфон, ұялы",
    "наушники, құлаққап, airpods", "холодильник, тоңазытқыш", "пылесос, шаңсорғыш", "диван, жиһаз",
    "коляска, арба", "шины, шиналар, резина",
]
_GROUPS = [[w.strip() for w in line.split(",")] for line in SYNONYMS]


def _stem(word: str) -> str:
    return word[:5] if len(word) > 5 else word


def expand(word: str) -> set[str]:
    """A query word and its synonyms, as stems."""
    w = word.lower().replace("ё", "е")
    out = {_stem(w)}
    for group in _GROUPS:
        if any(_stem(w) == _stem(g) for g in group):
            out |= {_stem(g) for g in group}
    return out


def text_of(x: Listing) -> str:
    return " ".join([x.title, x.description, *x.attributes.values()]).lower().replace("ё", "е")


def sql_match(items: list[Listing], q: str) -> list[Listing]:
    words = re.findall(r"[a-zа-яәғқңөұүһі0-9]+", q.lower())
    if not words:
        return items
    out = []
    for x in items:
        hay = text_of(x)
        if all(any(s in hay for s in expand(w)) for w in words):
            out.append(x)
    return out


# ---------- OpenSearch ----------

INDEX_BODY = {
    "settings": {"analysis": {
        "filter": {
            "ru_stem": {"type": "stemmer", "language": "russian"},
            "sauda_syn": {"type": "synonym_graph", "synonyms": SYNONYMS},
        },
        "analyzer": {
            "sauda": {"tokenizer": "standard", "filter": ["lowercase", "sauda_syn", "ru_stem"]},
        },
    }},
    "mappings": {"properties": {
        "title": {"type": "text", "analyzer": "sauda"},
        "description": {"type": "text", "analyzer": "sauda"},
        "attributes": {"type": "text", "analyzer": "sauda"},
        "status": {"type": "keyword"},
    }},
}


class OpenSearchIndex:
    def __init__(self, url: str, index: str):
        self.url, self.index = url.rstrip("/"), index
        self.http = httpx.Client(timeout=5)
        self.ready = False

    def ensure(self) -> None:
        """Create the index with its analyzers before the first document (auto-creation would skip them)."""
        if self.ready:
            return
        r = self.http.head(f"{self.url}/{self.index}")
        if r.status_code == 404:
            self.http.put(f"{self.url}/{self.index}", json=INDEX_BODY).raise_for_status()
        self.ready = True

    def recreate(self) -> None:
        self.http.delete(f"{self.url}/{self.index}")
        self.ready = False
        self.ensure()

    def upsert(self, x: Listing) -> None:
        self.ensure()
        doc = {"title": x.title, "description": x.description, "attributes": " ".join(x.attributes.values()),
               "status": x.status.value}
        self.http.put(f"{self.url}/{self.index}/_doc/{x.id}", json=doc).raise_for_status()

    def delete(self, listing_id: str) -> None:
        self.http.delete(f"{self.url}/{self.index}/_doc/{listing_id}")

    def refresh(self) -> None:
        self.http.post(f"{self.url}/{self.index}/_refresh")

    def ids(self, q: str, limit: int = 500) -> list[str]:
        body = {"size": limit, "_source": False, "query": {"multi_match": {
            "query": q, "fields": ["title^3", "attributes^2", "description"], "operator": "and",
            "fuzziness": "AUTO"}}}
        r = self.http.post(f"{self.url}/{self.index}/_search", json=body)
        r.raise_for_status()
        return [h["_id"] for h in r.json()["hits"]["hits"]]


index: OpenSearchIndex | None = (OpenSearchIndex(settings.opensearch_url, settings.opensearch_index)
                                 if settings.search_backend == "opensearch" else None)


def match(items: list[Listing], q: str) -> list[Listing]:
    """Items that match the text, best first with OpenSearch; falls back to the built-in matcher on errors."""
    if index is None:
        return sql_match(items, q)
    try:
        ids = index.ids(q)
    except httpx.HTTPError:
        log.exception("OpenSearch unavailable, built-in matching used")
        return sql_match(items, q)
    rank = {i: n for n, i in enumerate(ids)}
    return sorted((x for x in items if x.id in rank), key=lambda x: rank[x.id])


# ---------- keeping the index in step ----------

_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="search-index")


def _sync(ids: set[str], gone: set[str]) -> None:
    from . import repo

    try:
        for lid in ids:
            x = repo.listing_by_id(lid)
            if x is not None:
                index.upsert(x)
        for lid in gone:
            index.delete(lid)
    except httpx.HTTPError:
        log.exception("search index sync failed; run scripts/reindex.py")


def install_sync() -> None:
    from .db import ListingRow

    @event.listens_for(Session, "after_flush")
    def _collect(session, _ctx):
        changed = session.info.setdefault("search_changed", set())
        gone = session.info.setdefault("search_gone", set())
        changed |= {o.id for o in (*session.new, *session.dirty) if isinstance(o, ListingRow)}
        gone |= {o.id for o in session.deleted if isinstance(o, ListingRow)}

    @event.listens_for(Session, "after_commit")
    def _push(session):
        changed, gone = session.info.pop("search_changed", set()), session.info.pop("search_gone", set())
        if changed or gone:
            _pool.submit(_sync, changed - gone, gone)

    @event.listens_for(Session, "after_rollback")
    def _drop(session):
        session.info.pop("search_changed", None)
        session.info.pop("search_gone", None)


if index is not None:
    install_sync()
