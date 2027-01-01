"""Finding things: home, catalog, map, photo search, bot, comparison."""
from __future__ import annotations

from urllib.parse import urlencode

from fastapi import APIRouter, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.convertors import StringConvertor, register_url_convertor
from starlette.datastructures import UploadFile  # request.form() returns the Starlette class

from ...core import analytics, geo, i18n, places, query, repo, search_index
from ...core.config import settings
from ...core.models import Condition, Direction, SellerType
from ...modules import bot, ranking
from ...modules import compare as cmp
from ...modules import feed as feed_mod
from ...modules import payments as pay
from ...modules.search import (
    POSTED,
    SORTS,
    filter_spec,
    parse_attrs,
    parse_ranges,
    parse_stay,
    search_briefs,
    search_listings,
)
from .. import landing
from ..seo import catalog_seo, site_jsonld
from ..ui import parse_decimal, render, safe_path, user_of

router = APIRouter(include_in_schema=False)


class _Place(StringConvertor):
    """`{place:place}` in a path: one of the cities or the whole country, so /login or /help is never taken for a city."""
    regex = "|".join(places.SLUGS)


register_url_convertor("place", _Place())


@router.get("/", response_class=HTMLResponse)
def home(request: Request):
    # «Свежие объявления»: only by freshness (no VIP or promotion), all cards the same size
    fresh = search_listings(direction=Direction.sale, limit=10)
    requests_ = search_listings(direction=Direction.buy, limit=3)
    swaps = search_listings(direction=Direction.exchange, limit=1)
    # one live example for each direction card: the newest one with a price and a real title
    def example(items):
        return next((x for x in items if x.price > 0 and len(x.title) > 6), items[0] if items else None)

    examples = {"sale": example(fresh), "buy": example(requests_), "exchange": swaps[0] if swaps else None}
    # «Для вас»: only from the person's own views and favourites, never from payment (modules/feed.py).
    # A guest's signals live in the browser, so app.js asks /for-you/cards for that block.
    user = user_of(request)
    for_you = feed_mod.build(user.id, limit=10, name_of=feed_mod.category_name) if user else None
    if for_you is not None and not for_you.personal:
        for_you = None
    return render(request, "home.html", fresh=fresh, requests=requests_, examples=examples, for_you=for_you,
                  page_jsonld=site_jsonld(), towns=landing.links("", "", None)["cities"])


@router.get("/for-you/cards", response_class=HTMLResponse)
def for_you_cards(request: Request, seed: str = "", seen: str = ""):
    """The «Для вас» block for a guest: ids of hearts (`seed`) and recently opened listings (`seen`) kept on
    the device."""
    user = user_of(request)

    def ids(raw: str) -> list[str]:
        return [x.strip() for x in raw.split(",")[: feed_mod.MAX_SEEDS] if x.strip()]

    feed = feed_mod.build(user.id if user else None, ids(seed), limit=10, name_of=feed_mod.category_name,
                          seen_ids=ids(seen))
    if not feed.personal:
        return HTMLResponse("")
    return render(request, "partials/for_you.html", for_you=feed)


PAGE = 24



MAP_ITEMS = 6  # listings shown in a marker's popup; the rest open in the catalog


@router.get("/map", response_class=HTMLResponse)
def map_page(request: Request, q: str = "", category: str = "", city: str = "", direction: str = "sale"):
    return render(request, "map.html", q=q[:300], category=category, city=city if city in geo.CITIES else "",
                  direction=direction if direction in Direction._value2member_map_ else "",
                  tiles=settings.map_tiles_url, pmtiles=settings.map_pmtiles_url, attribution=settings.map_attribution,
                  centre=geo.point(city) if city in geo.CITIES else None)


