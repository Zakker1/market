"""Structured data (JSON-LD), titles and descriptions for search engines."""
from __future__ import annotations

from ..core import i18n, places, repo
from ..core.config import settings
from .ui import money, price_unit, templates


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


def _name(c, lang: str) -> str:
    return c.name_kk if lang == "kk" and c.name_kk else c.name


def _crumbs(items: list[tuple[str, str]]) -> dict:
    base = settings.public_url.rstrip("/") + ("/kk" if i18n.current() == "kk" else "")
    return {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "name": n, "item": base + u} for i, (n, u) in enumerate(items)]}


def breadcrumbs_jsonld(x) -> dict:
    """BreadcrumbList: site > section > category > category in the city > listing, shown by search engines."""
    lang = i18n.current()
    items = [(settings.app_name, "/")]
    tree = repo.category_path(x.category)
    items += [(_name(c, lang), places.path(c.slug)) for c in tree]
    if tree and x.city in places.CITIES:
        items.append((f"{_name(tree[-1], lang)} {places.where(x.city, lang)}", places.path(x.category, x.city)))
    return _crumbs([*items, (x.title, f"/listing/{x.id}")])


def listing_title(x) -> str:
    """«iPhone 13: купить за 210 000 ₸ в Алматы»: the price and the place are what people compare in a search."""
    lang, place = i18n.current(), places.where(x.city, i18n.current()) if x.city in places.CITIES else x.city
    if x.direction.value != "sale" or x.price <= 0:
        return f"{x.title} {place}"
    unit = price_unit(x)
    price = money(x.price) + (f" {unit}" if unit else "")
    section = repo.category_path(x.category)[:1]
    if unit or (section and section[0].slug == "services"):
        return f"{x.title}: {price}, {place}"
    return f"{x.title}: {place} {price} сатып алу" if lang == "kk" else f"{x.title}: купить за {price} {place}"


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


# What a person can do in a category, added to its name in the title: (Russian, Kazakh)
GOODS = ("купить новые и б/у, цены", "жаңа және қолданылған, бағалары")
OFFER = {
    "": ("купить, продать, обменять", "сатып алу, сату, айырбастау"),
    "cars": ("купить новые и с пробегом, цены", "жаңа және жүріп өткен, бағалары"),
    "realty": ("купить и снять, цены", "сатып алу және жалға алу, бағалары"),
    "services": ("цены мастеров и компаний", "шеберлер мен компаниялардың бағалары"),
    "free": ("бесплатно, даром", "тегін"),
    "pet-goods": GOODS,
    "pets": ("купить, цены", "сатып алу, бағалары"),
    "ready-business": ("купить, цены", "сатып алу, бағалары"),
    "tickets": ("купить, цены", "сатып алу, бағалары"),
}


def catalog_head(current, city: str, facet, lang: str) -> str:
    """Heading of a catalog page as people search for it: «Смартфоны Apple в Алматы», «Toyota Camry в Астане»."""
    where = places.where(city, lang)
    if facet and facet.model:
        name = facet.model if facet.model.casefold().startswith(facet.make.casefold()) else f"{facet.make} {facet.model}"
    elif current:
        name = _name(current, lang) + (f" {facet.make}" if facet else "")
    else:
        name = "Хабарландырулар" if lang == "kk" else "Объявления"
    return f"{name} {where}"


def catalog_seo(current, city: str, items: list, lang: str, facet=None, page: int = 1) -> tuple[str, str, str, list[dict]]:
    """Heading, title, description and structured data of a catalog page, from what is really on it."""
    base = settings.public_url.rstrip("/")
    head = catalog_head(current, city, facet, lang)
    tree = repo.category_path(current.slug) if current else []
    offer = next((OFFER[c.slug] for c in reversed(tree) if c.slug in OFFER), GOODS) if tree else OFFER[""]
    title = f"{head}: {offer[lang == 'kk']}"
    if page > 1:
        title += f", {page}-бет" if lang == "kk" else f", страница {page}"
    desc = f"{head}: {len(items)} {ads_word(len(items), lang)}."
    # a price «from» means something only among like things: not for a rent next to a sale, nor for all categories
    prices = [x.price for x in items if x.price > 0 and x.direction.value == "sale"]
    if prices and tree and tree[0].slug not in ("realty", "services"):
        desc += f" Бағалар {money(min(prices))} бастап." if lang == "kk" else f" Цены от {money(min(prices))}."
    desc += " " + i18n.gettext("Свежие сверху, без платного поднятия. История цены у каждого объявления.")
    crumbs = [(settings.app_name, "/"), (i18n.gettext("Каталог"), "/catalog")]
    crumbs += [(_name(c, lang), places.path(c.slug, city)) for c in tree]
    if facet:
        crumbs += [(n, places.path(current.slug, city, *facet.parts()[:i + 1])) for i, n in enumerate(facet.parts())]
    data = [_crumbs(crumbs)]
    if items:
        data.append({"@context": "https://schema.org", "@type": "ItemList", "numberOfItems": len(items),
                     "itemListElement": [{"@type": "ListItem", "position": i + 1, "url": f"{base}/listing/{x.id}",
                                          "name": x.title} for i, x in enumerate(items[:24])]})
    return head, title, desc[:300], data


templates.env.globals["listing_title"] = listing_title
templates.env.globals["where"] = lambda city: places.where(city, i18n.current()) if city in places.CITIES else city
templates.env.globals["listing_jsonld"] = listing_jsonld
