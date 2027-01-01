"""Files that crawlers, app stores and the installable app (PWA) ask for."""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, Response

from ...core import i18n, repo
from ...core.config import settings
from ...modules.search import search_briefs
from .. import assets, landing
from ..ui import render

router = APIRouter(include_in_schema=False)


PRIVATE_PATHS = ["/offline", "/history", "/for-you/", "/profile", "/chats", "/notifications", "/favorites", "/access", "/tasks", "/pay/", "/admin",
                 "/moderation", "/login", "/post", "/compare", "/lang/", "/api/"]


@router.get("/robots.txt", response_class=PlainTextResponse)
def robots():
    lines = ["User-agent: *", *[f"Disallow: {lang}{p}" for p in PRIVATE_PATHS for lang in ("", "/kk")],
             f"Sitemap: {settings.public_url.rstrip('/')}/sitemap.xml"]
    return "\n".join(lines) + "\n"


MAP_PART = 20000  # listings in one sitemap file; with the Kazakh version 40 000 addresses, the limit is 50 000


def _xml(tag: str, item: str, rows: list[tuple[str, str]]) -> Response:
    from xml.sax.saxutils import escape

    body = "".join(f"<{item}><loc>{escape(u)}</loc>{f'<lastmod>{d}</lastmod>' if d else ''}</{item}>" for u, d in rows)
    return Response(f'<?xml version="1.0" encoding="UTF-8"?><{tag} xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                    f"{body}</{tag}>", media_type="application/xml")


def _both(rows: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Every address in Russian and in Kazakh."""
    base = settings.public_url.rstrip("/")
    return [(f"{base}{lang}{u}", d) for lang in ("", "/kk") for u, d in rows]


@router.get("/sitemap.xml")
def sitemap():
    """The list of sitemap files: pages of the site, then listings in parts."""
    base = settings.public_url.rstrip("/")
    parts = max(1, -(-repo.count_public() // MAP_PART))
    return _xml("sitemapindex", "sitemap", [(f"{base}/sitemap-pages.xml", ""),
                                            *((f"{base}/sitemap-listings-{n}.xml", "") for n in range(1, parts + 1))])


@router.get("/sitemap-pages.xml")
def sitemap_pages():
    """Home, catalog pages that have listings (category, city, make, model) and shops with something on sale."""
    rows = [(u, "") for u in ("/", "/catalog", "/bot", "/help")]
    rows += [(u, d.date().isoformat() if d else "") for u, d in landing.all_pages()]
    shops = {x.owner_id for x in search_briefs(direction=None)
             if x.status.value == "active" and x.seller_type.value == "business" and x.owner_id}
    return _xml("urlset", "url", _both(rows + [(f"/user/{o}", "") for o in sorted(shops)]))


@router.get("/sitemap-listings-{part}.xml")
def sitemap_listings(part: int):
    rows = repo.public_dates(MAP_PART * (part - 1), MAP_PART) if part > 0 else []
    if not rows and part != 1:
        raise HTTPException(404)
    return _xml("urlset", "url", _both([(f"/listing/{i}", d.date().isoformat()) for i, d in rows]))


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
    lang = i18n.of_request(request)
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
    return Response(assets.service_worker(), media_type="text/javascript", headers={"Cache-Control": "no-cache"})


@router.get("/offline", response_class=HTMLResponse)
def offline(request: Request):
    return render(request, "offline.html")
