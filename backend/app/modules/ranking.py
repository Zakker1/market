"""Honest ranking (concept: relevance, freshness and objective parameters only; no paid boosts).

Freshness cannot be bought or gamed:
- a copy or a re-post of the same item by the same seller keeps the date of the first publication
  (same seller, same category, same normalized title, within REPOST_DAYS);
- views, favourites and chat activity never move a listing up.
Every result can say why it is where it is (`explain`).
"""
from __future__ import annotations

from datetime import datetime, timedelta
from functools import lru_cache

from ..core import geo, nlp, repo
from ..core.i18n import gettext as _
from ..core.models import Listing

REPOST_DAYS = 30


def _key(category: str, title: str) -> tuple[str, str]:
    return category, _norm(title)


_norm = lru_cache(maxsize=50_000)(nlp.normalize)  # the same titles come back on every catalog page


def fresh_dates(items: list[Listing]) -> dict[str, datetime]:
    """Listing id -> the date its freshness counts from."""
    out: dict[str, datetime] = {}
    by_owner: dict[str, list[Listing]] = {}
    for x in items:
        out[x.id] = x.created_at
        if x.owner_id:
            by_owner.setdefault(x.owner_id, []).append(x)
    past = repo.briefs_of(list(by_owner))  # every status: closed and archived re-posts count too
    for owner, mine in by_owner.items():
        by_id: dict[str, tuple[datetime, str | None]] = {}
        groups: dict[tuple[str, str], list[datetime]] = {}
        for lid, category, title, at, copied in past.get(owner, []):
            by_id[lid] = (at, copied)
            groups.setdefault(_key(category, title), []).append(at)
        for x in mine:
            first = x.created_at
            src, hops = x.copied_from, 0
            while src and src in by_id and hops < 20:  # "Копировать" chain
                first = min(first, by_id[src][0])
                src, hops = by_id[src][1], hops + 1
            for d in groups.get(_key(x.category, x.title), []):
                if first - timedelta(days=REPOST_DAYS) <= d < first:
                    first = d
            out[x.id] = first
    return out


def distance(x: Listing, near: tuple[float, float]) -> float:
    p = geo.point(x.city, x.district)
    return geo.km(p, near) if p else 9999.0


def explain(x: Listing, *, q: str | None, city: str | None, sort: str, fresh: datetime | None,
            near: tuple[float, float] | None = None) -> list[str]:
    """Plain reasons for the place of a listing in the results."""
    why = []
    if q and q.strip():
        why.append(_("совпадает с запросом") + f" «{q.strip()[:40]}»")
    if city and x.city == city:
        why.append(_("в выбранном городе"))
    if sort == "near" and near:
        d = distance(x, near)
        if d < 9999:
            where = _("по району") if x.district else _("по центру города")
            why.append(_("примерно") + f" {max(1, round(d))} " + _("км от вас") + f" ({where})")
    elif sort == "cheap":
        why.append(_("сортировка: сначала дешёвые"))
    elif sort == "expensive":
        why.append(_("сортировка: сначала дорогие"))
    elif fresh is not None:
        if fresh < x.created_at - timedelta(minutes=1):
            why.append(_("свежесть считается с первой публикации: повторная публикация не поднимает"))
        else:
            why.append(_("сортировка по дате публикации"))
    if x.stale:
        why.append(_("продавец давно не подтверждал актуальность, поэтому ниже"))
    why.append(_("платного поднятия нет"))
    return why


# ---------- BOT-005: similar listings shown as a group ----------

GROUP_MIN = 0.7  # title and key attributes overlap needed to group
GROUP_DEPTH = 600  # only the top of a long list is grouped: nobody pages further, and comparing costs time


def _tokens(x: Listing) -> set[str]:
    words = set(_norm(x.title).split())
    for k in ("Бренд", "Модель", "Память"):
        if x.attributes.get(k):
            words |= set(_norm(str(x.attributes[k])).split())
    return {w for w in words if len(w) > 1}


def similarity(a: Listing, b: Listing, tokens=_tokens) -> float:
    if a.category != b.category or a.direction != b.direction:
        return 0.0
    lo, hi = sorted((float(a.price) or 1.0, float(b.price) or 1.0))
    if hi / lo > 1.25:
        return 0.0
    ta, tb = tokens(a), tokens(b)
    return len(ta & tb) / len(ta | tb) if ta and tb else 0.0


def group_similar(items: list[Listing], ungrouped: set[str]) -> tuple[list[Listing], dict[str, list[tuple[Listing, int]]]]:
    """Keeps the order; a listing very similar to one shown earlier goes into that one's group.
    Each listing stays separate and reachable; `ungrouped` are ids the person marked «Ошибка группировки»."""
    shown: list[Listing] = []
    groups: dict[str, list[tuple[Listing, int]]] = {}
    known: dict[str, set[str]] = {}

    def tokens(x) -> set[str]:
        if x.id not in known:
            known[x.id] = _tokens(x)
        return known[x.id]

    for x in items[:GROUP_DEPTH]:
        lead = None
        if x.id not in ungrouped:
            for s in shown[-60:]:
                if s.id in ungrouped:
                    continue
                score = similarity(s, x, tokens)
                if score >= GROUP_MIN:
                    lead = (s, score)
                    break
        if lead:
            groups.setdefault(lead[0].id, []).append((x, round(lead[1] * 100)))
        else:
            shown.append(x)
    return shown + items[GROUP_DEPTH:], groups
