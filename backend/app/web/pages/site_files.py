"""Files that crawlers, app stores and the installable app (PWA) ask for."""
from __future__ import annotations

from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, Response

from ...core import i18n, repo
from ...core.config import settings
from ...modules.search import search_listings
from ..ui import render

router = APIRouter(include_in_schema=False)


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



@router.get("/favicon.ico", include_in_schema=False)
def favicon():
    """Pages have their own icon link; this answers browsers that ask for the default address (text pages, downloads)."""
    return FileResponse(Path(__file__).resolve().parents[2] / "static" / "icons" / "icon-192.png", media_type="image/png",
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

    app_dir = Path(__file__).parents[2]
    base = (app_dir / "templates" / "base.html").read_text(encoding="utf-8")
    assets = sorted(set(re.findall(r'/static/(?:css|js)/[\w.-]+\?v=\w+', base)))
    body = (app_dir / "static" / "sw.js").read_text(encoding="utf-8").replace("/*ASSETS*/", json.dumps(assets)[1:-1])
    return Response(body, media_type="text/javascript", headers={"Cache-Control": "no-cache"})


@router.get("/offline", response_class=HTMLResponse)
def offline(request: Request):
    return render(request, "offline.html")
