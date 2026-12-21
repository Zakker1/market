"""Server-rendered web pages. They call the same module functions as the API."""
from __future__ import annotations

import logging
import re
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import quote, urlencode
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Form, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from markupsafe import Markup
from pydantic import ValidationError
from starlette.datastructures import UploadFile  # request.form() returns the Starlette class

from ..core import analytics, channels, geo, i18n, legal, notify, otp, privacy, query, repo, search_index
from ..core.config import settings
from ..core.models import Account, Condition, Direction, ItemStatus, ListingStatus, MatchType, SellerType
from ..core.rbac import ROLE_NAMES, Perm, can
from ..modules import account as acct
from ..modules import admin as adm
from ..modules import auth, bot, ranking, trust
from ..modules import chat as ch
from ..modules import compare as cmp
from ..modules import favorites as fav_mod
from ..modules import feed as feed_mod
from ..modules import listings as lst
from ..modules import moderation as mod
from ..modules import orders as ords
from ..modules import payments as pay
from ..modules import reputation as rep
from ..modules import tasks as tk
from ..modules.listings import ListingIn, attach_photo, create_listing, read_limited
from ..modules.search import POSTED, SORTS, filter_spec, parse_attrs, parse_ranges, parse_stay, search_listings

router = APIRouter(include_in_schema=False)
log = logging.getLogger("sauda.web")
templates = Jinja2Templates(directory=Path(__file__).resolve().parent.parent / "templates")

COOKIE = "sauda_session"

DIRECTIONS = {
    Direction.sale: ("Продажа", "Сату"),
    Direction.buy: ("Покупка", "Сатып алу"),
    Direction.exchange: ("Обмен", "Айырбас"),
}
MATCH_LABELS = {
    MatchType.full: "Полное совпадение",
    MatchType.aggregate: "Совокупная партия",
    MatchType.partial: "Частичное совпадение",
    MatchType.undetermined: "Неопределённое",
}


def money(value) -> str:
    if value is None:
        return ""
    value = Decimal(value)
    if value == 0:
        return i18n.gettext("Бесплатно")
    return f"{value:,.0f}".replace(",", " ") + " ₸"


def ago(dt: datetime) -> str:
    minutes = int((datetime.now(UTC) - dt).total_seconds() // 60)
    if minutes < 60:
        return f"{max(minutes, 1)} {i18n.gettext('мин назад')}"
    if minutes < 60 * 24:
        return f"{minutes // 60} {i18n.gettext('ч назад')}"
    return f"{minutes // (60 * 24)} {i18n.gettext('дн назад')}"


KZ_TIME = ZoneInfo("Asia/Almaty")


def local_time(dt: datetime | None, fmt: str = "%d.%m.%Y %H:%M") -> str:
    """Dates are stored in UTC and shown in Kazakhstan time."""
    return dt.astimezone(KZ_TIME).strftime(fmt) if dt else ""


EVENT_NAMES = {
    "created": "Создано", "published": "Опубликовано", "confirmed": "Актуальность подтверждена", "copied": "Создано копированием", "status": "Статус", "price": "Цена",
    "edit": "Изменено", "reserve_extended": "Резерв продлён", "reserve_expired": "Резерв истёк",
    "expired": "Срок запроса истёк", "photo_added": "Добавлено фото", "photo_removed": "Удалено фото", "video_added": "Добавлено видео", "video_removed": "Удалено видео",
}

templates.env.add_extension("jinja2.ext.i18n")
templates.env.install_gettext_callables(i18n.gettext, i18n.ngettext, newstyle=True)
templates.env.filters["t"] = i18n.gettext  # for labels that come from data: categories, statuses
templates.env.filters["money"] = money


def price_unit(x) -> str:
    """«за сутки» / «в месяц» after the price of a rental (core/realty.py); empty for a sale."""
    from ..core import realty

    unit = realty.price_unit(x)
    return i18n.gettext(unit) if unit else ""


templates.env.globals["price_unit"] = price_unit
templates.env.globals["suggest_for"] = lambda f, picked: list(dict.fromkeys(
    v for p in picked for v in (f.get("suggest") or {}).get(p, [])))
templates.env.globals["car_models"] = __import__("app.core.taxonomy", fromlist=["CAR_MODELS"]).CAR_MODELS


_REASON_PARTS = (
    (re.compile(r"^Партия собрана из (\d+) объявлений$"), "Партия собрана из {0} объявлений"),
    (re.compile(r"^в наличии (\d+) из (\d+)$"), "в наличии {0} из {1}"),
    (re.compile(r"^дороже бюджета на ([\d ]+) ₸$"), "дороже бюджета на {0} ₸"),
)


def reason_t(text: str) -> str:
    """The bot explains a match in Russian with numbers inside; other languages get the same sentence from the catalog."""
    if not text or i18n.current() == i18n.DEFAULT:
        return text
    head, sep, tail = text.partition("Отклонения: ")
    parts = tail.split(", ") if sep and not head else [text]
    out = []
    for part in parts:
        for rx, key in _REASON_PARTS:
            m = rx.match(part)
            if m:
                part = i18n.gettext(key).format(*m.groups())
                break
        else:
            part = i18n.gettext(part)
        out.append(part)
    return (i18n.gettext("Отклонения:") + " " if sep and not head else "") + ", ".join(out)


templates.env.filters["reason_t"] = reason_t
# Card and avatar colours come from a hash of the title; they stay inside the brand's sky, sea and teal band
# (no purple or pink), with an occasional warm sun tone.
BRAND_HUES = (190, 196, 202, 208, 214, 182, 176, 220, 198, 38)
templates.env.filters["brand_hue"] = lambda h: BRAND_HUES[int(h or 0) % len(BRAND_HUES)]
templates.env.globals["public_url"] = settings.public_url.rstrip("/")
templates.env.globals["hero_3d"] = settings.hero_3d
# «№ FB90-D281-053A» instead of «fb90d281053a»: the same unguessable id, easy to read out to support
templates.env.filters["order_no"] = lambda oid: "-".join(str(oid).upper()[i:i + 4] for i in range(0, len(str(oid)), 4))
templates.env.globals["google_verification"] = settings.google_site_verification
templates.env.globals["yandex_verification"] = settings.yandex_verification
templates.env.globals["districts"] = geo.DISTRICTS


def listing_jsonld(x) -> dict:
    """schema.org Product with an Offer, so search engines show price and availability."""
    base = settings.public_url.rstrip("/")
    data = {
        "@context": "https://schema.org", "@type": "Product", "name": x.title, "description": x.description[:500],
        "offers": {"@type": "Offer", "price": str(x.price), "priceCurrency": "KZT", "url": f"{base}/listing/{x.id}",
                   "availability": "https://schema.org/InStock" if x.status.value == "active"
                   else "https://schema.org/SoldOut" if x.status.value == "sold" else "https://schema.org/LimitedAvailability",
                   "itemCondition": "https://schema.org/NewCondition" if x.condition.value == "new"
                   else "https://schema.org/UsedCondition",
                   "areaServed": x.city},
    }
    if x.photos:
        data["image"] = [p.url if p.url.startswith("http") else base + p.url for p in x.photos[:5]]
    data["sku"] = x.id
    cat = repo.category_by_slug(x.category)
    data["category"] = cat.name if cat else x.category
    brand = (x.attributes or {}).get("Бренд")
    if brand:
        data["brand"] = {"@type": "Brand", "name": str(brand)[:80]}
    if x.seller_name:
        data["offers"]["seller"] = {"@type": "Organization" if x.seller_type.value == "business" else "Person",
                                    "name": x.seller_name}
    return data


def breadcrumbs_jsonld(x) -> dict:
    """BreadcrumbList: Главная > category > listing, shown by search engines above the title."""
    base = settings.public_url.rstrip("/")
    cat = next((c for c in repo.categories() if c.slug == x.category), None)
    items = [("Sauda", f"{base}/"), (cat.name if cat else x.category, f"{base}/catalog?category={x.category}"),
             (x.title, f"{base}/listing/{x.id}")]
    return {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "name": n, "item": u} for i, (n, u) in enumerate(items)]}


templates.env.globals["breadcrumbs_jsonld"] = breadcrumbs_jsonld


def site_jsonld() -> list[dict]:
    """Home page: the site with its search box (sitelinks search) and the organisation."""
    base = settings.public_url.rstrip("/")
    return [
        {"@context": "https://schema.org", "@type": "WebSite", "name": settings.app_name, "url": f"{base}/",
         "inLanguage": ["ru", "kk"],
         "potentialAction": {"@type": "SearchAction", "target": f"{base}/catalog?q={{search_term_string}}",
                             "query-input": "required name=search_term_string"}},
        {"@context": "https://schema.org", "@type": "Organization", "name": settings.app_name, "url": f"{base}/",
         "logo": f"{base}/static/icons/icon-512.png"},
    ]


def ads_word(n: int, lang: str) -> str:
    """«1 объявление», «3 объявления», «5 объявлений»; Kazakh has one form after a number."""
    if lang == "kk":
        return "хабарландыру"
    if n % 10 == 1 and n % 100 != 11:
        return "объявление"
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return "объявления"
    return "объявлений"


