"""Search module: catalog filtering and sorting over the listings table.

Text matching goes through core/search_index.py: built-in matching or OpenSearch (ADR-0003).
Sorting is by objective criteria only (no paid boosts), as the concept requires.
"""
from __future__ import annotations

import re
from datetime import timedelta
from decimal import Decimal

from fastapi import APIRouter, File, HTTPException, Query, Response, UploadFile

from ..core import geo, i18n, photohash, query, realty, repo, search_index
from ..core.db import utcnow
from ..core.models import Condition, Direction, Listing, SellerType
from ..core.taxonomy import DEAL, DEAL_DAILY, NOT_FILTERED, NUMERIC, SUGGEST
from . import ranking

router = APIRouter(prefix="/search", tags=["search"])

SORTS = {"relevant": "По совпадению", "new": "Сначала новые", "near": "Ближе ко мне", "cheap": "Сначала дешёвые",
         "expensive": "Сначала дорогие"}


POSTED = {"1": "За сутки", "3": "За 3 дня", "7": "За неделю", "30": "За месяц"}
_NUM = re.compile(r"\d[\d\s]*(?:[.,]\d+)?")


def parse_attrs(raw: list[str]) -> dict[str, list[str]]:
    """`Бренд:Apple` pairs from the query string; the same name twice means «any of» (`Бренд:Apple&attr=Бренд:Samsung`).
    Malformed pairs are ignored."""
    out: dict[str, list[str]] = {}
    for item in raw[:30]:
        name, sep, value = item.partition(":")
        name, value = name.strip()[:40], value.strip()[:80]
        if sep and name and value and value not in out.get(name, []):
            out.setdefault(name, []).append(value)
    return out


def parse_ranges(raw: list[str]) -> dict[str, tuple[float | None, float | None]]:
    """`Год:2015-2020`, `Пробег, км:-100000`, `Этаж:3-`: numeric characteristic from/to; either end may be empty."""
    out: dict[str, tuple[float | None, float | None]] = {}
    for item in raw[:10]:
        name, sep, span = item.rpartition(":")
        lo, dash, hi = span.partition("-")
        if not (sep and name.strip() and dash):
            continue
        a, b = number(lo), number(hi)
        if a is not None or b is not None:
            out[name.strip()[:40]] = (a, b)
    return out


def parse_stay(check_in: str | None, check_out: str | None):
    """Both dates of a daily stay, or None when either is missing; wrong dates are a 422 with the reason."""
    a, b = realty.parse_day(check_in), realty.parse_day(check_out)
    if not (a and b):
        return None
    try:
        realty.check_stay(a, b)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    return a, b


def number(text: str | None) -> float | None:
    """The first number in a free-text value: «120 000 км» → 120000, «65,5» → 65.5; none → None."""
    m = _NUM.search(text or "")
    if not m:
        return None
    try:
        return float(re.sub(r"\s", "", m.group()).replace(",", "."))
    except ValueError:
        return None


def _attr_ok(x: Listing, want: dict[str, list[str]], options: dict[str, list[str]]) -> bool:
    for name, values in want.items():
        have = str(x.attributes.get(name, "") or (realty.deal(x) if name == DEAL else "")).casefold()
        if name in options:  # a list of options: exact value, any of the chosen
            if have not in {v.casefold() for v in values}:
                return False
        elif not any(v.casefold() in have for v in values):  # free text (model, colour): contains
            return False
    return True


def _range_ok(x: Listing, ranges: dict[str, tuple[float | None, float | None]]) -> bool:
    for name, (lo, hi) in ranges.items():
        v = number(str(x.attributes.get(name, "")))
        if v is None or (lo is not None and v < lo) or (hi is not None and v > hi):
            return False
    return True


def search_listings(*args, limit: int | None = None, offset: int = 0, **kw) -> list[Listing]:
    """Full listings for the results of `search_briefs`; `limit` and `offset` load only the part that is shown."""
    found = search_briefs(*args, **kw)
    return repo.hydrate(found[offset:] if limit is None else found[offset:offset + limit])