@router.get("/map/points")
def map_points(request: Request, q: str = "", category: str = "", city: str = "", direction: str = "sale",
               price_min: str = "", price_max: str = ""):
    """Listings grouped by district (or city) centre: one point per place with the count and a few cards."""
    d = Direction(direction) if direction in Direction._value2member_map_ else None
    items = search_briefs(q[:300] or None, d, category or None, city or None, parse_decimal(price_min), parse_decimal(price_max))
    places: dict[tuple[str, str], dict] = {}
    for x in items:
        district = x.district if x.district in geo.DISTRICTS.get(x.city, {}) else ""
        where = geo.point(x.city, district or None)
        if where is None:
            continue
        p = places.setdefault((x.city, district), {"lat": where[0], "lng": where[1], "city": x.city,
                                                    "district": district, "count": 0, "items": []})
        p["count"] += 1
        if len(p["items"]) < MAP_ITEMS:
            p["items"].append(x)
    full = {x.id: x for x in repo.hydrate([x for p in places.values() for x in p["items"]])}
    out = []
    for p in places.values():
        cards = [full[x.id] for x in p["items"] if x.id in full]
        p["items"] = [{"id": x.id, "title": x.title, "price": int(x.price),
                       "thumb": x.photos[0].thumb_url if x.photos else None} for x in cards]
        link = {"city": p["city"], **({"district": p["district"]} if p["district"] else {}),
                **({"q": q} if q else {}), **({"category": category} if category else {}),
                **({"direction": direction} if direction else {})}
        p["href"] = f"/catalog?{urlencode(link)}"
        p["place"] = i18n.gettext(p["city"]) + (f", {p['district']}" if p["district"] else "")  # city name in the UI language
        out.append(p)
    out.sort(key=lambda p: -p["count"])
    return JSONResponse({"total": len(items), "places": out}, headers={"Cache-Control": "no-store"})


FORM_KEYS = {"q", "direction", "category", "city", "price_min", "price_max", "condition", "sort", "attr", "range", "seller_type",
             "with_photo", "delivery", "district", "posted", "check_in", "check_out", "exact"}


def _narrowed(request: Request, besides: tuple = ()) -> list[tuple[str, str]]:
    """Filters in the query string that change the list (an empty field or the usual order does not)."""
    return [(k, v) for k, v in request.query_params.multi_items()
            if v.strip() and (k in FORM_KEYS or k.startswith(("t.", "rmin.", "rmax."))) and k not in besides
            and not (k == "sort" and v == "new")]


@router.get("/catalog", response_class=HTMLResponse)
def catalog(request: Request, q: str = "", direction: str = "", category: str = "", city: str = "",
            price_min: str = "", price_max: str = "", condition: str = "", sort: str = "new",
            attr: list[str] = Query(default_factory=list, max_length=30),
            range_: list[str] = Query(default_factory=list, alias="range", max_length=10),
            seller_type: str = "", with_photo: str = "", delivery: str = "", district: str = "", posted: str = "",
            group: str = "", nogroup: str = "", exact: str = "", page: int = Query(1, ge=1, le=1000),
            check_in: str = Query("", max_length=10), check_out: str = Query("", max_length=10)):
    # A category and a city without other filters have an address in words (ADR-0026)
    if (category or city) and not _narrowed(request, ("category", "city")) and (not city or city in places.CITIES) \
            and (not category or repo.category_by_slug(category)):
        rest = [(k, v) for k, v in request.query_params.multi_items()
                if k not in FORM_KEYS and not k.startswith(("t.", "rmin.", "rmax."))]
        prefix = "/kk" if getattr(request.state, "lang", None) == "kk" else ""
        return RedirectResponse(prefix + places.path(category, city) + (f"?{urlencode(rest)}" if rest else ""), 301)
    return _catalog_page(request, q, direction, category, city, price_min, price_max, condition, sort, attr, range_,
                         seller_type, with_photo, delivery, district, posted, group, nogroup, exact, page, check_in,
                         check_out)