def catalog_seo(current, city: str, items: list, lang: str) -> tuple[str, str, list[dict]]:
    """Title, description and structured data of a category (× city) page, from what is really on it."""
    base = settings.public_url.rstrip("/")
    name = (current.name_kk if lang == "kk" and current.name_kk else current.name) if current else i18n.gettext("Все объявления")
    where = i18n.gettext(city) if city else i18n.gettext("Казахстан")
    title = f"{name}: {i18n.gettext('купить новые и б/у')} ({where})"
    prices = sorted(x.price for x in items if x.price > 0 and x.direction.value == "sale")
    desc = f"{len(items)} {ads_word(len(items), lang)} · {name} · {where}."
    if prices:
        desc += f" {i18n.gettext('Цены от')} {money(prices[0])}."
    desc += " " + i18n.gettext("Свежие сверху, без платного поднятия. История цены у каждого объявления.")
    crumbs = [("Sauda", f"{base}/"), (i18n.gettext("Каталог"), f"{base}/catalog")]
    for c in repo.category_path(current.slug) if current else []:
        crumbs.append((c.name_kk if lang == "kk" and c.name_kk else c.name, f"{base}/catalog?category={c.slug}"))
    data = [{"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "name": n, "item": u} for i, (n, u) in enumerate(crumbs)]}]
    if items:
        data.append({"@context": "https://schema.org", "@type": "ItemList", "numberOfItems": len(items),
                     "itemListElement": [{"@type": "ListItem", "position": i + 1, "url": f"{base}/listing/{x.id}",
                                          "name": x.title} for i, x in enumerate(items[:24])]})
    return title, desc[:300], data


templates.env.globals["listing_jsonld"] = listing_jsonld
templates.env.filters["local"] = local_time
templates.env.filters["ago"] = ago


def top_slug(slug: str | None) -> str:
    """Top-level category of a listing's category, for its animated picture."""
    cat = repo.category_by_slug(slug)
    while cat and cat.parent:
        cat = repo.category_by_slug(cat.parent)
    return cat.slug if cat else "other"


def is_new(dt: datetime) -> bool:
    """Published within the last hour: the card says «только что»."""
    return (datetime.now(UTC) - dt).total_seconds() < 3600


# Sub-categories with a drawing of their own; the rest use the drawing of their top-level category
ART_SUBCATS = {"laptops": "laptops", "computers": "laptops", "tv": "tv", "monitors": "tv", "audio": "audio",
               "gaming": "gaming", "photo": "photo"}


def art_slug(slug: str | None) -> str:
    """Which drawing a listing without photos shows: its sub-category's if there is one, else its top category's."""
    return ART_SUBCATS.get(slug or "") or top_slug(slug)


templates.env.globals.update(top_slug=top_slug, art_slug=art_slug, is_new=is_new)
templates.env.globals.update(
    app_name=settings.app_name,
    cities=repo.CITIES,
    directions=DIRECTIONS,
    match_labels=MATCH_LABELS,
    category_by_slug=repo.category_by_slug,
    max_photos=settings.max_photos,
    max_video_mb=settings.max_video_mb,
    max_video_sec=settings.max_video_sec,
    vision_on=bool(settings.vision_api_key),
    status_names={s.value: name for s, name in lst.STATUS_NAMES.items()},
    event_names=EVENT_NAMES,
    daily_publications=settings.daily_publications,
    max_photo_mb=settings.max_photo_mb,
    can=can,
    Perm=Perm,
    role_names=ROLE_NAMES,
)


def user_of(request: Request) -> Account | None:
    return repo.account_for_token(request.cookies.get(COOKIE, ""))


# Texts that app.js shows itself (toasts, switching labels); the page passes their translation in #js-i18n.
JS_STRINGS = (
    "Смотрим на фото…", "Черновик составлен по фото автоматически.", "Черновик по похожим объявлениям и цвету на фото.",
    "Похожие продаются примерно за", "Проверьте и поправьте: заполнены только пустые поля.",
    "Не получилось. Заполните поля вручную.",
    "Эта функция появится на следующем этапе", "Сравнить можно до пяти объявлений", "В сравнении", "Сравнить",
    "В сравнении 1, добавьте ещё", "Бюджет до, ₸", "Доплата, ₸", "Цена, ₸", "Бесплатно", "Без фото",
    "Отметьте объявления", "Похоже на просьбу о предоплате. Будьте осторожны.", "Не получилось", "В избранном",
    "В избранное", "Слежу за ценой", "Следить за ценой", "Сообщим, когда цена снизится", "Больше не следим за ценой",
    "Нет связи с сервером", "до", "Сохранено на этом устройстве. Войдите, чтобы не потерять",
    "Избранное с этого устройства перенесено в аккаунт",
)


def render(request: Request, name: str, **ctx) -> HTMLResponse:
    # ?hl=kk gives every page its own address per language, so search engines index both versions (hreflang)
    hl = request.query_params.get("hl")
    lang = hl if hl in i18n.LANGS else i18n.pick(request.cookies.get(i18n.COOKIE), request.headers.get("accept-language"))
    i18n.set_lang(lang)
    cats = repo.categories()
    user = user_of(request)
    common = {"user": user, "categories": cats, "unread": repo.unread_total(user.id) if user else 0,
              "bell": notify.unread_count(user.id) if user else 0,
              "fav_ids": repo.favorite_ids(user.id) if user else set(),
              "top_categories": [c for c in cats if c.parent is None and c.slug != "other"],
              "sections": [(c, [x for x in cats if x.parent == c.slug]) for c in cats if c.parent is None],
              "lang": lang, "langs": i18n.LANGS,
              "js_i18n": {x: i18n.gettext(x) for x in JS_STRINGS} if lang != i18n.DEFAULT else None, "consent_docs": legal.missing(user.id) if user else [],
              "legal_docs": legal.DOCS,
              # light or dark, chosen with the toggle in the header and kept in a cookie (no inline script under the CSP)
              "theme": "dark" if request.cookies.get("theme") == "dark" else "light"}
    return templates.TemplateResponse(request, name, {**common, **ctx})


def _dec(raw: str | None) -> Decimal | None:
    try:
        return Decimal(raw.replace(" ", "")) if raw else None
    except InvalidOperation:
        return None


@router.get("/", response_class=HTMLResponse)
def home(request: Request):
    # «Свежие объявления»: only by freshness (no VIP or promotion), all cards the same size
    fresh = search_listings(direction=Direction.sale)[:10]
    requests_ = search_listings(direction=Direction.buy)[:3]
    swaps = search_listings(direction=Direction.exchange)[:1]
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
                  page_jsonld=site_jsonld())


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


# ---------- map search: listings by district centre, never the exact address ----------

MAP_ITEMS = 6  # listings shown in a marker's popup; the rest open in the catalog


@router.get("/map", response_class=HTMLResponse)
def map_page(request: Request, q: str = "", category: str = "", city: str = "", direction: str = "sale"):
    return render(request, "map.html", q=q[:300], category=category, city=city if city in geo.CITIES else "",
                  direction=direction if direction in Direction._value2member_map_ else "",
                  tiles=settings.map_tiles_url, attribution=settings.map_attribution,
                  centre=geo.point(city) if city in geo.CITIES else None)


@router.get("/map/points")
def map_points(request: Request, q: str = "", category: str = "", city: str = "", direction: str = "sale",
               price_min: str = "", price_max: str = ""):
    """Listings grouped by district (or city) centre: one point per place with the count and a few cards."""
    i18n.set_lang(i18n.pick(request.cookies.get(i18n.COOKIE), request.headers.get("accept-language")))
    d = Direction(direction) if direction in Direction._value2member_map_ else None
    items = search_listings(q[:300] or None, d, category or None, city or None, _dec(price_min), _dec(price_max))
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
            p["items"].append({"id": x.id, "title": x.title, "price": int(x.price),
                               "thumb": x.photos[0].thumb_url if x.photos else None})
    out = []
    for p in places.values():
        link = {"city": p["city"], **({"district": p["district"]} if p["district"] else {}),
                **({"q": q} if q else {}), **({"category": category} if category else {}),
                **({"direction": direction} if direction else {})}
        p["href"] = f"/catalog?{urlencode(link)}"
        p["place"] = i18n.gettext(p["city"]) + (f", {p['district']}" if p["district"] else "")  # city name in the UI language
        out.append(p)
    out.sort(key=lambda p: -p["count"])
    return JSONResponse({"total": len(items), "places": out}, headers={"Cache-Control": "no-store"})


@router.get("/catalog", response_class=HTMLResponse)
def catalog(request: Request, q: str = "", direction: str = "", category: str = "", city: str = "",
            price_min: str = "", price_max: str = "", condition: str = "", sort: str = "new",
            attr: list[str] = Query(default_factory=list, max_length=30),
            range_: list[str] = Query(default_factory=list, alias="range", max_length=10),
            seller_type: str = "", with_photo: str = "", delivery: str = "", district: str = "", posted: str = "",
            group: str = "", nogroup: str = "", exact: str = "", page: int = Query(1, ge=1, le=1000),
            check_in: str = Query("", max_length=10), check_out: str = Query("", max_length=10)):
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
    items = search_listings(q or None, d, category or None, city or None, _dec(price_min), _dec(price_max),
                            c, sort, chosen, near=near, seller_type=st, with_photo=bool(with_photo),
                            delivery=bool(delivery), district=district or None, posted=posted or None, ranges=spans,
                            exact=bool(exact), stay=stay)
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
                   posted=posted, check_in=check_in, check_out=check_out)
    raw_ranges = {k: v for k, v in ((r.rpartition(":")[0].strip(), r.rpartition(":")[2]) for r in range_) if k in spans}
    ranges_in = {k: tuple(p.strip() for p in (v.partition("-")[0], v.partition("-")[2])) for k, v in raw_ranges.items()}
    path = repo.category_path(category)
    section = path[0] if path else None
    fresh = ranking.fresh_dates(items)
    why = {x.id: ranking.explain(x, q=q, city=city or None, sort=sort, fresh=fresh.get(x.id), near=near) for x in items}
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
    shown = items[: PAGE * page]
    if request.headers.get("x-requested-with") == "fetch" and page > 1:
        return render(request, "partials/cards.html", items=items[PAGE * (page - 1): PAGE * page], why=why,
                      groups=groups, more=len(items) > PAGE * page, page=page)
    # SEO: a category, or a category in a city, is its own page; any other filter, a text search, a sort or a
    # further page is the same page narrowed down, so it points to that page and is not indexed itself.
    canon_q = [("category", current.slug)] if current else []
    if city in repo.CITIES:
        canon_q.append(("city", city))
    canon = "/catalog" + (f"?{urlencode(canon_q)}" if canon_q else "")
    extra = {k for k, v in filters.items() if v and k not in ("category", "city") and not (k == "sort" and v == "new")}
    seo_title, seo_description, seo_ld = catalog_seo(current, city if city in repo.CITIES else "", items, i18n.current())
    return render(request, "catalog.html", canon_path=canon, noindex=bool(extra or chosen or spans or page > 1 or not items),
                  seo_title=seo_title, seo_description=seo_description, page_jsonld=seo_ld,
                  items=shown, more=len(items) > len(shown), page=page, found=len(items),
                  filters=filters, sorts=SORTS, current_category=current, why=why,
                  groups=groups, group_lead=lead, total=total, nogroup=bool(nogroup), search_id=search_id,
                  located=bool(here), understood=understood, partial=partial,
                  path=path, subcategories=[x for x in repo.categories() if section and x.parent == section.slug],
                  attr_filters=spec["attributes"], chosen=chosen, ranges_in=ranges_in, spec=spec,
                  active=_active_filters(filters, chosen, ranges_in, spec), stay_error=stay_error,
                  view="list" if request.cookies.get("view") == "list" else "grid")


@router.post("/catalog/save")
def catalog_save(request: Request, q: str = Form(""), category: str = Form(""), city: str = Form(""),
                 price_max: str = Form(""), direction: str = Form("")):
    """«Сохранить поиск»: the catalog's query becomes a search task; the bot then reports new matches."""
    back = "/catalog?" + urlencode({k: v for k, v in (("q", q), ("category", category), ("city", city),
                                                      ("price_max", price_max), ("direction", direction)) if v})
    user = _need_user(request, back)
    if isinstance(user, RedirectResponse):
        return user
    if not q.strip() and not repo.category_by_slug(category):
        return RedirectResponse(back, status_code=303)
    params = _task_params(q[:200], category if repo.category_by_slug(category) else "", "1", price_max, city, "")
    params.text = q[:200]
    try:
        task = tk.create(user, tk.TaskIn(params=params))
    except HTTPException as exc:
        target = "/access" if exc.status_code == 402 else "/tasks"
        return RedirectResponse(f"{target}?err={quote(str(exc.detail))}", status_code=303)
    return RedirectResponse(f"/tasks/{task.id}", status_code=303)


def _active_filters(filters: dict, chosen: dict, ranges_in: dict, spec: dict) -> list[tuple[str, str]]:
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
    resp = RedirectResponse(_safe(back), status_code=303)
    resp.set_cookie("ungroup", ".".join(dict.fromkeys(marked))[-3000:].lstrip("."), max_age=60 * 60 * 24 * 90,
                    samesite="lax", httponly=True)
    return resp


@router.get("/listing/{listing_id}", response_class=HTMLResponse)
def listing_page(request: Request, listing_id: str):
    user = user_of(request)
    listing = lst.visible_listing(listing_id, user)  # 404 for someone else's draft
    is_owner = bool(user and listing.owner_id == user.id)
    # «Похожие»: the same subcategory first, then the rest of its section; five in a row on a computer
    path_ = repo.category_path(listing.category)
    similar = [x for x in search_listings(category=listing.category) if x.id != listing.id][:10]
    if len(similar) < 10 and path_ and path_[0].slug != listing.category:
        seen_ids = {x.id for x in similar} | {listing.id}
        similar += [x for x in search_listings(category=path_[0].slug) if x.id not in seen_ids][:10 - len(similar)]
    similar = similar[:10]
    moderation_info = None
    if is_owner and listing.status.value in ("pending", "rejected"):
        moderation_info = {
            "reasons": mod.reasons_for(listing.id),
            "appeal_open": bool(repo.cases(listing_id=listing.id, kind="appeal", status="open")),
        }
    can_report = bool(user and not is_owner and listing.status.value in ("active", "reserved"))
    watching = bool(user and repo.favorite_state(user.id, listing.id)[1])
    rep.record_view(listing, request, user)
    price_note = None if is_owner or listing.status.value not in ("active", "reserved") else bot.price_note(listing)
    market = bot.price_market(listing)
    from ..core import translate

    ui = i18n.pick(request.cookies.get(i18n.COOKIE), request.headers.get("accept-language"))
    translate_to = (ui if translate.language_of(f"{listing.title} {listing.description}") != ui else None) \
        if translate.configured() else None
    seller = rep.profile(listing.owner_id) if listing.owner_id else None
    deal_id, reviewed = rep.deal_for(listing.id, user.id) if user and not is_owner else (None, False)
    can_confirm = False  # a chat confirmation no longer gives a review: only the receipt code does
    from ..core import vin as vin_mod

    return render(request, "listing.html", listing=listing, similar=similar, is_owner=is_owner, price_note=price_note, market=market,
                  translate_to=translate_to, vin=vin_mod.decode(listing.attributes.get("VIN"), listing.attributes),
                  history=repo.events_of(listing.id)[-12:][::-1] if is_owner else [],
                  moderation=moderation_info, can_report=can_report, report_reasons=mod.REPORT_REASONS,
                  category=repo.category_by_slug(listing.category), watching=watching,
                  fav_count=repo.favorites_count(listing.id) if is_owner else 0,
                  stats=rep.stats(listing.id) if is_owner else None, seller=seller, deal_id=deal_id,
                  reviewed=reviewed, can_confirm=can_confirm, cmp_candidates=_compare_candidates(listing),
                  order=ords.current_for(listing.id, user) if user else None,
                  can_buy=ords.can_buy(listing), no_return=ords.no_return(listing.category),
                  close_plan=(close_plan := pay.closing_plan(listing) if is_owner else None),
                  close_price=pay.price_of(close_plan) if close_plan else 0, realty=_realty_view(listing))


def _realty_view(listing) -> dict | None:
    """Mortgage calculator for real estate on sale, the calendar for daily rentals (core/realty.py)."""
    from ..core import realty

    if realty.mortgage_ok(listing):
        return {"kind": "mortgage", "presets": realty.MORTGAGE_PRESETS}
    if realty.is_daily(listing):
        return {"kind": "daily", "busy": [d.isoformat() for d in realty.busy_days(listing.id)],
                "beds": ch.realty_beds(listing), "max_nights": realty.MAX_NIGHTS}
    return None


@router.post("/listing/{listing_id}/booking")
def listing_booking(request: Request, listing_id: str, check_in: str = Form(""), check_out: str = Form(""),
                    guests: str = Form("1"), text: str = Form("")):
    from ..core import realty

    user = _need_user(request, f"/listing/{listing_id}")
    if isinstance(user, RedirectResponse):
        return user
    try:
        conv = ch.booking(listing_id, user, realty.parse_day(check_in), realty.parse_day(check_out),
                          int(guests) if guests.strip().isdigit() else 0, text[:500])
    except HTTPException as exc:
        return RedirectResponse(f"/listing/{listing_id}?err={quote(str(exc.detail))}#stay", status_code=303)
    return RedirectResponse(f"/chats/{conv.id}", status_code=303)


@router.post("/listing/{listing_id}/calendar")
def listing_calendar(request: Request, listing_id: str, days: str = Form("")):
    """The owner's calendar: the taken nights as a comma-separated list of dates."""
    from ..core import realty

    user = _need_user(request, f"/listing/{listing_id}")
    if isinstance(user, RedirectResponse):
        return user
    x = lst.owned(listing_id, user)
    if not realty.is_daily(x):
        return RedirectResponse(f"/listing/{listing_id}", status_code=303)
    picked = [d for d in (realty.parse_day(v) for v in days.split(",")[: realty.CALENDAR_DAYS]) if d]
    realty.set_busy(x.id, picked)
    return RedirectResponse(f"/listing/{listing_id}?done=calendar#stay", status_code=303)


def _compare_candidates(listing) -> list:
    """What the compare picker offers: the same subcategory first, then the rest of its section."""
    path = repo.category_path(listing.category)
    section = path[0].slug if path else listing.category
    pool = [x for x in search_listings(category=section) if x.id != listing.id]
    pool.sort(key=lambda x: x.category != listing.category)  # stable: newest first inside each group
    return pool[:60]


