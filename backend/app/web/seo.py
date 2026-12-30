"""Structured data (JSON-LD), titles and descriptions for search engines."""
from __future__ import annotations

from ..core import i18n, repo
from ..core.config import settings
from .ui import money, templates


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