@router.get("/{place:place}", response_class=HTMLResponse)
@router.get("/{place:place}/{category}", response_class=HTMLResponse)
@router.get("/{place:place}/{category}/{make}", response_class=HTMLResponse)
@router.get("/{place:place}/{category}/{make}/{model}", response_class=HTMLResponse)
def catalog_place(request: Request, place: str, category: str = "", make: str = "", model: str = "", group: str = "",
                  nogroup: str = "", page: int = Query(1, ge=1, le=1000)):
    """/almaty, /kz/phones, /almaty/phones/apple/iphone-13: the catalog pages people find through a search engine."""
    city = places.BY_SLUG.get(place, "")
    prefix = "/kk" if getattr(request.state, "lang", None) == "kk" else ""
    if not category and not city:
        return RedirectResponse(f"{prefix}/catalog", 301)
    if category and repo.category_by_slug(category) is None:
        raise HTTPException(404)
    facet = landing.find(category, make) if make else None
    if make and facet is None:
        raise HTTPException(404)
    if model:
        whole = landing.find(category, make, model)
        if whole is None:  # the last one was sold: the make is the nearest page
            return RedirectResponse(prefix + places.path(category, city, facet.make), 302)
        facet = whole
    more = _narrowed(request, ("category", "city"))
    if more:  # a filter typed or added by a script goes to the filter form's own address
        own = [("category", category), ("city", city)]
        own += [("attr", f"{k}:{v}") for k, vs in (facet.chosen() if facet else {}).items() for v in vs]
        return RedirectResponse(f"{prefix}/catalog?" + urlencode([(k, v) for k, v in own if v] + more), 302)
    return _catalog_page(request, category=category, city=city, group=group, nogroup=nogroup, page=page, facet=facet)