def search_briefs(
    q: str | None = None,
    direction: Direction | None = None,
    category: str | None = None,
    city: str | None = None,
    price_min: Decimal | None = None,
    price_max: Decimal | None = None,
    condition: Condition | None = None,
    sort: str = "new",
    attrs: dict[str, str | list[str]] | None = None,
    near: tuple[float, float] | None = None,
    *,
    seller_type: SellerType | None = None,
    with_photo: bool = False,
    delivery: bool = False,
    district: str | None = None,
    posted: str | None = None,
    ranges: dict[str, tuple[float | None, float | None]] | None = None,
    exact: bool = False,
    stay: tuple | None = None,
) -> list[repo.Brief]:
    """`q` is read as a person writes it (core/query.py): filler words are dropped, and a city, price or condition
    named in the text filters like the fields do, unless a field already says otherwise. `exact` matches every word."""
    u = query.understand(q) if q and q.strip() and not exact else None
    if u is not None:
        city = city or u.city
        price_min = price_min if price_min is not None else u.price_min
        price_max = price_max if price_max is not None else u.price_max
        if condition is None and u.condition:
            condition = Condition(u.condition)
    items = repo.find_briefs(
        direction=direction, categories_in=repo.child_slugs(category) if category else None, city=city,
        price_min=price_min, price_max=price_max, condition=condition,
        seller_type=seller_type, delivery=delivery or None, district=district if city else None,
        since=utcnow() - timedelta(days=int(posted)) if posted in POSTED else None, with_photo=with_photo,
    )
    want = {k: [v] if isinstance(v, str) else [y for y in v if y] for k, v in (attrs or {}).items()}
    want = {k: v for k, v in want.items() if v}
    if want:
        options: dict[str, list[str]] = {}
        for c in repo.category_path(category):
            options.update(c.options)
        items = [x for x in items if _attr_ok(x, want, options)]
    if ranges:
        items = [x for x in items if _range_ok(x, ranges)]
    if stay:  # daily rentals free for every night from check-in to check-out
        items = [x for x in items if realty.is_daily(x)]
        taken = realty.taken_between([x.id for x in items], *stay)
        items = [x for x in items if x.id not in taken]
    text = u.query if u is not None else (q or "").strip()
    if u is not None and not text and not (u.city or u.price_min or u.price_max or u.condition):
        text = q.strip()  # only filler words («срочно продам»): match them as typed rather than show everything
    if text:
        items = search_index.match(items, text, soft=u.soft if u else None, anchors=u.anchors if u else None)
        if sort == "relevant":
            return sorted(items, key=lambda x: x.stale)  # stable: relevance order, inactive sellers last
    if sort == "near" and near:  # by district or city centre; equal distance: newer first
        items.sort(key=lambda x: x.created_at, reverse=True)
        items.sort(key=lambda x: round(ranking.distance(x, near)))
    elif sort == "cheap":
        items.sort(key=lambda x: x.price)
    elif sort == "expensive":
        items.sort(key=lambda x: x.price, reverse=True)
    else:
        fresh = ranking.fresh_dates(items)  # a re-post or a copy keeps the date of the first publication
        items.sort(key=lambda x: fresh[x.id], reverse=True)
    items.sort(key=lambda x: x.stale)  # ADV-007: listings of inactive sellers go below the current ones
    return items


@router.get("", response_model=list[Listing])
def api_search(
    q: str | None = None,
    direction: Direction | None = None,
    category: str | None = None,
    city: str | None = None,
    price_min: Decimal | None = Query(None, ge=0),
    price_max: Decimal | None = Query(None, ge=0),
    condition: Condition | None = None,
    sort: str = "new",
    attr: list[str] = Query(default_factory=list, max_length=30,
                            description="Характеристика «Название:значение», например `Бренд:Apple`; одно название "
                                        "несколько раз означает «любое из»"),
    range_: list[str] = Query(default_factory=list, alias="range", max_length=10,
                              description="Числовая характеристика «Название:от-до», например `Год:2015-2020`"),
    seller_type: SellerType | None = Query(None, description="private: частные лица, business: магазины и компании"),
    with_photo: bool = Query(False, description="Только с фото"),
    delivery: bool = Query(False, description="Только с доставкой"),
    district: str | None = Query(None, max_length=40, description="Район (вместе с city)"),
    posted: str | None = Query(None, description="Опубликовано за последние 1, 3, 7 или 30 дней"),
    near: str | None = Query(None, description="Для sort=near: «широта,долгота», округляется до 0,01°"),
    exact: bool = Query(False, description="Искать все слова запроса как есть, без разбора"),
    check_in: str | None = Query(None, max_length=10, description="Посуточно: дата заезда, ГГГГ-ММ-ДД"),
    check_out: str | None = Query(None, max_length=10, description="Посуточно: дата выезда; свободны все ночи"),
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
    response: Response = None,
):
    """The total count is in the `X-Total-Count` header; pages are `offset`/`limit`. The query is read as free
    speech (see `/search/understand`): a city, price or condition in it filters unless the field says otherwise."""
    if sort not in SORTS:
        raise HTTPException(422, "Unknown sort")
    q = q[:300] if q else q  # a query is a phrase; a page of text only burns CPU in the query parser
    point = geo.parse(near) or geo.point(city or "")
    items = search_briefs(q, direction, category, city, price_min, price_max, condition, sort, parse_attrs(attr),
                            near=point, seller_type=seller_type, with_photo=with_photo, delivery=delivery,
                            district=district, posted=posted, ranges=parse_ranges(range_), exact=exact,
                            stay=parse_stay(check_in, check_out))
    if response is not None:
        response.headers["X-Total-Count"] = str(len(items))
    return repo.hydrate(items[offset:offset + limit])


