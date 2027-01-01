"""Catalog pages a search engine can open: category, city, make and model (ADR-0026).

What exists is counted from the live listings, so a page or a link to it never leads to an empty list. The count is
kept for five minutes: links on a page may lag behind a new listing, the lists themselves never do.
"""
from __future__ import annotations

import time
from collections import Counter
from dataclasses import dataclass

from ..core import places, repo
from ..modules.search import search_briefs
from .ui import templates

TTL = 300
MIN_FACET = 3  # a make or model page opens to search engines from this many listings: fewer is a thin page
MAKES = ("Марка", "Бренд", "Платформа")
MODEL = "Модель"
NOT_A_MAKE = {"Другой", "Другая", "Другое"}


@dataclass(frozen=True)
class Facet:
    """A make page (/almaty/phones/apple) or a model page (/almaty/phones/apple/iphone-13)."""
    make_attr: str
    make: str
    model: str = ""

    def chosen(self) -> dict[str, list[str]]:
        return {self.make_attr: [self.make], **({MODEL: [self.model]} if self.model else {})}

    def parts(self) -> tuple[str, ...]:
        return (self.make, self.model) if self.model else (self.make,)

    def has(self, x) -> bool:
        """The filter form looks for a part of the text; the page «iPhone 13» must not hold «iPhone 13 Pro»."""
        a = x.attributes or {}
        return str(a.get(self.make_attr) or "").casefold() == self.make.casefold() and (
            not self.model or places.slug(str(a.get(MODEL) or "")) == places.slug(self.model))


def _options(category: str) -> dict:
    options: dict = {}
    for c in repo.category_path(category):
        options.update(c.options)
    return options


def make_attr(category: str) -> str:
    """Which characteristic is the make of this category: only one with a fixed list, free text makes no pages."""
    options = _options(category)
    return next((a for a in MAKES if options.get(a)), "")


class Index:
    """How many listings each page holds; '' in place of a city is the whole country."""

    def __init__(self) -> None:
        self.pages: Counter = Counter()  # (category, city)
        self.makes: Counter = Counter()  # (category, city, make)
        self.models: Counter = Counter()  # (category, city, make, model slug)
        self.names: dict[tuple, Counter] = {}  # (category, make, model slug): how sellers write it
        self.dates: dict[tuple, object] = {}  # (category, city): the newest listing
        attr_of = {c.slug: make_attr(c.slug) for c in repo.categories()}
        known = {slug: {m.casefold(): m for m in _options(slug)[attr]} for slug, attr in attr_of.items() if attr}
        up = {c.slug: [p.slug for p in repo.category_path(c.slug)] for c in repo.categories()}
        for x in search_briefs(direction=None):
            for city in ("", x.city):
                for cat in ["", *up.get(x.category, [])]:
                    self.pages[cat, city] += 1
                    key = (cat, city)
                    self.dates[key] = max(self.dates.get(key) or x.created_at, x.created_at)
            attr = attr_of.get(x.category)
            make = (x.attributes or {}).get(attr) if attr else None
            make = known[x.category].get(str(make).casefold()) if make else None
            if not make or make in NOT_A_MAKE:
                continue
            raw = str((x.attributes or {}).get(MODEL) or "").strip()
            model = places.slug(raw)
            for city in ("", x.city):
                self.makes[x.category, city, make] += 1
                if model:
                    self.models[x.category, city, make, model] += 1
            if model:
                self.names.setdefault((x.category, make, model), Counter())[raw] += 1

    def name(self, category: str, make: str, model: str) -> str:
        seen = self.names.get((category, make, model))
        return seen.most_common(1)[0][0] if seen else ""


_kept: tuple[float, Index] | None = None


def index() -> Index:
    global _kept
    if _kept is None or time.monotonic() - _kept[0] > TTL:
        _kept = (time.monotonic(), Index())
    return _kept[1]


def forget() -> None:
    """Count again on the next page (tests)."""
    global _kept
    _kept = None


def find(category: str, make_slug: str, model_slug: str = "") -> Facet | None:
    """The facet behind an address; None when there is no such make, or nobody sells that model now."""
    attr = make_attr(category)
    if not attr:
        return None
    make = next((m for m in _options(category)[attr] if m not in NOT_A_MAKE and places.slug(m) == make_slug), None)
    if make is None:
        return None
    if not model_slug:
        return Facet(attr, make)
    model = index().name(category, make, model_slug)
    return Facet(attr, make, model) if model else None


def links(category: str, city: str, facet: Facet | None) -> dict[str, list[tuple[str, str]]]:
    """Blocks of links under the list: makes or models here, and the same page in other cities."""
    idx = index()
    narrower: list[tuple[str, str]] = []
    if category and facet is None:
        found = [(m, n) for (c, t, m), n in idx.makes.items() if c == category and t == city and n >= MIN_FACET]
        narrower = [(m, places.path(category, city, m)) for m, _ in sorted(found, key=lambda p: (-p[1], p[0]))[:16]]
    elif category and facet and not facet.model:
        found = [(m, n) for (c, t, k, m), n in idx.models.items()
                 if c == category and t == city and k == facet.make and n >= MIN_FACET]
        narrower = [(idx.name(category, facet.make, m), f"{places.path(category, city, facet.make)}/{m}")
                    for m, _ in sorted(found, key=lambda p: (-p[1], p[0]))[:16]]

    def count(town: str) -> int:
        if facet is None:
            return idx.pages[category, town]
        if facet.model:
            return idx.models[category, town, facet.make, places.slug(facet.model)]
        return idx.makes[category, town, facet.make]

    least = MIN_FACET if facet else 1
    towns = sorted((t for t in places.CITIES if t != city and count(t) >= least), key=lambda t: -count(t))
    parts = facet.parts() if facet else ()
    return {"narrower": narrower, "cities": [(t, places.path(category, t, *parts)) for t in towns]}


def all_pages() -> list[tuple[str, object]]:
    """Every catalog page worth a visit, for the sitemap: (address, date of its newest listing)."""
    idx = index()
    out = [(places.path(cat, city), idx.dates[cat, city]) for cat, city in sorted(idx.pages)
           if (cat or city) and (not city or city in places.CITIES)]
    for (cat, city, make), n in sorted(idx.makes.items()):
        if n >= MIN_FACET and (not city or city in places.CITIES):
            out.append((places.path(cat, city, make), None))
    for (cat, city, make, model), n in sorted(idx.models.items()):
        if n >= MIN_FACET and (not city or city in places.CITIES):
            out.append((f"{places.path(cat, city, make)}/{model}", None))
    return out


def cat_url(category: str = "", city: str = "", direction: str = "") -> str:
    """Address for a link in a template: in words, or the filter form's one when a direction is chosen."""
    if not direction and (not city or city in places.CITIES):
        return places.path(category, city)
    from urllib.parse import urlencode

    return "/catalog?" + urlencode({k: v for k, v in (("category", category), ("direction", direction), ("city", city)) if v})


templates.env.globals["cat_url"] = cat_url