def _catalog_page(request: Request, q: str = "", direction: str = "", category: str = "", city: str = "",
                  price_min: str = "", price_max: str = "", condition: str = "", sort: str = "new", attr=(), range_=(),
                  seller_type: str = "", with_photo: str = "", delivery: str = "", district: str = "", posted: str = "",
                  group: str = "", nogroup: str = "", exact: str = "", page: int = 1, check_in: str = "",
                  check_out: str = "", facet: landing.Facet | None = None):
    q = q[:300]  # a query is a phrase; a page of text only burns CPU in the query parser
    # The filter form sends free-text characteristics as `t.Модель` and number ranges as `rmin.Год`/`rmax.Год`;
    # links and the API use the canonical `attr=Модель:…` and `range=Год:2015-2020`.
    attr, range_ = list(attr), list(range_)
    form_ranges: dict[str, list[str]] = {}
    for k, v in list(request.query_params.multi_items())[:80]:
        v = v.strip()
        if k.startswith("t.") and v:
            attr.append(f"{k[2:]}:{v}")
        elif k[:5] in ("rmin.", "rmax.") and v:
            form_ranges.setdefault(k[5:], ["", ""])[k[:5] == "rmax."] = v.replace(" ", "")
    range_ += [f"{k}:{lo}-{hi}" for k, (lo, hi) in form_ranges.items()]
    d = Direction(direction) if direction in Direction._value2member_map_ else None
    c = Condition(condition) if condition in Condition._value2member_map_ else None
    st = SellerType(seller_type) if seller_type in SellerType._value2member_map_ else None
    current = repo.category_by_slug(category)
    spec = filter_spec(current.slug if current else None, city, i18n.current())
    kinds = {a["name"]: a["type"] for a in spec["attributes"]}
    chosen = {k: v for k, v in parse_attrs(attr).items() if kinds.get(k) in ("select", "text")}
    if facet:
        chosen = facet.chosen()
    spans = {k: v for k, v in parse_ranges(range_).items() if kinds.get(k) == "range"}
    district = district if district in geo.DISTRICTS.get(city, {}) else ""
    posted = posted if posted in POSTED else ""
    sort = sort if sort in SORTS else "new"
    user = user_of(request)
    here = geo.parse(request.cookies.get("near"))  # rounded in the browser, kept only in its cookie
    near = here or geo.point(city or (user.city if user else "") or "")
    stay, stay_error = None, ""
    if spec.get("stay"):
        try:
            stay = parse_stay(check_in, check_out)
        except HTTPException as exc:
            stay_error = str(exc.detail)
    if not stay:
        check_in = check_out = ""
    items = search_briefs(q or None, d, category or None, city or None, parse_decimal(price_min), parse_decimal(price_max),
                          c, sort, chosen, near=near, seller_type=st, with_photo=bool(with_photo),
                          delivery=bool(delivery), district=district or None, posted=posted or None, ranges=spans,
                          exact=bool(exact), stay=stay)
    if facet:
        items = [x for x in items if facet.has(x)]
    read = query.understand(q) if q.strip() and not exact else None  # «поняли так» chips above the results
    if read is not None:  # a field the person set wins over the text, so the chips show what was applied
        read.city = None if city else read.city
        read.price_min = None if price_min else read.price_min
        read.price_max = None if price_max else read.price_max
        read.condition = None if condition else read.condition
    understood = query.summary(read, i18n.current()) if read is not None and read.changed else []
    partial = bool(read and read.terms and items) and not all(
        search_index._has(search_index.text_of(items[0]), w) for w in read.terms)
    filters = dict(q=q, direction=direction, category=category, city=city, price_min=price_min,
                   price_max=price_max, condition=condition, sort=sort, seller_type=st.value if st else "",
                   with_photo="1" if with_photo else "", delivery="1" if delivery else "", district=district,
                   posted=posted, check_in=check_in, check_out=check_out, exact="1" if exact else "",
                   nogroup="1" if nogroup else "")
    ranges_in = range_texts(range_, spans)
    path = repo.category_path(category)
    section = path[0] if path else None
    search_id = analytics.log_search(q, len(items)) if q.strip() and not group and page == 1 else None
    ungrouped = set(filter(None, request.cookies.get("ungroup", "").split(".")))
    total = len(items)
    groups: dict = {}
    lead = None
    if not nogroup:
        items, groups = ranking.group_similar(items, ungrouped)
        if group and group in groups:  # «ещё N похожих»: the group opened on its own
            lead = next((x for x in items if x.id == group), None)
    # «Показать ещё»: PAGE cards at a time; the button fetches only the next part (no full reload)
    part = request.headers.get("x-requested-with") == "fetch" and page > 1
    if page > 1 and not part and PAGE * (page - 1) >= len(items):  # past the end, for example after listings were sold
        url = request.url.remove_query_params("page")
        prefix = "/kk" if getattr(request.state, "lang", None) == "kk" else ""
        return RedirectResponse(prefix + url.path + (f"?{url.query}" if url.query else ""), 302)
    shown = items[PAGE * (page - 1): PAGE * page]
    opened = [lead, *(x for x, _score in groups[lead.id])] if lead else []
    fresh = ranking.fresh_dates(shown + opened)
    why = {x.id: ranking.explain(x, q=q, city=city or None, sort=sort, fresh=fresh.get(x.id), near=near)
           for x in shown + opened}
    shown = repo.hydrate(shown)
    if lead:  # the opened group is drawn as cards, the others only as a count
        full = {x.id: x for x in repo.hydrate(opened)}
        groups = {**groups, lead.id: [(full[x.id], score) for x, score in groups[lead.id] if x.id in full]}
        lead = full.get(lead.id)
    if part:
        return render(request, "partials/cards.html", items=shown, why=why,
                      groups=groups, more=len(items) > PAGE * page, page=page)
    # SEO: a category, a city, a make or a model is its own page, and so is each next part of its list. Any other
    # filter, a text search or a sort is the same page narrowed down: it points to that page and is not indexed.
    place = city if city in places.CITIES else ""
    canon = places.path(current.slug if current else "", place, *(facet.parts() if facet else ()))
    extra = {k for k, v in filters.items() if v and k not in ("category", "city") and not (k == "sort" and v == "new")}
    narrowed = bool(extra or spans or group or (chosen and not facet))
    if page > 1 and not narrowed:
        canon += f"?page={page}"
    thin = total < (landing.MIN_FACET if facet else 1)
    seo_head, seo_title, seo_description, seo_ld = catalog_seo(current, place, items, i18n.current(), facet, page)
    return render(request, "catalog.html", canon_path=canon, noindex=narrowed or thin, seo_head=seo_head, facet=facet,
                  facet_up=places.path(current.slug, place, facet.make) if facet else "",
                  near_links=None if narrowed else landing.links(current.slug if current else "", place, facet),
                  seo_title=seo_title, seo_description=seo_description, page_jsonld=seo_ld,
                  items=shown, more=len(items) > len(shown), page=page, found=len(items),
                  filters=filters, tab_query=_query(filters, chosen, ranges_in, drop=("direction",)), sorts=SORTS, current_category=current, why=why,
                  groups=groups, group_lead=lead, total=total, nogroup=bool(nogroup), search_id=search_id,
                  located=bool(here), understood=understood, partial=partial,
                  path=path, subcategories=[x for x in repo.categories() if section and x.parent == section.slug],
                  attr_filters=spec["attributes"], chosen=chosen, ranges_in=ranges_in, spec=spec,
                  active=active_filters(filters, chosen, ranges_in, spec), stay_error=stay_error,
                  view="list" if request.cookies.get("view") == "list" else "grid")