def filter_spec(category: str | None, city: str | None = None, lang: str = "ru") -> dict:
    """What the catalog can be filtered by here, with labels in the language asked: the category's characteristics
    (a list of options or a from-to range for numbers like year, mileage, area), the city's districts and the
    fixed filters. The site and the app draw their filter panels from it; values stay in Russian, as stored."""
    t = (lambda s: s) if lang not in i18n.LANGS or lang == i18n.DEFAULT else (lambda s: i18n.catalog(lang).get(s) or s)
    names: list[str] = []
    options: dict[str, list[str]] = {}
    for c in repo.category_path(category):
        names += [n for n in c.attributes if n not in names]
        options.update(c.options)
    attrs = []
    for n in names:
        if n in NOT_FILTERED:  # entered in the listing form, never a catalog filter
            attrs.append({"name": n, "label": t(n), "type": "text", "options": [], "filter": False})
            continue
        if n in options:
            attrs.append({"name": n, "label": t(n), "type": "select",
                          "options": [{"value": v, "label": t(v)} for v in options[n]]})
        elif n in NUMERIC:
            attrs.append({"name": n, "label": t(n), "type": "range", "options": []})
        else:
            item = {"name": n, "label": t(n), "type": "text", "options": []}
            if n in SUGGEST and SUGGEST[n][0] in names:  # «Модель» after «Марка»: suggestions per make
                parent, values = SUGGEST[n]
                item["depends_on"], item["suggest"] = parent, values
            attrs.append(item)
    pair = lambda d: [{"value": k, "label": t(v)} for k, v in d.items()]
    return {
        "attributes": attrs,
        "districts": [{"value": d, "label": t(d)} for d in geo.DISTRICTS.get(city or "", {})],
        "sorts": pair(SORTS),
        "posted": pair(POSTED),
        "conditions": pair({"new": "Новое", "used": "Б/у"}),
        "seller_types": pair({"private": "Частное лицо", "business": "Магазин или компания"}),
        # dates of stay are offered where a daily rental can be listed
        "stay": bool(category) and any(DEAL_DAILY in (c.options.get(DEAL) or []) for c in repo.categories()
                                       if c.slug in repo.child_slugs(category)),
    }


@router.get("/understand")
def api_understand(q: str = Query(..., max_length=300), lang: str = "ru"):
    """How the search reads a query: words to match, describing words, filters taken from the text, filler dropped.
    The site and the app show it as «поняли так» chips."""
    u = query.understand(q)
    return {"query": u.query, "terms": u.terms, "soft": u.soft, "city": u.city, "price_min": u.price_min,
            "price_max": u.price_max, "condition": u.condition, "category": u.category, "dropped": u.dropped,
            "language": u.language, "chips": query.summary(u, lang)}


@router.get("/filters")
def api_filters(category: str | None = None, city: str | None = None, lang: str = "ru"):
    """Filter panel for a category and city: characteristics (select, range or text), districts, sorts, periods."""
    return filter_spec(category, city, lang)


def by_photo(data: bytes, limit: int = 24) -> list[tuple[Listing, int]]:
    """BOT-006, first step: active listings whose photos look like this one, closest first, with a similarity %.
    It compares the look of the picture (perceptual hash), not what is on it; a recognition model can come later."""
    h = photohash.dhash(data)
    if h is None:
        raise HTTPException(400, "Файл не похож на изображение")
    best: dict[str, int] = {}
    for lid, _owner, status, other in repo.photo_hashes():
        if status in ("active", "reserved"):
            d = photohash.distance(h, other)
            if d <= photohash.SIMILAR and d < best.get(lid, 99):
                best[lid] = d
    out = []
    for lid, d in sorted(best.items(), key=lambda kv: kv[1])[:limit]:
        x = repo.listing_by_id(lid)
        if x is not None:
            out.append((x, round(100 * (64 - d) / 64)))
    return out


@router.post("/photo", response_model=list[Listing])
async def api_by_photo(file: UploadFile = File(...)):
    """Search by photo: listings with similar-looking photos, closest first."""
    from .listings import read_limited

    return [x for x, _ in by_photo(await read_limited(file))]