@router.post("/listing/{listing_id}/report")
def listing_report(request: Request, listing_id: str, reason: str = Form(...), text: str = Form("")):
    user = user_of(request)
    if not user:
        return RedirectResponse(f"/login?next=/listing/{listing_id}", status_code=303)
    try:
        mod.report(lst.visible_listing(listing_id, user), user, mod.ReportIn(reason=reason, text=text[:1000]))
    except HTTPException as exc:
        if exc.status_code == 404:
            raise
        return RedirectResponse(f"/listing/{listing_id}?err={quote(str(exc.detail))}", status_code=303)
    return RedirectResponse(f"/listing/{listing_id}?reported=1", status_code=303)


@router.post("/listing/{listing_id}/appeal")
def listing_appeal(request: Request, listing_id: str, text: str = Form("")):
    user = user_of(request)
    if not user:
        return RedirectResponse(f"/login?next=/listing/{listing_id}", status_code=303)
    try:
        body = mod.AppealIn(text=text.strip()[:2000])
    except ValidationError:
        return RedirectResponse(f"/listing/{listing_id}?err={quote('Опишите ситуацию: минимум 10 символов')}",
                                status_code=303)
    try:
        mod.appeal(lst.owned(listing_id, user), user, body)
    except HTTPException as exc:
        if exc.status_code in (403, 404):
            raise
        return RedirectResponse(f"/listing/{listing_id}?err={quote(str(exc.detail))}", status_code=303)
    return RedirectResponse(f"/listing/{listing_id}?appealed=1", status_code=303)


CASE_KINDS = {"auto": "Автопроверка", "report": "Жалоба", "appeal": "Апелляция"}


@router.get("/moderation", response_class=HTMLResponse)
def moderation_page(request: Request):
    user = user_of(request)
    if not user:
        return RedirectResponse("/login?next=/moderation", status_code=303)
    if user.role_pending:
        return RedirectResponse("/admin/2fa?next=/moderation", status_code=303)
    if not can(user, Perm.moderate):
        raise HTTPException(404)
    items = [(c, repo.listing_by_id(c.listing_id)) for c in repo.cases(status="open")]
    from ..modules import disputes

    return render(request, "moderation.html", items=[(c, x) for c, x in items if x], kinds=CASE_KINDS,
                  appeals=trust.appeals(), business=trust.business_requests(), disputes=disputes.queue(user))


@router.post("/moderation/dispute/{order_id}")
def dispute_resolve(request: Request, order_id: str, decision: str = Form(...), refund_amount: int = Form(0),
                    note: str = Form(""), text: str = Form("")):
    """A moderator writes in a dispute or decides it: refund, release or partial."""
    from ..modules import disputes

    user = user_of(request)
    if not can(user, Perm.moderate):
        raise HTTPException(404)
    try:
        if decision == "message":
            disputes.write(user, order_id, text)
        elif decision in ("refund", "release", "partial"):
            disputes.decide(user, order_id, disputes.DecisionIn(decision=decision, refund_amount=max(refund_amount, 0),
                                                                note=note[:1000]))
        else:
            raise HTTPException(404)
    except HTTPException as exc:
        if exc.status_code == 404:
            raise
        return RedirectResponse(f"/moderation?err={quote(str(exc.detail))}#disputes", status_code=303)
    return RedirectResponse("/moderation?done=1#disputes", status_code=303)


@router.post("/moderation/{kind}/{item_id}")
def trust_resolve(request: Request, kind: str, item_id: int, decision: str = Form(...), note: str = Form("")):
    """Account appeals (PROF-004) and business checks (ID-003) from the moderation page."""
    user = user_of(request)
    if not can(user, Perm.moderate) or kind not in ("appeal", "business") or decision not in ("approve", "reject"):
        raise HTTPException(404)
    body = trust.Decision(decision=decision, note=note[:1000])
    try:
        (trust.decide_appeal if kind == "appeal" else trust.decide_business)(item_id, body, user)
    except HTTPException as exc:
        return RedirectResponse(f"/moderation?err={quote(str(exc.detail))}#{kind}", status_code=303)
    return RedirectResponse(f"/moderation?done=1#{kind}", status_code=303)


@router.post("/moderation/{case_id}")
def moderation_resolve(request: Request, case_id: int, decision: str = Form(...), note: str = Form("")):
    user = user_of(request)
    if not can(user, Perm.moderate):
        raise HTTPException(404)
    case = repo.case_by_id(case_id)
    if case is None or decision not in ("approve", "reject", "dismiss"):
        raise HTTPException(404)
    try:
        mod.resolve(case, mod.ResolveIn(decision=decision, note=note[:1000]), user)
    except HTTPException as exc:
        return RedirectResponse(f"/moderation?err={quote(str(exc.detail))}", status_code=303)
    return RedirectResponse("/moderation?done=1", status_code=303)


# Buttons on the owner's listing page: action name -> target status (None: special action).
OWNER_ACTIONS = {
    "publish": ListingStatus.active, "activate": ListingStatus.active, "restore": ListingStatus.active,
    "reserve": ListingStatus.reserved, "sold": ListingStatus.sold, "archive": ListingStatus.archived,
    "extend": None, "copy": None, "confirm": None,
}


@router.post("/listing/{listing_id}/action")
def listing_action(request: Request, listing_id: str, action: str = Form(...)):
    user = user_of(request)
    if not user:
        return RedirectResponse(f"/login?next=/listing/{listing_id}", status_code=303)
    if action not in OWNER_ACTIONS:
        raise HTTPException(400)
    try:
        listing = lst.owned(listing_id, user)
        if action == "copy":
            copy = lst.copy_listing(listing, user)
            return RedirectResponse(f"/listing/{copy.id}?copied=1", status_code=303)
        if action == "extend":
            lst.extend_reserve(listing, user.id)
        elif action == "confirm":
            lst.confirm_relevant(listing, user.id)
        else:
            lst.change_status(listing, OWNER_ACTIONS[action], user.id)
    except HTTPException as exc:
        if exc.status_code in (403, 404):
            raise
        return RedirectResponse(f"/listing/{listing_id}?err={quote(str(exc.detail))}", status_code=303)
    return RedirectResponse(f"/listing/{listing_id}?done={action}", status_code=303)


@router.post("/listing/{listing_id}/close")
def listing_close_pay(request: Request, listing_id: str, key: str = Form(...)):
    """Pay the closing fee (ТЗ 12); the listing goes to the archive once the provider confirms the payment."""
    user = user_of(request)
    if not user:
        return RedirectResponse(f"/login?next=/listing/{listing_id}", status_code=303)
    try:
        listing = lst.owned(listing_id, user)
        plan = pay.closing_plan(listing)
        if plan is None:
            lst.change_status(listing, ListingStatus.archived, user.id)
            return RedirectResponse(f"/listing/{listing_id}?done=archive", status_code=303)
        out = pay.create(user, plan, key[:64], listing_id)
    except HTTPException as exc:
        if exc.status_code in (403, 404):
            raise
        return RedirectResponse(f"/listing/{listing_id}?err={quote(str(exc.detail))}", status_code=303)
    return RedirectResponse(out.checkout_url or f"/listing/{listing_id}", status_code=303)


@router.get("/post", response_class=HTMLResponse)
def post_form(request: Request):
    if not user_of(request):
        return RedirectResponse("/login?next=/post", status_code=303)
    return render(request, "post.html", errors=[], form={}, attr_map=_attr_map())


def _attr_map() -> dict[str, list]:
    """Characteristics per category for the post form: [[name, options or null], ...], translated labels."""
    out = {}
    for c in repo.categories():
        names, options = lst.category_attributes(c.slug)
        out[c.slug] = [[n, i18n.gettext(n), options.get(n), [i18n.gettext(o) for o in options.get(n, [])]]
                       for n in names]
    return out


ITEM_STATUS_NAMES = {"available": "В наличии", "reserved": "Зарезервировано", "sold": "Продано"}
templates.env.globals["item_status_names"] = ITEM_STATUS_NAMES


def parse_positions(text: str) -> list[dict]:
    """ADV-008 from the post form: one position per line, «название — цена» (the price is optional)."""
    import re as _re

    out = []
    for line in (text or "").splitlines()[: lst.MAX_ITEMS]:
        line = line.strip(" -•\t")
        if not line:
            continue
        m = _re.match(r"^(.*?)\s*[—–-]\s*([\d\s]{1,12})\s*(?:₸|тг|тенге)?$", line)
        title, price = (m.group(1), int(m.group(2).replace(" ", ""))) if m and m.group(1) else (line, None)
        out.append({"title": title[:120], "price": price})
    return out


@router.post("/listing/{listing_id}/items")
async def listing_items_status(request: Request, listing_id: str):
    user = _need_user(request, f"/listing/{listing_id}")
    if isinstance(user, RedirectResponse):
        return user
    form = await request.form()
    try:
        ids = [int(x) for x in form.getlist("ids")]
        status = ItemStatus(str(form.get("status", "")))
        if ids:
            lst.set_items_status(lst.owned(listing_id, user), ids, status, user.id)
    except ValueError:
        pass
    except HTTPException as exc:
        return RedirectResponse(f"/listing/{listing_id}?err={quote(str(exc.detail))}#positions", status_code=303)
    return RedirectResponse(f"/listing/{listing_id}#positions", status_code=303)


@router.post("/post", response_class=HTMLResponse)
async def post_submit(request: Request):
    user = user_of(request)
    if not user:
        return RedirectResponse("/login?next=/post", status_code=303)
    raw = await request.form()
    files = [f for f in raw.getlist("photos") if isinstance(f, UploadFile) and f.filename]
    form = {k: v for k, v in raw.items() if isinstance(v, str)}
    attrs = {k[5:]: v for k, v in form.items() if k.startswith("attr.") and v.strip()}
    if len(files) > settings.max_photos:
        return render(request, "post.html", errors=[f"Не больше {settings.max_photos} фото"], form=form,
                      attr_map=_attr_map(), form_attrs=attrs)
    try:
        data = ListingIn(
            direction=form.get("direction", "sale"), title=form.get("title", ""),
            description=form.get("description", ""), category=form.get("category", ""),
            price=_dec(form.get("price")) or 0, quantity=int(form.get("quantity") or 1),
            condition=form.get("condition", "used"), city=form.get("city", ""),
            district=form.get("district") or None, exchange_for=form.get("exchange_for") or None,
            items=parse_positions(form.get("positions", "")), attributes=attrs, draft=form.get("draft") == "1",
            delivery=form.get("delivery") == "1",
        )
        listing = create_listing(data, user.name or "Пользователь", user.id, user)
    except (ValidationError, ValueError) as exc:
        return render(request, "post.html", errors=[str(exc).splitlines()[0]], form=form, attr_map=_attr_map(), form_attrs=attrs)
    except HTTPException as exc:
        return render(request, "post.html", errors=[exc.detail], form=form, attr_map=_attr_map(), form_attrs=attrs)
    # The listing is already saved; a bad photo is skipped and reported instead of losing the whole form.
    skipped = 0
    for f in files:
        try:
            listing = attach_photo(listing, await read_limited(f))
        except HTTPException:
            skipped += 1
    video = raw.get("video")
    if isinstance(video, UploadFile) and video.filename:
        try:
            listing = await run_in_threadpool(lst.attach_video, listing, await lst.read_video(video), user.id)
        except HTTPException:
            skipped += 1
    suffix = f"&skipped={skipped}" if skipped else ""
    if data.draft:
        return RedirectResponse(f"/listing/{listing.id}?draft=1{suffix}", status_code=303)
    return RedirectResponse(f"/listing/{listing.id}?new=1{suffix}", status_code=303)


@router.get("/photo-search", response_class=HTMLResponse)
def photo_search_page(request: Request):
    return render(request, "photo_search.html", searched=False, results=[], error="")


@router.post("/photo-search", response_class=HTMLResponse)
async def photo_search(request: Request):
    from ..modules.listings import read_limited
    from ..modules.search import by_photo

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


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request, next: str = "/profile"):
    return render(request, "login.html", step="phone", phone="", error="", next=_safe(next))


def _safe(path: str) -> str:
    # "//host" and "/\\host" would leave the site (browsers read a backslash as a slash). Browsers also drop tabs
    # and line breaks from a URL, so "/\t/host" turns into "//host": any control character is refused.
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in path):
        return "/profile"
    return path if path.startswith("/") and not path.startswith(("//", "/\\")) else "/profile"


def _needs_terms(phone: str) -> bool:
    acc = repo.account_by_phone(phone)
    return acc is None or bool(legal.missing(acc.id))


@router.post("/login", response_class=HTMLResponse)
def login_submit(request: Request, phone: str = Form(""), code: str = Form(""), next: str = Form("/profile"),
                 accept: str = Form(""), channel: str = Form(""), pow: str = Form("")):
    nxt = _safe(next)
    try:
        if not code:
            body = auth.StartIn(phone=phone, channel=channel if channel in otp.NAMES else None, pow=pow[:200] or None)
            sent = auth.start(body, request)
            return render(request, "login.html", step="code", phone=body.phone, error="", next=nxt,
                          terms=_needs_terms(body.phone), sent=sent, channel_names=otp.NAMES,
                          dev_code=settings.dev_sms_code if sent["channel"] == "dev" else "")
        result = auth.verify(auth.VerifyIn(phone=phone, code=code, accept_terms=accept == "on"), request)
    except ValidationError:
        return render(request, "login.html", step="phone", phone=phone, next=nxt,
                      error="Введите номер в формате +7 7XX XXX XX XX")
    except HTTPException as exc:
        if exc.status_code == 403:  # restricted: explain and offer an appeal (PROF-004)
            acc = repo.account_by_phone(auth.StartIn(phone=phone).phone)
            return render(request, "login.html", step="blocked", phone=phone, next=nxt, error="",
                          reason=acc.blocked_reason if acc else "",
                          appeal_token=(exc.headers or {}).get("X-Appeal-Token", ""))
        if exc.status_code == 428:  # many requests from this address: the page solves a small task (ADR-0006)
            return render(request, "login.html", step="phone", phone=phone, next=nxt, error="",
                          challenge=exc.detail["challenge"])
        if not code:  # the code could not be sent (limit or no channel reached the person)
            return render(request, "login.html", step="phone", phone=phone, next=nxt, error=exc.detail)
        dev = settings.environment == "development" and not otp.configured()
        return render(request, "login.html", step="code", phone=phone, next=nxt, error=exc.detail,
                      terms=_needs_terms(phone), channel_names=otp.NAMES,
                      sent={"channel": "dev" if dev else "", "channels": otp.configured(),
                            "telegram_bot": settings.telegram_bot_username or None},
                      dev_code=settings.dev_sms_code if dev else "")
    resp = RedirectResponse("/profile?restored=1" if result.restored else nxt, status_code=303)
    resp.set_cookie(COOKIE, result.token, httponly=True, samesite="lax", max_age=60 * 60 * 24 * 30,
                    secure=settings.environment != "development")
    return resp