def range_texts(raw: list[str], known) -> dict[str, tuple[str, str]]:
    """`Год:2015-2020` -> {"Год": ("2015", "2020")} as typed, for the form and the chips."""
    spans = {r.rpartition(":")[0].strip(): r.rpartition(":")[2] for r in raw}
    return {k: (v.partition("-")[0].strip(), v.partition("-")[2].strip()) for k, v in spans.items() if k in known}


def saved_filters(params) -> list[str]:
    """Names of the catalog filters kept in a saved search, for its page."""
    f = params.filters
    spec = filter_spec(params.category, params.city, i18n.current())
    flat = {"condition": params.condition.value if params.condition else "", **{k: v for k, v in f.items() if isinstance(v, str)}}
    spans = range_texts(f.get("range") or [], {a["name"] for a in spec["attributes"] if a["type"] == "range"})
    return [label for label, _href in active_filters(flat, parse_attrs(f.get("attr") or []), spans, spec)]


def _query(filters: dict, chosen: dict, ranges_in: dict, drop: tuple = ()) -> str:
    """The current filters as a query string: links that change one thing keep the rest."""
    pairs = [(k, v) for k, v in filters.items() if v and k not in drop and not (k == "sort" and v == "new")]
    pairs += [("attr", f"{k}:{v}") for k, vs in chosen.items() for v in vs]
    pairs += [("range", f"{k}:{lo}-{hi}") for k, (lo, hi) in ranges_in.items()]
    return urlencode(pairs)


def active_filters(filters: dict, chosen: dict, ranges_in: dict, spec: dict) -> list[tuple[str, str]]:
    """Chips above the results: what is applied now and a link that drops just that one."""
    labels = {a["name"]: a["label"] for a in spec["attributes"]}
    values = {a["name"]: {o["value"]: o["label"] for o in a["options"]} for a in spec["attributes"]}
    base = {k: v for k, v in filters.items() if v}
    attrs = [(k, v) for k, vs in chosen.items() for v in vs]
    spans = [(k, f"{lo}-{hi}") for k, (lo, hi) in ranges_in.items()]

    def url(*drop_keys, drop_attr=None, drop_range=None) -> str:
        pairs = [(k, v) for k, v in base.items() if k not in drop_keys]
        pairs += [("attr", f"{k}:{v}") for k, v in attrs if (k, v) != drop_attr]
        pairs += [("range", f"{k}:{v}") for k, v in spans if k != drop_range]
        return "/catalog?" + urlencode(pairs)

    out = []
    pick = lambda key, val: next((o["label"] for o in spec[key] if o["value"] == val), val)
    lo, hi = filters.get("price_min"), filters.get("price_max")
    if lo or hi:
        label = f"{lo} – {hi}" if lo and hi else f"{i18n.gettext('от')} {lo}" if lo else f"{i18n.gettext('до')} {hi}"
        out.append((f"{label} ₸", url("price_min", "price_max")))
    if filters.get("condition"):
        out.append((pick("conditions", filters["condition"]), url("condition")))
    if filters.get("seller_type"):
        out.append((pick("seller_types", filters["seller_type"]), url("seller_type")))
    if filters.get("district"):
        out.append((filters["district"], url("district")))
    if filters.get("posted"):
        out.append((pick("posted", filters["posted"]), url("posted")))
    if filters.get("check_in"):
        day = lambda v: ".".join(reversed(v.split("-")))[:5]
        out.append((f"{i18n.gettext('Свободно')}: {day(filters['check_in'])}–{day(filters['check_out'])}",
                    url("check_in", "check_out")))
    if filters.get("with_photo"):
        out.append((i18n.gettext("С фото"), url("with_photo")))
    if filters.get("delivery"):
        out.append((i18n.gettext("С доставкой"), url("delivery")))
    if filters.get("exact"):
        out.append((i18n.gettext("Дословный поиск"), url("exact")))
    if filters.get("nogroup"):
        out.append((i18n.gettext("Без группировки"), url("nogroup")))
    for k, v in attrs:
        out.append((f"{labels.get(k, k)}: {values.get(k, {}).get(v, v)}", url(drop_attr=(k, v))))
    for k, (lo, hi) in ranges_in.items():
        out.append((f"{labels.get(k, k)}: {lo or '…'} – {hi or '…'}", url(drop_range=k)))
    return out