@router.post("/login/resend", response_class=HTMLResponse)
def login_resend(request: Request, phone: str = Form(""), next: str = Form("/profile"), channel: str = Form("")):
    """«Не пришёл код? Отправить в …»: a new code through the chosen channel; a typed code is ignored."""
    return login_submit(request, phone=phone, code="", next=next, accept="", channel=channel, pow="")


@router.post("/login/appeal", response_class=HTMLResponse)
def login_appeal(request: Request, token: str = Form(""), text: str = Form("")):
    try:
        trust.file_appeal(trust.AppealIn(token=token, text=text))
    except ValidationError:
        return render(request, "login.html", step="blocked", phone="", next="/profile", reason="", appeal_token=token,
                      error="Опишите ситуацию подробнее: от 10 символов", appeal_text=text)
    except HTTPException as exc:
        return render(request, "login.html", step="blocked", phone="", next="/profile", reason="", appeal_token="",
                      error=exc.detail)
    return render(request, "login.html", step="appealed", phone="", next="/profile", error="")


@router.get("/lang/{code}")
def switch_lang(request: Request, code: str, next: str = "/"):
    response = RedirectResponse(_safe(next) if next != "/" else "/", status_code=303)
    if code in i18n.LANGS:
        response.set_cookie(i18n.COOKIE, code, max_age=365 * 24 * 3600, samesite="lax", httponly=True)
    return response