@router.post("/search/click/{log_id}", status_code=204)
def search_click(log_id: int):
    """A result of a text search was opened (sent by the catalog page with sendBeacon)."""
    analytics.search_clicked(log_id)
    return Response(status_code=204)


@router.post("/catalog/ungroup")
def catalog_ungroup(request: Request, ids: str = Form(""), back: str = Form("/catalog")):
    """«Ошибка группировки»: these listings are no longer grouped for this browser (kept in a cookie)."""
    import re as _re

    marked = [i for i in request.cookies.get("ungroup", "").split(".") if i]
    marked += [i for i in ids.split(",") if _re.fullmatch(r"L[0-9a-f]{10}", i)]
    resp = RedirectResponse(safe_path(back), status_code=303)
    resp.set_cookie("ungroup", ".".join(dict.fromkeys(marked))[-3000:].lstrip("."), max_age=60 * 60 * 24 * 90,
                    samesite="lax", httponly=True)
    return resp


@router.get("/photo-search", response_class=HTMLResponse)
def photo_search_page(request: Request):
    return render(request, "photo_search.html", searched=False, results=[], error="")


@router.post("/photo-search", response_class=HTMLResponse)
async def photo_search(request: Request):
    from ...modules.listings import read_limited
    from ...modules.search import by_photo

    raw = await request.form()
    f = raw.get("photo")
    if not isinstance(f, UploadFile) or not f.filename:
        return render(request, "photo_search.html", searched=False, results=[], error="Выберите фото")
    try:
        results = by_photo(await read_limited(f))
    except HTTPException as exc:
        return render(request, "photo_search.html", searched=False, results=[], error=exc.detail)
    return render(request, "photo_search.html", searched=True, results=results, error="")


@router.get("/bot", response_class=HTMLResponse)
def bot_page(request: Request, q: str = ""):
    params = bot.parse_request(q) if q.strip() else None
    locked = bool(params) and not pay.has_access(user_of(request))
    matches = bot.find_matches(params) if params and not locked else []
    examples = [
        "Куплю 15 ноутбуков Lenovo ThinkPad до 2,7 млн в Алматы",
        "Ищу iPhone 15 Pro до 470 000",
        "PlayStation 5 сатып аламын 270 000 дейін",
    ]
    return render(request, "bot.html", q=q, params=params, matches=matches, examples=examples, locked=locked,
                  plans=pay.plans(("access",)), cities=repo.CITIES, categories=repo.categories())


@router.get("/compare", response_class=HTMLResponse)
def compare_page(request: Request, ids: str = ""):
    try:
        data = cmp.compare(ids.split(","), user_of(request))
    except HTTPException as exc:
        return render(request, "compare.html", data=None, error=exc.detail)
    return render(request, "compare.html", data=data, error="")