@router.get("/profile/export")
def profile_export(request: Request):
    user = user_of(request)
    if not user:
        return RedirectResponse("/login?next=/profile", status_code=303)
    body = privacy.export_zip(user.id)
    repo.audit(user.id, "account.export", "account", user.id)
    if user.email_verified:
        try:
            channels.email.send(user.email, f"Выгрузка данных {settings.app_name}",
                                "Вы скачали архив со своими данными. Если это были не вы, завершите чужие сеансы "
                                "в разделе «Безопасность».")
        except Exception:  # noqa: BLE001 - the download itself must not fail
            log.warning("export notice failed for %s", user.id)
    return Response(body, media_type="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="sauda-my-data.zip"'})


@router.post("/profile/deactivate")
def profile_deactivate(request: Request):
    """Hide my listings and pause my searches until I sign in again (ТЗ 16)."""
    user = user_of(request)
    if not user:
        return RedirectResponse("/login?next=/profile", status_code=303)
    privacy.deactivate(user.id)
    repo.audit(user.id, "account.deactivate", "account", user.id)
    resp = RedirectResponse("/?paused=1", status_code=303)
    resp.delete_cookie(COOKIE)
    return resp


@router.post("/profile/delete")
def profile_delete(request: Request, confirm: str = Form(""), code: str = Form("")):
    """Deletion needs the confirm word and a fresh SMS code (extra identity check), then waits 30 days."""
    user = user_of(request)
    if not user:
        return RedirectResponse("/login?next=/profile", status_code=303)
    if not code:
        if confirm.strip().upper() not in ("УДАЛИТЬ", "ЖОЮ"):
            return RedirectResponse("/profile?erase=confirm#privacy", status_code=303)
        try:
            auth.start(auth.StartIn(phone=user.phone), request)
        except HTTPException as exc:
            return RedirectResponse(f"/profile?erase=confirm&err={quote(str(exc.detail))}#privacy", status_code=303)
        return RedirectResponse("/profile?erase=code#privacy", status_code=303)
    if not repo.check_sms_code(user.phone, code.strip()):
        return RedirectResponse(f"/profile?erase=code&err={quote('Неверный или просроченный код')}#privacy",
                                status_code=303)
    privacy.deactivate(user.id, erase_later=True)
    repo.audit(user.id, "account.erase_scheduled", "account", user.id)
    resp = RedirectResponse("/?bye=1", status_code=303)
    resp.delete_cookie(COOKIE)
    return resp


# ---------- help, legal documents, consents (ТЗ 13 ADM-003, 16) ----------

FAQ = [
    ("Объявления", [
        ("Как подать объявление?", ("Нажмите «Подать объявление», выберите тип, категорию и заполните поля. Перед публикацией "
                                   "можно посмотреть, как объявление увидят покупатели.")),
        ("Сколько объявлений можно опубликовать?", ("До пяти публикаций за сутки. Черновики в лимит не входят: сохраните "
                                                   "объявление как черновик и опубликуйте позже.")),
        ("Почему объявление на проверке?", ("Новые объявления и существенные изменения проверяются автоматически. Если "
                                           "результат неоднозначен, объявление смотрит модератор. Решение придёт в уведомлении.")),
        ("Как работает резерв?", ("Резерв действует 72 часа, его можно один раз продлить ещё на 72 часа. Потом объявление "
                                 "снова становится активным.")),
    ]),
    ("Умный поиск и оплата", [
        ("Что умеет умный поиск?", ("Опишите, что ищете, своими словами на русском или казахском. Бот найдёт подходящие "
                                   "объявления и будет присылать новые совпадения, пока задание активно.")),
        ("Сколько стоит доступ?", "Доступ к умному поиску, «Покупке» и «Обмену» оплачивается за период. Автопродления нет."),
        ("Можно ли платно поднять объявление?", ("Нет, платного продвижения на Sauda нет. Порядок зависит только от "
                                                "совпадения с запросом и свежести.")),
    ]),
    ("Безопасность", [
        ("Продавец просит предоплату. Что делать?", ("Не переводите деньги продавцу напрямую и не переходите по ссылкам на оплату. "
                                                    "Если в объявлении есть кнопка «Купить», платите только ею: продавец получит "
                                                    "деньги, когда вы получите товар. Пожаловаться можно на странице объявления.")),
        ("Как увидеть, где выполнен вход?", ("Откройте профиль, раздел «Безопасность»: там список устройств, и любой сеанс "
                                            "можно завершить.")),
        ("Как сменить номер или email?", ("В разделе «Безопасность». Номер меняется только с подтверждённым email: код "
                                         "придёт в письме и в SMS на новый номер.")),
    ]),
    ("Аккаунт и данные", [
        ("Как скачать свои данные?", "Профиль, раздел «Мои данные», кнопка «Скачать мои данные». Придёт архив ZIP."),
        ("Как удалить аккаунт?", ("Профиль, раздел «Мои данные». Удаление выполняется через 30 дней; если за это время "
                                 "войти, оно отменится.")),
        ("Как временно скрыть объявления?", ("Приостановите аккаунт в разделе «Мои данные»: объявления скроются, поиски "
                                            "остановятся. Чтобы вернуться, просто войдите снова.")),
    ]),
]


@router.get("/help", response_class=HTMLResponse)
def help_page(request: Request):
    return render(request, "help.html", faq=FAQ, legal_docs=legal.DOCS)


@router.get("/account-deletion", response_class=HTMLResponse)
def account_deletion(request: Request):
    """Public how-to for deleting an account: the URL Google Play asks for in the Data safety form."""
    return render(request, "account_deletion.html")


@router.get("/legal/{doc}", response_class=HTMLResponse)
def legal_page(request: Request, doc: str):
    if doc not in legal.DOCS:
        raise HTTPException(404)
    title, version = legal.DOCS[doc]
    return render(request, f"legal/{doc}.html", doc=doc, doc_title=title, doc_version=version, legal_docs=legal.DOCS)


@router.post("/consent")
def consent_accept(request: Request, next: str = Form("/profile")):
    user = _need_user(request, "/profile")
    if isinstance(user, RedirectResponse):
        return user
    legal.accept(user.id, legal.missing(user.id))
    return RedirectResponse(_safe(next), status_code=303)


# ---------- security: devices, email and phone (AUTH-003/004/005) ----------

def _security(request: Request, user: Account, **extra):
    dev = settings.dev_sms_code if settings.environment == "development" else ""
    return render(request, "security.html", user=user, dev_code=dev,
                  sessions=repo.sessions_of(user.id, request.cookies.get(COOKIE, "")),
                  ok=request.query_params.get("ok", ""), err=request.query_params.get("err", ""), **extra)


@router.get("/security", response_class=HTMLResponse)
def security_page(request: Request):
    user = _need_user(request, "/security")
    if isinstance(user, RedirectResponse):
        return user
    email_new = repo.pending_target(f"email-new:{user.id}")
    phone_new = repo.pending_target(f"phone-sms:{user.id}")
    return _security(request, user, email_step="code" if email_new else "", email_new=email_new or "",
                     old_code_needed=bool(user.email_verified and repo.pending_target(f"email-old:{user.id}")),
                     phone_step="code" if phone_new else "", phone_new=phone_new or "")


def _back(anchor: str, ok: str = "", err: str = "") -> RedirectResponse:
    q = f"?ok={quote(ok)}" if ok else (f"?err={quote(err)}" if err else "")
    return RedirectResponse(f"/security{q}#{anchor}", status_code=303)


@router.post("/security/sessions/{session_id}/end")
def security_end_one(request: Request, session_id: str):
    user = _need_user(request, "/security")
    if isinstance(user, RedirectResponse):
        return user
    repo.end_sessions(user.id, session_id=session_id)
    repo.audit(user.id, "session.end", "account", user.id)
    return _back("devices", ok="Сеанс завершён")


@router.post("/security/sessions/end-others")
def security_end_others(request: Request):
    user = _need_user(request, "/security")
    if isinstance(user, RedirectResponse):
        return user
    n = repo.end_sessions(user.id, keep_token=request.cookies.get(COOKIE, ""))
    repo.audit(user.id, "session.end_others", "account", user.id, {"count": n})
    return _back("devices", ok="Другие сеансы завершены")


@router.post("/security/email")
def security_email(request: Request, step: str = Form(""), email: str = Form(""), code_new: str = Form(""),
                   code_old: str = Form("")):
    user = _need_user(request, "/security")
    if isinstance(user, RedirectResponse):
        return user
    try:
        if step == "confirm":
            acct.email_confirm(acct.EmailConfirm(code_new=code_new, code_old=code_old), user)
            return _back("email", ok="Email подтверждён")
        acct.email_start(acct.EmailStart(email=email), request, user)
    except ValidationError:
        return _back("email", err="Проверьте email")
    except HTTPException as exc:
        return _back("email", err=exc.detail)
    return _back("email")


@router.post("/security/phone")
def security_phone(request: Request, step: str = Form(""), phone: str = Form(""), email_code: str = Form(""),
                   sms_code: str = Form("")):
    user = _need_user(request, "/security")
    if isinstance(user, RedirectResponse):
        return user
    try:
        if step == "confirm":
            acct.phone_confirm(acct.PhoneConfirm(email_code=email_code, sms_code=sms_code), user)
            return _back("phone", ok="Номер изменён")
        acct.phone_start(acct.PhoneStart(phone=phone), request, user)
    except ValidationError:
        return _back("phone", err="Введите номер в формате +7 7XX XXX XX XX")
    except HTTPException as exc:
        return _back("phone", err=exc.detail)
    return _back("phone")


@router.post("/logout")
def logout(request: Request):
    user = user_of(request)
    if user:
        repo.audit(user.id, "auth.logout", "account", user.id)
    repo.delete_session(request.cookies.get(COOKIE, ""))
    resp = RedirectResponse("/", status_code=303)
    resp.delete_cookie(COOKIE)
    return resp


@router.get("/profile", response_class=HTMLResponse)
def profile_page(request: Request):
    user = user_of(request)
    if not user:
        return RedirectResponse("/login?next=/profile", status_code=303)
    mine = repo.listings_of(user.id)
    counts = {s.value: 0 for s in lst.STATUS_NAMES}
    for x in mine:
        counts[x.status.value] += 1
    tab = request.query_params.get("tab", "active")
    if tab not in counts:
        tab = "active"
    shown = [x for x in mine if x.status.value == tab]
    from ..modules import identity, shops

    return render(request, "profile.html", mine=shown, counts=counts, tab=tab,
                  business_reqs=trust.business_requests(account_id=user.id), shop=shops.shop(user.id),
                  shop_limit=settings.shop_daily_publications, base_limit=settings.daily_publications,
                  shop_price=pay.price_of("shop_month"), identity_at=identity.verified_at(user.id),
                  identity_checks=identity.checks(user.id), identity_dev=settings.environment == "development")


@router.post("/profile/bulk")
async def profile_bulk(request: Request):
    """Mass status change for the ticked listings (concept 3.2)."""
    user = user_of(request)
    if not user:
        return RedirectResponse("/login?next=/profile", status_code=303)
    form = await request.form()
    ids = [str(v) for v in form.getlist("ids")][:100]
    tab = str(form.get("tab", "active"))
    try:
        status = ListingStatus(str(form.get("status", "")))
    except ValueError:
        return RedirectResponse(f"/profile?tab={quote(tab)}", status_code=303)
    done = failed = 0
    for listing_id in dict.fromkeys(ids):
        try:
            lst.change_status(lst.owned(listing_id, user), status, user.id)
            done += 1
        except HTTPException:
            failed += 1
    return RedirectResponse(f"/profile?tab={quote(tab)}&bulk={done}&failed={failed}", status_code=303)


@router.post("/profile", response_class=HTMLResponse)
def profile_save(request: Request, name: str = Form(""), city: str = Form(""), hide_since: str = Form(""),
                 hide_sales: str = Form(""), seller_type: str = Form("")):
    user = user_of(request)
    if not user:
        return RedirectResponse("/login?next=/profile", status_code=303)
    extra = {"city": city} if city in repo.CITIES else {}
    if seller_type in ("private", "business"):
        extra["seller_type"] = seller_type
    repo.update_account(user.id, name=name.strip()[:60], hide_since=hide_since == "on", hide_sales=hide_sales == "on",
                        **extra)
    return RedirectResponse("/profile?saved=1", status_code=303)


@router.post("/profile/business")
def profile_business(request: Request, company: str = Form(""), bin: str = Form(""), text: str = Form("")):
    """ID-003: ask a staff member to confirm the business."""
    user = user_of(request)
    if not user:
        return RedirectResponse("/login?next=/profile", status_code=303)
    try:
        trust.request_business(user, trust.BusinessIn(company=company, bin=bin, text=text))
    except ValidationError:
        return RedirectResponse(f"/profile?berr={quote('Проверьте название и БИН: 12 цифр')}#business", status_code=303)
    except HTTPException as exc:
        return RedirectResponse(f"/profile?berr={quote(str(exc.detail))}#business", status_code=303)
    return RedirectResponse("/profile?bsent=1#business", status_code=303)


# ---------- admin panel ----------
# Staff pages answer 404 to everyone without the permission, so their existence is not advertised.

AUDIT_NAMES = {
    "user.block": "Блокировка", "user.unblock": "Разблокировка", "user.role": "Смена роли",
    "listing.archive": "Объявление в архив", "category.create": "Новая категория",
    "category.rename": "Переименование категории", "moderation.approve": "Модерация: одобрено",
    "moderation.reject": "Модерация: отклонено", "moderation.dismiss": "Жалоба отклонена",
    "category.attributes": "Характеристики категории", "category.attributes_reset": "Характеристики: как было",
    "tariff.set": "Изменение тарифа", "staff.2fa": "Вход сотрудника с кодом из приложения",
    "staff.bootstrap": "Администратор по SAUDA_ADMIN_PHONES", "staff.2fa_reset": "Сброс второго фактора",
    "auth.login": "Вход", "auth.login_failed": "Неверный код входа", "auth.login_blocked": "Вход заблокированного",
    "auth.logout": "Выход", "account.reactivate": "Аккаунт снова активен",
    "order.create": "Заказ создан", "order.offer_accept": "Продавец принял цену из чата", "order.invoice": "Счёт по SMS", "order.paid": "Заказ оплачен",
    "order.ship": "Продавец передал товар", "order.code_wrong": "Неверный код получения",
    "order.receive": "Товар получен", "order.cancel": "Заказ отменён", "order.auto_close": "Сделка закрыта сама",
    "order.late_payment": "Оплата после отмены, возврат", "order.taken": "Товар купил другой, возврат",
    "order.dispute": "Проблема с заказом", "order.dispute_withdraw": "Проблема отозвана",
    "order.dispute_decide": "Решение по проблеме",
    "payment.paid": "Платёж прошёл", "payment.failed": "Платёж отклонён", "payment.refund": "Возврат денег",
}
# journal groups on the admin page: the action names start with these
AUDIT_GROUPS = {"": "Все записи", "auth.": "Входы и выходы", "order.": "Сделки", "payment.": "Платежи",
                "staff.": "Сотрудники", "user.": "Пользователи", "moderation.": "Модерация"}
ORDER_STATUS_NAMES = {"awaiting": "Ждёт оплаты", "paid": "Оплачен", "shipped": "Передан", "completed": "Завершён",
                      "cancelled": "Отменён", "disputed": "Проблема"}
DICT_ACTIONS = ("category.create", "category.rename", "category.attributes", "category.attributes_reset", "tariff.set")


def attrs_to_text(c) -> str:
    """One characteristic per line: «Бренд: Apple, Samsung»; a name alone is free text."""
    return "\n".join(f"{a}: {', '.join(c.options[a])}" if c.options.get(a) else a for a in c.attributes)


def attrs_from_text(raw: str) -> dict[str, list[str] | None]:
    out: dict[str, list[str] | None] = {}
    for line in raw.splitlines()[:50]:
        name, sep, rest = line.partition(":")
        if not name.strip():
            continue
        opts = [o.strip() for o in rest.split(",") if o.strip()] if sep else []
        out[name.strip()] = opts or None
    return out


def _staff(request: Request, perm: Perm) -> Account:
    user = user_of(request)
    if not can(user, perm):
        raise HTTPException(404)
    return user


@router.get("/admin/", include_in_schema=False)
def admin_slash():
    return RedirectResponse("/admin", status_code=308)


@router.get("/admin", response_class=HTMLResponse)
def admin_page(request: Request, tab: str = "users", q: str = "", group: str = "", status: str = "",
               page: int = 1):
    user = user_of(request)
    if not user:
        return RedirectResponse("/login?next=/admin", status_code=303)
    if user.role_pending:  # staff: the code from the authenticator app first (ADR-0017)
        return RedirectResponse("/admin/2fa?next=/admin", status_code=303)
    tabs = [t for t, p in (("users", Perm.users_view), ("categories", Perm.categories_manage),
                           ("dicts", Perm.categories_manage), ("orders", Perm.audit_view),
                           ("audit", Perm.audit_view), ("analytics", Perm.analytics_view)) if can(user, p)]
    if not tabs and can(user, Perm.moderate):
        return RedirectResponse("/moderation", status_code=303)
    if not tabs:
        if settings.environment == "development" and not repo.has_admin():
            # a fresh local install: say how to make the first admin instead of a bare 404
            return render(request, "staff_2fa.html", step="no_admin", phone=user.phone, next="/admin")
        raise HTTPException(404)
    tab = tab if tab in tabs else tabs[0]
    ctx: dict = {"tab": tab, "tabs": tabs, "q": q}
    if tab == "users":
        ctx["accounts"] = repo.find_accounts(q.strip()[:60])
    elif tab == "dicts":  # ADM-002: characteristics, filters and tariffs, each change with its author
        cat = request.query_params.get("cat") or ""
        ctx["cat"] = repo.category_by_slug(cat)
        ctx["cat_text"] = attrs_to_text(ctx["cat"]) if ctx["cat"] else ""
        ctx["cat_custom"] = repo.category_attrs_custom(cat) if ctx["cat"] else False
        ctx["tariffs"] = adm.tariffs() if can(user, Perm.tariffs_manage) else None
        history = [e for e in repo.audit_entries() if e.action in DICT_ACTIONS][:50]
        ctx["history"] = history
        ctx["actors"] = {a: repo.account_by_id(a) for a in {e.actor_id for e in history if e.actor_id}}
        ctx["audit_names"] = AUDIT_NAMES
    elif tab == "orders":
        ctx["status"] = status if status in ORDER_STATUS_NAMES else ""
        ctx["orders"] = ords.staff_list(ctx["status"], q[:60])
        ctx["status_names"] = ORDER_STATUS_NAMES
    elif tab == "audit":
        group = group if group in AUDIT_GROUPS else ""
        page = max(1, min(page, 500))
        per = 100
        entries = repo.audit_entries(prefix=group or None, search=q[:60], limit=per + 1, offset=(page - 1) * per)
        ctx.update(group=group, groups=AUDIT_GROUPS, page=page, more=len(entries) > per)
        entries = entries[:per]
        actors = {e.actor_id for e in entries if e.actor_id}
        ctx["entries"] = entries
        ctx["actors"] = {a: repo.account_by_id(a) for a in actors}
        ctx["audit_names"] = AUDIT_NAMES
    elif tab == "analytics":
        from ..core import analytics

        ctx["a"] = analytics.report()
        ctx["cat_names"] = {c.slug: c.name for c in repo.categories()}
    return render(request, "admin.html", **ctx)


def _staff_next(path: str) -> str:
    return path if path in ("/admin", "/moderation") else "/admin"


@router.get("/admin/2fa", response_class=HTMLResponse)
def staff_2fa_page(request: Request, next: str = "/admin"):
    from ..core import staff2fa

    user = user_of(request)
    if not user:
        return RedirectResponse(f"/login?next={quote(_staff_next(next))}", status_code=303)
    if not user.role_pending:
        return RedirectResponse(_staff_next(next), status_code=303)
    e = staff2fa.enrolment(user)
    return render(request, "staff_2fa.html", step="code" if e["on"] else "enrol", next=_staff_next(next),
                  secret=e.get("secret", ""), qr=_otp_qr(e["uri"]) if e.get("uri") else "", error="")


def _otp_qr(uri: str) -> Markup:
    import segno

    return Markup(segno.make(uri, error="m").svg_inline(scale=5, border=2, dark="#111", light="#fff"))


@router.post("/admin/2fa", response_class=HTMLResponse)
def staff_2fa_submit(request: Request, code: str = Form(""), next: str = Form("/admin")):
    from ..core import staff2fa

    user = user_of(request)
    nxt = _staff_next(next)
    if not user or not user.role_pending:
        return RedirectResponse(nxt if user else f"/login?next={quote(nxt)}", status_code=303)
    try:
        backup = staff2fa.verify(user, code)
    except HTTPException as exc:
        backup, error = None, exc.detail
    else:
        error = "Неверный код. Возьмите свежий код из приложения." if backup is None else ""
    if backup is None:
        e = staff2fa.enrolment(user)
        return render(request, "staff_2fa.html", step="code" if e["on"] else "enrol", next=nxt,
                      secret=e.get("secret", ""), qr=_otp_qr(e["uri"]) if e.get("uri") else "", error=error)
    repo.confirm_staff_session(request.cookies.get(COOKIE, ""))
    repo.audit(user.id, "staff.2fa", "account", user.id, {"setup": bool(backup)})
    if backup:  # first sign-in with the app: the backup codes are shown once
        return render(request, "staff_2fa.html", step="backup", backup=backup, next=nxt)
    return RedirectResponse(nxt, status_code=303)


def _back(tab: str, msg: str | None = None, err: str | None = None) -> RedirectResponse:
    tail = f"&done={quote(msg)}" if msg else f"&err={quote(err)}" if err else ""
    return RedirectResponse(f"/admin?tab={tab}{tail}", status_code=303)


@router.post("/admin/users/{account_id}")
def admin_user_action(request: Request, account_id: str, action: str = Form(...), reason: str = Form(""),
                      role: str = Form("")):
    perm = Perm.roles_assign if action == "role" else Perm.users_block
    actor = _staff(request, perm)
    target = repo.account_by_id(account_id)
    if not target or action not in ("block", "unblock", "role"):
        raise HTTPException(404)
    try:
        if action == "block":
            if len(reason.strip()) < 3:
                return _back("users", err="Укажите причину блокировки")
            adm.block_user(target, actor, reason.strip()[:300])
        elif action == "unblock":
            adm.unblock_user(target, actor)
        else:
            adm.assign_role(target, actor, role)
    except HTTPException as exc:
        return _back("users", err=str(exc.detail))
    return _back("users", msg="Сохранено")


@router.post("/admin/categories")
def admin_category(request: Request, slug: str = Form(""), name: str = Form(""), name_kk: str = Form(""),
                   parent: str = Form(""), mode: str = Form("create")):
    actor = _staff(request, Perm.categories_manage)
    try:
        if mode == "rename":
            adm.rename_category(slug, adm.CategoryRename(name=name, name_kk=name_kk), actor)
        else:
            adm.create_category(adm.CategoryIn(slug=slug.strip(), name=name, name_kk=name_kk,
                                               parent=parent or None), actor)
    except ValidationError:
        return _back("categories", err="Проверьте поля: названия от 2 символов")
    except HTTPException as exc:
        return _back("categories", err=str(exc.detail))
    return _back("categories", msg="Сохранено")


@router.post("/admin/categories/{slug}/attributes")
def admin_category_attributes(request: Request, slug: str, text: str = Form(""), mode: str = Form("save")):
    actor = _staff(request, Perm.categories_manage)
    back = f"/admin?tab=dicts&cat={quote(slug)}"
    try:
        adm.set_attributes(slug, None if mode == "reset" else attrs_from_text(text[:20000]), actor)
    except HTTPException as exc:
        return RedirectResponse(f"{back}&err={quote(str(exc.detail))}", status_code=303)
    return RedirectResponse(f"{back}&done={quote('Сохранено')}", status_code=303)


@router.post("/admin/tariffs/{plan}")
def admin_tariff(request: Request, plan: str, price: str = Form("")):
    actor = _staff(request, Perm.tariffs_manage)
    try:
        value = int(price.replace(" ", ""))
        if not 0 <= value <= 1_000_000:
            raise ValueError
    except ValueError:
        return _back("dicts", err="Цена: целое число от 0 до 1 000 000 ₸")
    try:
        adm.set_tariff(plan, value, actor)
    except HTTPException as exc:
        return _back("dicts", err=str(exc.detail))
    return _back("dicts", msg="Тариф сохранён. Новая цена действует для новых оплат")


@router.post("/admin/listings/{listing_id}/archive")
def admin_archive(request: Request, listing_id: str, reason: str = Form("")):
    actor = _staff(request, Perm.listings_manage)
    listing = repo.listing_by_id(listing_id)
    if not listing:
        raise HTTPException(404)
    if len(reason.strip()) < 3:
        return RedirectResponse(f"/listing/{listing_id}?err={quote('Укажите причину')}", status_code=303)
    adm.force_archive(listing, actor, reason.strip()[:300])
    return RedirectResponse(f"/listing/{listing_id}?done=archive", status_code=303)


# ---------- chat ----------
# The page shows the dialog; app.js asks /chats/{id}/poll every few seconds for new messages.

def _need_user(request: Request, back: str) -> Account | RedirectResponse:
    user = user_of(request)
    return user or RedirectResponse(f"/login?next={quote(back)}", status_code=303)


@router.post("/listing/{listing_id}/chat")
def listing_chat(request: Request, listing_id: str, text: str = Form("")):
    # a guest comes back after signing in to the same message, ready to send: no hunting for the button again
    user = _need_user(request, f"/listing/{listing_id}?write={quote(text[:200]) or '1'}#write")
    if isinstance(user, RedirectResponse):
        return user
    try:
        conv = ch.start(listing_id, user, text[: ch.MAX_LEN])
    except HTTPException as exc:
        return RedirectResponse(f"/listing/{listing_id}?err={quote(str(exc.detail))}", status_code=303)
    return RedirectResponse(f"/chats/{conv.id}", status_code=303)


OFFER_SUM = re.compile(r"^Предлагаю цену: ([\d\s\u00a0]+)\u00a0?₸")


@router.post("/chats/{conversation_id}/offer/{message_id}/accept")
def accept_offer(request: Request, conversation_id: int, message_id: int):
    """«Принять»: the seller agrees to the buyer's price from an offer message; the buyer gets an order to pay."""
    user = _need_user(request, f"/chats/{conversation_id}")
    if isinstance(user, RedirectResponse):
        return user
    t = ch.thread(conversation_id, user)
    conv = t.conversation
    msg = next((m for m in t.messages if m.id == message_id and not m.mine and not m.deleted), None)
    found = OFFER_SUM.match(msg.body) if msg else None
    if conv.owner_id != user.id or not found:
        return RedirectResponse(f"/chats/{conversation_id}?err={quote('Предложение не найдено')}", status_code=303)
    amount = int("".join(ch_ for ch_ in found.group(1) if ch_.isdigit()) or 0)
    try:
        order = ords.accept_offer(user, conv.listing_id, conv.peer_id, amount)
    except HTTPException as exc:
        return RedirectResponse(f"/chats/{conversation_id}?err={quote(str(exc.detail))}", status_code=303)
    ch.send(conversation_id, user, f"Согласен на {ch.money(Decimal(order.amount))}. Заказ ждёт оплаты в разделе "
                                   "«Покупки и продажи».")
    return RedirectResponse(f"/chats/{conversation_id}", status_code=303)


@router.post("/listing/{listing_id}/offer")
def listing_offer(request: Request, listing_id: str, price: str = Form(""), text: str = Form("")):
    user = _need_user(request, f"/listing/{listing_id}")
    if isinstance(user, RedirectResponse):
        return user
    value = _dec("".join(c for c in price if c.isdigit()))
    try:
        if value is None:
            raise HTTPException(422, "Укажите цену")
        conv = ch.offer(listing_id, user, value, text[:500])
    except HTTPException as exc:
        return RedirectResponse(f"/listing/{listing_id}?err={quote(str(exc.detail))}", status_code=303)
    return RedirectResponse(f"/chats/{conv.id}", status_code=303)


@router.get("/chats", response_class=HTMLResponse)
def chats_page(request: Request):
    user = _need_user(request, "/chats")
    if isinstance(user, RedirectResponse):
        return user
    return render(request, "chats.html", conversations=repo.conversations_of(user.id), current=None)


@router.get("/chats/{conversation_id}", response_class=HTMLResponse)
def chat_page(request: Request, conversation_id: int):
    user = _need_user(request, f"/chats/{conversation_id}")
    if isinstance(user, RedirectResponse):
        return user
    t = ch.thread(conversation_id, user)
    return render(request, "chats.html", conversations=repo.conversations_of(user.id), current=t.conversation,
                  messages=t.messages, risky_note=any(m.warning for m in t.messages))


@router.post("/chats/{conversation_id}/call")
async def call_signal_send(request: Request, conversation_id: int):
    from ..modules import calls

    user = user_of(request)
    if not user:
        raise HTTPException(401)
    try:
        body = calls.SignalIn.model_validate(await request.json())
    except (ValueError, ValidationError) as exc:
        raise HTTPException(422, "Неверный сигнал") from exc
    return JSONResponse({"id": calls.send(conversation_id, user, body)})


@router.get("/chats/{conversation_id}/call")
def call_signal_poll(request: Request, conversation_id: int, after: int = 0):
    from ..modules import calls

    user = user_of(request)
    if not user:
        raise HTTPException(401)
    return JSONResponse({"signals": calls.receive(conversation_id, user, after), "ice": calls.ice_servers()})


@router.get("/chats/{conversation_id}/poll")
def chat_poll(request: Request, conversation_id: int, after: int = 0):
    user = user_of(request)
    if not user:
        raise HTTPException(401)
    t = ch.thread(conversation_id, user, after)
    i18n.set_lang(i18n.pick(request.cookies.get(i18n.COOKIE), request.headers.get("accept-language")))
    return JSONResponse({"messages": [
        {"id": m.id, "body": m.body, "mine": m.mine, "warning": m.warning,
         "warning_text": i18n.gettext(m.warning_text) if m.warning_text else None,
         "time": local_time(m.created_at, "%H:%M")} for m in t.messages]})


@router.post("/chats/{conversation_id}")
def chat_send(request: Request, conversation_id: int, text: str = Form(""), action: str = Form("send"),
              hours: int = Form(-1)):
    user = _need_user(request, f"/chats/{conversation_id}")
    if isinstance(user, RedirectResponse):
        return user
    try:
        if action in ("block", "unblock"):
            ch.block(conversation_id, user, action == "block")
        elif action in ("close", "reopen"):
            ch.close(conversation_id, user, action == "close")
        elif action == "mute":
            ch.mute(conversation_id, user, hours)
        else:
            ch.send(conversation_id, user, text[: ch.MAX_LEN])
    except HTTPException as exc:
        if exc.status_code == 404:
            raise
        return RedirectResponse(f"/chats/{conversation_id}?err={quote(str(exc.detail))}", status_code=303)
    if request.headers.get("x-requested-with") == "fetch":
        return JSONResponse({"ok": True})
    return RedirectResponse(f"/chats/{conversation_id}", status_code=303)


@router.post("/chats/{conversation_id}/messages/{message_id}")
def chat_message_change(request: Request, conversation_id: int, message_id: int, text: str = Form(""),
                        action: str = Form("edit")):
    user = _need_user(request, f"/chats/{conversation_id}")
    if isinstance(user, RedirectResponse):
        return user
    try:
        ch.edit(conversation_id, message_id, user, None if action == "delete" else text)
    except HTTPException as exc:
        if exc.status_code == 404:
            raise
        return RedirectResponse(f"/chats/{conversation_id}?err={quote(str(exc.detail))}", status_code=303)
    return RedirectResponse(f"/chats/{conversation_id}#m{message_id}", status_code=303)


# ---------- notifications ----------

@router.get("/notifications", response_class=HTMLResponse)
def notifications_page(request: Request):
    user = _need_user(request, "/notifications")
    if isinstance(user, RedirectResponse):
        return user
    items = notify.list_for(user.id)
    unread_ids = {n.id for n in items if n.read_at is None}
    notify.mark_read(user.id)  # opening the page reads them; the list still highlights what was new
    prefs, email = notify.get_settings(user.id)
    from ..core import webpush

    return render(request, "notifications.html", items=items, fresh=unread_ids, prefs=prefs, email=email,
                  kinds={k: v[0] for k, v in notify.KINDS.items()}, channels=notify.CHANNELS, bell=0,
                  tg_linked=bool(otp.telegram_chat(user.phone)), tg_bot=settings.telegram_bot_username,
                  vapid_key=webpush.public_key() or "")


@router.post("/push/subscribe", status_code=204)
async def push_subscribe(request: Request):
    """The browser's Web Push subscription (JSON from PushManager.subscribe)."""
    from ..core import webpush

    user = user_of(request)
    if not user:
        raise HTTPException(401)
    try:
        sub = await request.json()
        endpoint, keys = str(sub["endpoint"]), sub["keys"]
        p256dh, auth_key = str(keys["p256dh"]), str(keys["auth"])
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(422, "Неверная подписка") from exc
    if not webpush.allowed_endpoint(endpoint) or len(p256dh) > 120 or len(auth_key) > 40:
        raise HTTPException(422, "Неверная подписка")
    webpush.subscribe(user.id, endpoint, p256dh, auth_key)
    return Response(status_code=204)


@router.post("/push/unsubscribe", status_code=204)
async def push_unsubscribe(request: Request):
    from ..core import webpush

    user = user_of(request)
    if not user:
        raise HTTPException(401)
    try:
        endpoint = str((await request.json())["endpoint"])
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(422) from exc
    webpush.unsubscribe(endpoint, user.id)
    return Response(status_code=204)


@router.post("/notifications/settings")
async def notifications_settings(request: Request):
    user = user_of(request)
    if not user:
        return RedirectResponse("/login?next=/notifications", status_code=303)
    form = await request.form()
    prefs = {k: {c: form.get(f"{k}.{c}") == "on" for c in notify.CHANNELS} for k in notify.KINDS}
    email = str(form.get("email", "")).strip()[:120]
    if email and ("@" not in email or " " in email):
        return RedirectResponse(f"/notifications?err={quote('Проверьте email')}#settings", status_code=303)
    notify.save_settings(user.id, prefs, email)
    return RedirectResponse("/notifications?done=1#settings", status_code=303)


# ---------- favorites ----------
# The hearts call these with fetch; without JavaScript the forms post and come back.

@router.post("/favorites/merge")
def favorite_merge(request: Request, ids: str = Form("")):
    """Hearts a guest left on this device join the account once they sign in (USER-001)."""
    user = user_of(request)
    if not user:
        return JSONResponse({"login": "/login?next=/favorites"}, status_code=401)
    added = fav_mod.merge(user, ids.split(",")[: fav_mod.MERGE_MAX])
    return JSONResponse({"added": added, "ids": sorted(repo.favorite_ids(user.id))})


@router.get("/favorites/cards", response_class=HTMLResponse)
def favorite_cards(request: Request, ids: str = ""):
    """Cards for a guest's hearts: the guest page asks for them, since the list lives only in the browser."""
    items = []
    for lid in dict.fromkeys(ids.split(",")[: fav_mod.MERGE_MAX]):
        found = repo.listing_by_id(lid.strip()) if lid.strip() else None
        if found and found.status in fav_mod.SAVABLE:
            items.append(found)
    return render(request, "partials/fav_cards.html", items=items)


@router.post("/favorites/{listing_id}")
def favorite_toggle(request: Request, listing_id: str, what: str = Form("fav")):
    user = user_of(request)
    if not user:
        return JSONResponse({"login": f"/login?next=/listing/{listing_id}"}, status_code=401)
    fav, watch = repo.favorite_state(user.id, listing_id)
    try:
        if what == "watch":
            fav_mod.save(listing_id, user, fav_mod.FavoriteIn(watch=not watch))
            fav, watch = True, not watch
        elif fav:
            repo.remove_favorite(user.id, listing_id)
            fav, watch = False, False
        else:
            fav_mod.save(listing_id, user, fav_mod.FavoriteIn())
            fav = True
    except HTTPException as exc:
        return JSONResponse({"error": exc.detail}, status_code=exc.status_code)
    if request.headers.get("x-requested-with") == "fetch":
        return JSONResponse({"fav": fav, "watch": watch})
    return RedirectResponse(f"/listing/{listing_id}", status_code=303)


@router.get("/favorites", response_class=HTMLResponse)
def favorites_page(request: Request):
    user = user_of(request)
    if not user:  # a guest's hearts are kept in the browser; app.js fills the page from /favorites/cards
        return render(request, "favorites.html", favorites=[], guest=True)
    return render(request, "favorites.html", favorites=repo.favorites_of(user.id))


@router.get("/history", response_class=HTMLResponse)
def history_page(request: Request):
    user = _need_user(request, "/history")
    if isinstance(user, RedirectResponse):
        return user
    return render(request, "history.html", items=repo.view_history(user.id))


@router.post("/history/clear")
def history_clear(request: Request):
    user = _need_user(request, "/history")
    if isinstance(user, RedirectResponse):
        return user
    repo.forget_views(user.id)
    return RedirectResponse("/history", status_code=303)


@router.post("/history/{listing_id}/remove")
def history_remove(request: Request, listing_id: str):
    user = _need_user(request, "/history")
    if isinstance(user, RedirectResponse):
        return user
    repo.forget_views(user.id, listing_id)
    return RedirectResponse("/history", status_code=303)


@router.post("/listing/{listing_id}/price")
def listing_price(request: Request, listing_id: str, price: str = Form("")):
    user = _need_user(request, f"/listing/{listing_id}")
    if isinstance(user, RedirectResponse):
        return user
    value = _dec(price)
    if value is None or value < 0:
        return RedirectResponse(f"/listing/{listing_id}?err={quote('Укажите цену')}", status_code=303)
    try:
        lst.change_price(listing_id, lst.PriceIn(price=value), user)
    except (HTTPException, ValidationError) as exc:
        detail = exc.detail if isinstance(exc, HTTPException) else "Проверьте цену"
        return RedirectResponse(f"/listing/{listing_id}?err={quote(str(detail))}", status_code=303)
    return RedirectResponse(f"/listing/{listing_id}?done=price", status_code=303)


@router.post("/listing/{listing_id}/video")
async def listing_video(request: Request, listing_id: str):
    """Add, replace or remove the listing's clip (owner only)."""
    user = _need_user(request, f"/listing/{listing_id}")
    if isinstance(user, RedirectResponse):
        return user
    raw = await request.form()
    try:
        listing = lst.owned(listing_id, user)
        f = raw.get("video")
        if raw.get("remove") == "1":
            lst.detach_video(listing, user.id)
        elif isinstance(f, UploadFile) and f.filename:
            await run_in_threadpool(lst.attach_video, listing, await lst.read_video(f), user.id)
        else:
            raise HTTPException(400, "Выберите видео")
    except HTTPException as exc:
        return RedirectResponse(f"/listing/{listing_id}?err={quote(str(exc.detail))}#video", status_code=303)
    return RedirectResponse(f"/listing/{listing_id}?done=video#video", status_code=303)


@router.post("/post/describe")
async def post_describe(request: Request):
    """«Описание по фото» on the posting form: a draft the person checks; nothing is saved."""
    user = user_of(request)
    if not user:
        return JSONResponse({"detail": "Войдите, чтобы подать объявление"}, status_code=401)
    raw = await request.form()
    f = raw.get("photo")
    if not isinstance(f, UploadFile) or not f.filename:
        return JSONResponse({"detail": "Сначала добавьте фото"}, status_code=400)
    try:
        draft = await run_in_threadpool(lst.describe, await read_limited(f), user)
    except HTTPException as exc:
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
    return JSONResponse(draft.model_dump())


# ---------- paid access ----------

@router.get("/access", response_class=HTMLResponse)
def access_page(request: Request):
    user = _need_user(request, "/access")
    if isinstance(user, RedirectResponse):
        return user
    package_daily, package_until = pay.package_of(user.id)
    return render(request, "access.html", plans=pay.plans(), active=pay.has_access(user),
                  until=pay.access_until(user.id), paywall=settings.paywall_enabled, payments=pay.history(user.id),
                  package_daily=package_daily, package_until=package_until,
                  base_daily=settings.daily_publications,
                  close_price=pay.price_of("close"), close_multi_price=pay.price_of("close_multi"))


@router.get("/access/receipt/{payment_id}", response_class=HTMLResponse)
def receipt_page(request: Request, payment_id: str):
    user = _need_user(request, "/access")
    if isinstance(user, RedirectResponse):
        return user
    try:
        r = pay.receipt(payment_id, user)
    except HTTPException as exc:
        if exc.status_code == 409:
            return RedirectResponse(f"/access?err={quote(str(exc.detail))}", status_code=303)
        raise
    return render(request, "receipt.html", r=r)


@router.post("/access")
def access_buy(request: Request, plan: str = Form(...), key: str = Form(...)):
    user = _need_user(request, "/access")
    if isinstance(user, RedirectResponse):
        return user
    try:
        out = pay.create(user, plan, key[:64])
    except HTTPException as exc:
        return RedirectResponse(f"/access?err={quote(str(exc.detail))}", status_code=303)
    return RedirectResponse(out.checkout_url or "/access", status_code=303)


@router.post("/profile/identity")
def profile_identity(request: Request, method: str = Form("manual")):
    from ..modules import identity

    user = _need_user(request, "/profile")
    if isinstance(user, RedirectResponse):
        return user
    try:
        check = identity.start(user, method if method in identity.METHODS else "manual")
    except HTTPException as exc:
        return RedirectResponse(f"/profile?ierr={quote(str(exc.detail))}#identity", status_code=303)
    return RedirectResponse(check.url or "/profile?isent=1#identity", status_code=303)


@router.get("/identity/test/{check_id}", response_class=HTMLResponse)
def identity_test_page(request: Request, check_id: str):
    """Development only: stands in for the provider's page."""
    from ..modules import identity

    user = _need_user(request, "/profile")
    if isinstance(user, RedirectResponse):
        return user
    if settings.environment != "development":
        raise HTTPException(404)
    mine = {c.id: c for c in identity.checks(user.id)}
    if check_id not in mine:
        raise HTTPException(404)
    return render(request, "identity_test.html", check=mine[check_id])


@router.post("/identity/test/{check_id}")
def identity_test_submit(request: Request, check_id: str, ok: str = Form("0")):
    from ..modules import identity

    user = _need_user(request, "/profile")
    if isinstance(user, RedirectResponse):
        return user
    if settings.environment != "development" or check_id not in {c.id for c in identity.checks(user.id)}:
        raise HTTPException(404)
    identity.decide(check_id, ok == "1", "Тестовая проверка", "provider:test")
    return RedirectResponse("/profile#identity", status_code=303)


@router.get("/identity/egov/{check_id}", response_class=HTMLResponse)
def identity_egov_page(request: Request, check_id: str):
    """Development stand-in for eGov Mobile: the real provider shows its own QR and returns the signed IIN."""
    from ..core import egov
    from ..modules import identity
    from ..modules.orders import qr_svg

    user = _need_user(request, "/profile")
    if isinstance(user, RedirectResponse):
        return user
    mine = {c.id: c for c in identity.checks(user.id)}
    if not isinstance(egov.provider(), egov.StubProvider) or check_id not in mine or mine[check_id].method != "egov":
        raise HTTPException(404)
    return render(request, "identity_egov.html", check=mine[check_id],
                  qr=qr_svg(f"{settings.public_url.rstrip('/')}/identity/egov/{check_id}"))


@router.post("/identity/egov/{check_id}")
def identity_egov_submit(request: Request, check_id: str, iin: str = Form(""), ok: str = Form("0")):
    from ..core import egov
    from ..modules import identity

    user = _need_user(request, "/profile")
    if isinstance(user, RedirectResponse):
        return user
    if not isinstance(egov.provider(), egov.StubProvider) or check_id not in {c.id for c in identity.checks(user.id)}:
        raise HTTPException(404)
    identity.egov_result(check_id, iin[:20], ok == "1", "provider:egov-stub")
    return RedirectResponse("/profile#identity", status_code=303)


@router.get("/pay/test/{payment_id}", response_class=HTMLResponse)
def test_checkout(request: Request, payment_id: str):
    """Development stand-in for a provider's payment page."""
    user = user_of(request)
    if not user or settings.payment_provider != "test" or settings.environment != "development":
        raise HTTPException(404)
    payment = pay.payment_of(payment_id, user.id)
    order = ords.get(payment.order_id, user) if payment.order_id else None  # the buyer sees what they pay for
    listing = repo.listing_by_id(order.listing_id) if order else None
    return render(request, "pay_test.html", payment=payment, item_title=order.title if order else "",
                  no_return=bool(listing) and ords.no_return(listing.category))


@router.post("/pay/test/{payment_id}")
def test_checkout_answer(request: Request, payment_id: str, answer: str = Form(...)):
    user = user_of(request)
    if not user or settings.payment_provider != "test" or settings.environment != "development":
        raise HTTPException(404)
    pay.payment_of(payment_id, user.id)  # 404 for someone else's payment
    out = pay.confirm(payment_id, answer == "pay", f"test-{payment_id[:8]}", source="test-page")
    if out.kind == "order" and out.order_id:
        if out.status == "paid":
            return RedirectResponse(f"/order/{out.order_id}?done=paid", status_code=303)
        return RedirectResponse(f"/order/{out.order_id}?err={quote('Оплата не прошла')}", status_code=303)
    if out.kind == "close" and out.listing_id:
        if out.status == "paid":
            return RedirectResponse(f"/listing/{out.listing_id}?done=archive", status_code=303)
        return RedirectResponse(f"/listing/{out.listing_id}?err={quote('Оплата не прошла')}", status_code=303)
    return RedirectResponse(f"/access?{'done' if out.status == 'paid' else 'err'}="
                            f"{quote('Оплата прошла' if out.status == 'paid' else 'Оплата не прошла')}",
                            status_code=303)


# ---------- safe deal: «Купить», QR, SMS invoice, order page ----------

def _order_err(where: str, exc: HTTPException) -> RedirectResponse:
    sep = "&" if "?" in where else "?"
    return RedirectResponse(f"{where}{sep}err={quote(str(exc.detail))}", status_code=303)


@router.post("/listing/{listing_id}/buy")
def listing_buy(request: Request, listing_id: str, remote: str = Form("")):
    """One tap: the order is created and the checkout opens at once."""
    user = _need_user(request, f"/listing/{listing_id}")
    if isinstance(user, RedirectResponse):
        return user
    try:
        out = ords.buy(user, listing_id, "button", remote={"1": True, "0": False}.get(remote))
    except HTTPException as exc:
        return _order_err(f"/listing/{listing_id}", exc)
    return RedirectResponse(out.checkout_url or f"/order/{out.id}", status_code=303)


@router.get("/buy/{listing_id}", response_class=HTMLResponse)
def qr_landing(request: Request, listing_id: str, qr: str = ""):
    """What the buyer's camera opens from the seller's QR: the item and one «Оплатить» button."""
    listing = lst.visible_listing(listing_id, user_of(request))
    valid = len(qr) == 16 and ords.hmac.compare_digest(qr, ords.qr_token(listing))
    return render(request, "buy_qr.html", listing=listing, qr=qr, valid=valid,
                  available=listing.status.value == "active")


@router.post("/buy/{listing_id}")
def qr_pay(request: Request, listing_id: str, qr: str = Form("")):
    back = f"/buy/{listing_id}?qr={quote(qr)}"
    user = _need_user(request, back)
    if isinstance(user, RedirectResponse):
        return user
    try:
        out = ords.buy(user, listing_id, "qr", qr[:32])
    except HTTPException as exc:
        return _order_err(back, exc)
    return RedirectResponse(out.checkout_url or f"/order/{out.id}", status_code=303)


@router.get("/listing/{listing_id}/qr", response_class=HTMLResponse)
def seller_qr(request: Request, listing_id: str):
    user = _need_user(request, f"/listing/{listing_id}/qr")
    if isinstance(user, RedirectResponse):
        return user
    listing = lst.owned(listing_id, user)
    url = ords.qr_url(listing)
    return render(request, "seller_qr.html", listing=listing, svg=ords.qr_svg(url), url=url,
                  since=datetime.now(UTC).isoformat())


@router.get("/listing/{listing_id}/qr/poll")
def seller_qr_poll(request: Request, listing_id: str, since: str):
    user = user_of(request)
    if not user:
        raise HTTPException(401)
    lst.owned(listing_id, user)
    try:
        when = datetime.fromisoformat(since)
    except ValueError:
        raise HTTPException(422) from None
    paid = ords.latest_paid(listing_id, user, when)
    return JSONResponse({"paid": bool(paid), "order": paid.id if paid else None})


@router.post("/listing/{listing_id}/invoice")
def listing_invoice(request: Request, listing_id: str, phone: str = Form(...), remote: str = Form("")):
    user = _need_user(request, f"/listing/{listing_id}")
    if isinstance(user, RedirectResponse):
        return user
    try:
        out = ords.invoice(user, listing_id, phone, remote == "1")
    except HTTPException as exc:
        return _order_err(f"/listing/{listing_id}", exc)
    return RedirectResponse(f"/order/{out.id}?done=invoice", status_code=303)


@router.get("/orders", response_class=HTMLResponse)
def orders_page(request: Request):
    user = _need_user(request, "/orders")
    if isinstance(user, RedirectResponse):
        return user
    mine = ords.mine(user)
    return render(request, "orders.html", buying=[o for o in mine if o.role == "buyer"],
                  selling=[o for o in mine if o.role == "seller"])


@router.get("/order/{order_id}", response_class=HTMLResponse)
def order_page(request: Request, order_id: str):
    user = _need_user(request, f"/order/{order_id}")
    if isinstance(user, RedirectResponse):
        return user
    from ..modules import disputes

    order = ords.get(order_id, user)
    dispute = disputes.get(order_id, user) if order.dispute_id else None
    listing = repo.listing_by_id(order.listing_id)
    no_return = bool(listing) and ords.no_return(listing.category)
    reasons = {k: v for k, v in disputes.REASONS.items() if not no_return or k in ords.NO_RETURN_REASONS}
    return render(request, "order.html", order=order, listing=listing, dispute=dispute, no_return=no_return,
                  reasons=reasons, seller_verified=rep.verified_seller(order.seller_id))


@router.post("/order/{order_id}/{action}")
def order_action(request: Request, order_id: str, action: str, code: str = Form(""), tracking: str = Form(""),
                 text: str = Form(""), reason: str = Form("other"), rating: int = Form(0)):
    user = _need_user(request, f"/order/{order_id}")
    if isinstance(user, RedirectResponse):
        return user
    here = f"/order/{order_id}"
    try:
        if action == "pay":
            out = ords._checkout(order_id, user)
            return RedirectResponse(out.checkout_url or here, status_code=303)
        if action == "ship":
            ords.ship(user, order_id, tracking)
        elif action == "receive":
            ords.receive(user, order_id, code)
        elif action == "resend":
            ords.resend(user, order_id)
        elif action == "cancel":
            ords.cancel(user, order_id)
        elif action == "dispute":
            if len(text.strip()) < 3:
                raise HTTPException(422, "Опишите проблему в паре слов")
            ords.dispute(user, order_id, text, reason)
        elif action == "dispute-message":
            from ..modules import disputes

            disputes.write(user, order_id, text)
            return RedirectResponse(f"{here}#dispute", status_code=303)
        elif action == "withdraw":
            from ..modules import disputes

            disputes.withdraw(user, order_id)
        elif action == "review":
            if not 1 <= rating <= 5:
                raise HTTPException(422, "Поставьте оценку от 1 до 5")
            ords.api_review(order_id, ords.OrderReviewIn(rating=rating, text=text[:1000]), user)
        else:
            raise HTTPException(404)
    except HTTPException as exc:
        if exc.status_code == 404:
            raise
        return _order_err(here, exc)
    return RedirectResponse(f"{here}?done={action}", status_code=303)


# ---------- public profile, deals, reviews ----------

@router.get("/user/{account_id}", response_class=HTMLResponse)
def user_page(request: Request, account_id: str, q: str = ""):
    from ..modules import shops

    p = rep.profile(account_id)
    user = user_of(request)
    shop = shops.shop(account_id) if p.seller_type == "business" else None
    active = p.active
    if q.strip():  # search within the shop
        from ..core import search_index

        active = search_index.match(active, q)
    return render(request, "user.html", p=p, negative=rep.NEGATIVE, shop=shop, active=active, q=q,
                  following=bool(user and shop and shops.is_following(user.id, account_id)))


@router.get("/shop/{account_id}")
def shop_alias(account_id: str):
    return RedirectResponse(f"/user/{account_id}", status_code=301)


@router.post("/user/{account_id}/follow")
def user_follow(request: Request, account_id: str, on: str = Form("1")):
    from ..modules import shops

    user = _need_user(request, f"/user/{account_id}")
    if isinstance(user, RedirectResponse):
        return user
    try:
        shops.follow(user, account_id, on == "1")
    except HTTPException as exc:
        return RedirectResponse(f"/user/{account_id}?err={quote(str(exc.detail))}", status_code=303)
    return RedirectResponse(f"/user/{account_id}", status_code=303)


@router.post("/profile/shop")
def profile_shop(request: Request, name: str = Form(""), about: str = Form(""), hours: str = Form("")):
    from ..modules import shops

    user = _need_user(request, "/profile")
    if isinstance(user, RedirectResponse):
        return user
    try:
        shops.save(user, shops.ShopIn(name=name[:80], about=about[:1500], hours=hours[:80]))
    except (HTTPException, ValidationError) as exc:
        detail = exc.detail if isinstance(exc, HTTPException) else "Проверьте поля"
        return RedirectResponse(f"/profile?serr={quote(str(detail))}#shop", status_code=303)
    return RedirectResponse("/profile?sdone=1#shop", status_code=303)


@router.get("/profile/shop/stats.csv")
def profile_shop_csv(request: Request):
    from ..modules import shops

    user = _need_user(request, "/profile")
    if isinstance(user, RedirectResponse):
        return user
    try:
        body = shops.stats_csv(user)
    except HTTPException as exc:
        return RedirectResponse(f"/profile?serr={quote(str(exc.detail))}#shop", status_code=303)
    return Response("\ufeff" + body, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="sauda-stats.csv"'})


@router.post("/listing/{listing_id}/deal")
def listing_deal(request: Request, listing_id: str):
    user = _need_user(request, f"/listing/{listing_id}")
    if isinstance(user, RedirectResponse):
        return user
    try:
        rep.confirm_purchase(listing_id, user)
    except HTTPException as exc:
        return RedirectResponse(f"/listing/{listing_id}?err={quote(str(exc.detail))}", status_code=303)
    return RedirectResponse(f"/listing/{listing_id}?done=deal#review", status_code=303)


@router.post("/listing/{listing_id}/review")
def listing_review(request: Request, listing_id: str, rating: int = Form(...), text: str = Form("")):
    user = _need_user(request, f"/listing/{listing_id}")
    if isinstance(user, RedirectResponse):
        return user
    try:
        rep.write_review(listing_id, user, rep.ReviewIn(rating=rating, text=text[:1000]))
    except (HTTPException, ValidationError) as exc:
        detail = exc.detail if isinstance(exc, HTTPException) else "Оценка от 1 до 5"
        return RedirectResponse(f"/listing/{listing_id}?err={quote(str(detail))}", status_code=303)
    return RedirectResponse(f"/listing/{listing_id}?done=review", status_code=303)


@router.post("/reviews/{review_id}/reply")
def review_reply(request: Request, review_id: int, text: str = Form("")):
    user = _need_user(request, "/profile")
    if isinstance(user, RedirectResponse):
        return user
    try:
        rep.reply(review_id, user, rep.ReplyIn(text=text[:1000]))
    except (HTTPException, ValidationError):
        return RedirectResponse(f"/user/{user.id}?err={quote('Ответ не сохранён')}", status_code=303)
    return RedirectResponse(f"/user/{user.id}#reviews", status_code=303)


# ---------- search tasks ----------

def _task_params(q: str, category: str, quantity: str, budget: str, city: str, keywords: str):
    from ..core.models import SearchTaskParams

    params = bot.parse_request(q) if q.strip() else SearchTaskParams(text="")
    params.category = category or None
    params.quantity = max(1, min(int(quantity or 1), 10000)) if (quantity or "1").isdigit() else 1
    digits = "".join(ch for ch in budget if ch.isdigit())
    params.budget_max = Decimal(digits) if digits else None
    params.city = city if city in repo.CITIES else None
    params.keywords = [w for w in keywords.lower().replace(",", " ").split() if len(w) > 1][:8]
    return params


@router.post("/tasks")
def task_create(request: Request, q: str = Form(""), category: str = Form(""), quantity: str = Form("1"),
                budget: str = Form(""), city: str = Form(""), keywords: str = Form("")):
    user = _need_user(request, f"/bot?q={quote(q)}")
    if isinstance(user, RedirectResponse):
        return user
    try:
        task = tk.create(user, tk.TaskIn(params=_task_params(q, category, quantity, budget, city, keywords)))
    except HTTPException as exc:
        return RedirectResponse(f"/tasks?err={quote(str(exc.detail))}", status_code=303)
    return RedirectResponse(f"/tasks/{task.id}", status_code=303)


@router.get("/tasks", response_class=HTMLResponse)
def tasks_page(request: Request):
    user = _need_user(request, "/tasks")
    if isinstance(user, RedirectResponse):
        return user
    return render(request, "tasks.html", tasks=tk.list_tasks(user), limit=tk.DAILY_LIMIT,
                  hidden=[x for x in (repo.listing_by_id(i) for i in tk.hidden_ids(user.id)) if x])


@router.get("/tasks/{task_id}", response_class=HTMLResponse)
def task_page(request: Request, task_id: int):
    user = _need_user(request, f"/tasks/{task_id}")
    if isinstance(user, RedirectResponse):
        return user
    task = tk.get(user, task_id)
    return render(request, "task.html", task=task, results=tk.results(user, task_id), labels=tk.LABELS,
                  cities=repo.CITIES, categories=repo.categories())


@router.post("/tasks/{task_id}")
def task_action(request: Request, task_id: int, action: str = Form(""), q: str = Form(""), category: str = Form(""),
                quantity: str = Form("1"), budget: str = Form(""), city: str = Form(""), keywords: str = Form("")):
    user = _need_user(request, f"/tasks/{task_id}")
    if isinstance(user, RedirectResponse):
        return user
    if action == "delete":
        tk.remove(user, task_id)
        return RedirectResponse("/tasks", status_code=303)
    if action in ("pause", "resume"):
        tk.update(user, task_id, tk.TaskPatch(active=action == "resume"))
    elif action == "edit":
        params = _task_params(q, category, quantity, budget, city, keywords)
        params.text = q
        tk.update(user, task_id, tk.TaskPatch(params=params))
    return RedirectResponse(f"/tasks/{task_id}", status_code=303)


@router.post("/hidden/{listing_id}")
def hide_listing(request: Request, listing_id: str, back: str = Form("/tasks"), hidden: str = Form("1")):
    user = _need_user(request, "/tasks")
    if isinstance(user, RedirectResponse):
        return user
    tk.set_hidden(user, listing_id, hidden == "1")
    return RedirectResponse(_safe(back), status_code=303)


@router.get("/compare", response_class=HTMLResponse)
def compare_page(request: Request, ids: str = ""):
    try:
        data = cmp.compare(ids.split(","), user_of(request))
    except HTTPException as exc:
        return render(request, "compare.html", data=None, error=exc.detail)
    return render(request, "compare.html", data=data, error="")


# ---------- SEO and app links ----------

PRIVATE_PATHS = ["/offline", "/history", "/for-you/", "/profile", "/chats", "/notifications", "/favorites", "/access", "/tasks", "/pay/", "/admin",
                 "/moderation", "/login", "/post", "/compare", "/lang/", "/api/"]


@router.get("/robots.txt", response_class=PlainTextResponse)
def robots():
    lines = ["User-agent: *", *[f"Disallow: {p}" for p in PRIVATE_PATHS],
             f"Sitemap: {settings.public_url.rstrip('/')}/sitemap.xml"]
    return "\n".join(lines) + "\n"


@router.get("/sitemap.xml")
def sitemap():
    """Home, categories, category × city pages that have listings, and every active listing."""
    from xml.sax.saxutils import escape

    base = settings.public_url.rstrip("/")
    items = search_listings(direction=None)
    urls = [(f"{base}/", None), (f"{base}/catalog", None), (f"{base}/bot", None), (f"{base}/help", None)]
    pairs = sorted({(x.category, x.city) for x in items})
    # an empty category page is thin content for a search engine (and is noindex): only categories with listings
    filled = {c.slug for x in items for c in repo.category_path(x.category)}
    urls += [(f"{base}/catalog?category={c.slug}", None) for c in repo.categories() if c.slug in filled]
    urls += [(f"{base}/catalog?category={cat}&city={quote(city)}", None) for cat, city in pairs]
    active = [x for x in items if x.status.value == "active"]
    urls += [(f"{base}/listing/{x.id}", x.created_at.date().isoformat()) for x in active]
    # shop pages of business sellers with something on sale
    urls += [(f"{base}/user/{o}", None) for o in sorted({x.owner_id for x in active if x.seller_type.value == "business"})]
    urls += [(f"{u}{'&' if '?' in u else '?'}hl=kk", d) for u, d in list(urls)]  # the Kazakh version of each page
    body = "".join(f"<url><loc>{escape(u)}</loc>{f'<lastmod>{d}</lastmod>' if d else ''}</url>" for u, d in urls)
    xml = f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{body}</urlset>'
    return Response(xml, media_type="application/xml")


@router.get("/.well-known/assetlinks.json")
def assetlinks():
    """Android App Links: lets the app open sauda links. Needs the release signing fingerprint in settings."""
    prints = [p.strip() for p in settings.android_sha256.split(",") if p.strip()]
    if not prints:
        raise HTTPException(404)
    return JSONResponse([{"relation": ["delegate_permission/common.handle_all_urls"],
                          "target": {"namespace": "android_app", "package_name": settings.android_package,
                                     "sha256_cert_fingerprints": prints}}])


@router.get("/.well-known/apple-app-site-association")
def apple_app_site_association():
    if not settings.ios_app_id:
        raise HTTPException(404)
    return JSONResponse({"applinks": {"details": [{"appIDs": [settings.ios_app_id],
                                                   "components": [{"/": "/listing/*"}, {"/": "/user/*"},
                                                                  {"/": "/chats/*"}]}]}})


# ---------- pilot feedback ----------

@router.get("/feedback", response_class=HTMLResponse)
def feedback_page(request: Request, sent: int = 0, err: str = ""):
    page = (request.headers.get("referer") or "")[:200]
    return render(request, "feedback.html", sent=sent, err=err[:200], page=page)


@router.post("/feedback")
def feedback_submit(request: Request, kind: str = Form("other"), text: str = Form(""), page: str = Form("")):
    from ..modules import feedback as fb

    user = user_of(request)
    from ..core.ratelimit import client_ip

    client = user.id if user else client_ip(request)
    try:
        body = fb.FeedbackIn(kind=kind if kind in fb.KINDS else "other", text=text[:2000], page=page[:200])
        fb.send(body, user.id if user else None, client[:40])
    except HTTPException as exc:
        return RedirectResponse(f"/feedback?err={quote(str(exc.detail))}", status_code=303)
    except ValueError:
        return RedirectResponse(f"/feedback?err={quote(i18n.gettext('Сообщение слишком короткое'))}", status_code=303)
    return RedirectResponse("/feedback?sent=1", status_code=303)


# ---------- installable web app (PWA) ----------

@router.get("/favicon.ico", include_in_schema=False)
def favicon():
    """Pages have their own icon link; this answers browsers that ask for the default address (text pages, downloads)."""
    return FileResponse(Path(__file__).resolve().parent.parent / "static" / "icons" / "icon-192.png", media_type="image/png",
                        headers={"Cache-Control": "public, max-age=604800"})


@router.get("/manifest.webmanifest")
def manifest(request: Request):
    lang = i18n.pick(request.cookies.get(i18n.COOKIE), request.headers.get("accept-language"))
    i18n.set_lang(lang)
    data = {
        "name": f"{settings.app_name}: " + i18n.gettext("покупка, продажа и обмен"),
        "short_name": settings.app_name,
        "description": i18n.gettext("Маркетплейс объявлений с умным поиском: продавайте, покупайте и меняйте товары по всему Казахстану."),
        "lang": lang, "start_url": "/?source=pwa", "scope": "/", "display": "standalone",
        "background_color": "#0b1530", "theme_color": "#0b1530",
        "icons": [
            {"src": "/static/icons/icon-192.png", "sizes": "192x192", "type": "image/png"},
            {"src": "/static/icons/icon-512.png", "sizes": "512x512", "type": "image/png"},
            {"src": "/static/icons/maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
        "shortcuts": [
            {"name": i18n.gettext("Умный поиск"), "url": "/bot"},
            {"name": i18n.gettext("Подать объявление"), "url": "/post"},
            {"name": i18n.gettext("Каталог"), "url": "/catalog"},
        ],
    }
    return JSONResponse(data, media_type="application/manifest+json")


@router.get("/sw.js")
def service_worker():
    """Served from the root so it controls the whole site; never cached by the browser itself."""
    import json
    import re
    from pathlib import Path

    app_dir = Path(__file__).parents[1]
    base = (app_dir / "templates" / "base.html").read_text(encoding="utf-8")
    assets = sorted(set(re.findall(r'/static/(?:css|js)/[\w.-]+\?v=\w+', base)))
    body = (app_dir / "static" / "sw.js").read_text(encoding="utf-8").replace("/*ASSETS*/", json.dumps(assets)[1:-1])
    return Response(body, media_type="text/javascript", headers={"Cache-Control": "no-cache"})


@router.get("/offline", response_class=HTMLResponse)
def offline(request: Request):
    return render(request, "offline.html")

