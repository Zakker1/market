"""Application entry point: one modular monolith serving the API and the web pages.

Run from the backend folder:  .venv\\Scripts\\uvicorn app.main:app --reload
"""
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from .core import errors, i18n, media, observability, places, prodcheck, repo
from .core.config import settings
from .modules import (
    account,
    admin,
    auth,
    bot,
    catalog,
    chat,
    client_errors,
    compare,
    disputes,
    favorites,
    feed,
    feedback,
    identity,
    listings,
    moderation,
    notifications,
    orders,
    payments,
    profile,
    reputation,
    search,
    shops,
    tasks,
    trust,
)
from .web import assets, langprefix, routes, ui


@asynccontextmanager
async def lifespan(_: FastAPI):
    prodcheck.check()  # a production server with development settings stops here, before it opens to people
    # Tables are created by Alembic in production; create_all keeps a fresh dev checkout working.
    repo.init_db(with_demo=settings.seed_demo_data)
    if settings.media_backend == "s3":
        media.storage.ensure_bucket()
    runner = asyncio.create_task(tasks.loop()) if settings.tasks_interval_sec > 0 else None
    bot_loop = None
    if settings.telegram_bot_token and settings.telegram_polling:
        from .core import telegram_bot

        bot_loop = asyncio.create_task(telegram_bot.loop())
    yield
    for t in (runner, bot_loop):
        if t:
            t.cancel()


API_TAGS = [
    {"name": "auth", "description": "Вход по SMS-коду: start, verify, logout. Токен передаётся в `Authorization: Bearer`."},
    {"name": "profile", "description": "Свой профиль, город, тип продавца, настройки приватности."},
    {"name": "reputation", "description": "Публичный профиль продавца, уровень, подтверждённые сделки, отзывы, статистика."},
    {"name": "catalog", "description": "Категории, их характеристики и справочники городов."},
    {"name": "listings", "description": "Объявления: черновик, публикация, правка, копия, статусы, резерв, цена, фото, история."},
    {"name": "search", "description": "Поиск по каталогу: текст, фильтры, сортировка, постраничная выдача."},
    {"name": "compare", "description": "Сравнение до пяти объявлений без додумывания характеристик."},
    {"name": "bot", "description": "Умный поиск: разбор запроса и совпадения (полное, частичное, совокупное, неопределённое)."},
    {"name": "tasks", "description": "Поисковые задания: создание (20 в сутки), правка, пауза, результаты, скрытие объявлений."},
    {"name": "favorites", "description": "Избранное и слежение за ценой."},
    {"name": "chat", "description": "Диалоги по объявлениям, сообщения, блокировка собеседника."},
    {"name": "notifications", "description": "Центр уведомлений, настройки каналов, устройства для push."},
    {"name": "payments", "description": "Тарифы, платежи с ключом идемпотентности, история, webhook провайдера с подписью."},
    {"name": "moderation", "description": "Жалобы, очередь модерации, решения, апелляции."},
    {"name": "admin", "description": "Пользователи, роли, категории, журнал действий. Только для сотрудников."},
    {"name": "feedback", "description": "Отзывы пилотных пользователей: идея, ошибка, жалоба. Чтение для сотрудников."},
    {"name": "system", "description": "Служебные проверки: health (жив), health/ready (БД доступна)."},
]

errors.init()  # before the app is built, so the FastAPI integration wraps it

# Swagger UI, ReDoc and the schema are a map of every endpoint: open in development only. The contract for
# clients lives in docs/api/openapi.json (scripts/export_openapi.py builds it without a running server).
_DEV = settings.environment == "development"
app = FastAPI(title=f"{settings.app_name} API", version="1.0.0", lifespan=lifespan, openapi_tags=API_TAGS,
              docs_url="/docs" if _DEV else None, redoc_url="/redoc" if _DEV else None,
              openapi_url="/openapi.json" if _DEV else None,
              description="Внутренний API маркетплейса (версия в пути: /api/v1). Правила ошибок, пагинации и "
                          "идемпотентности описаны в docs/api/README.md.")

if settings.environment == "development":
    # The Flutter app in a browser (flutter run -d chrome) runs on a random localhost port.
    app.add_middleware(CORSMiddleware, allow_origin_regex=r"http://(localhost|127\.0\.0\.1)(:\d+)?",
                       allow_methods=["*"], allow_headers=["*"])

# Compress pages, API and static files (three.js 650 KB -> 165 KB); a proxy in front may do it instead.
app.add_middleware(GZipMiddleware, minimum_size=1000)

for module in (auth, profile, catalog, listings, search, bot, moderation, admin, chat, notifications, favorites, payments,
               reputation, tasks, compare, feedback, account, trust, shops, identity, feed, orders, client_errors,
               disputes):
    app.include_router(module.router, prefix=settings.api_prefix)

app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
if settings.media_backend == "local":
    Path(settings.media_dir).mkdir(parents=True, exist_ok=True)
    app.mount("/media", StaticFiles(directory=settings.media_dir), name="media")
app.include_router(routes.router)


SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    # geolocation: «Ближе ко мне»; microphone: voice search and calls in the chat. Only our own pages.
    "Permissions-Policy": "geolocation=(self), camera=(), microphone=(self)",
}
# Templates use inline style="--h: ..." for card colours, hence 'unsafe-inline' for styles only; scripts stay 'self'.
# Fonts are served from /static/fonts, so no third-party origin is allowed anywhere.
# connect-src blob: lets the 3D loader decode the textures packed inside our own .glb files (it fetches a blob: URL).
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
       "font-src 'self'; img-src 'self' data: blob: {media} {tiles}; media-src 'self' blob: {media}; "
       "connect-src 'self' blob:; frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'")


def map_tiles_origin() -> str:
    from urllib.parse import urlsplit

    if settings.map_pmtiles_url:
        return ""  # our own file on our own address: no outside origin on the page
    u = urlsplit(settings.map_tiles_url)
    host = u.netloc.replace("{s}.", "*.")  # tile servers with a, b, c subdomains
    return f"{u.scheme}://{host}" if u.scheme in ("https", "http") and host and "{" not in host else ""


app.middleware("http")(observability.middleware)


@app.middleware("http")
async def remember_caller(request: Request, call_next):
    """The caller's address and browser for the journal (core/reqctx.py). Behind Caddy uvicorn runs with
    --proxy-headers, so request.client is the visitor, not the proxy. The language is set here too, before the page
    is put together: filter options are translated while the route runs, earlier than the template."""
    from .core import reqctx

    i18n.set_lang(i18n.of_request(request))

    reqctx.set_request(request.client.host if request.client else "", request.headers.get("user-agent", ""))
    return await call_next(request)


UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


@app.middleware("http")
async def same_origin_forms(request: Request, call_next):
    """CSRF defence in depth on top of SameSite=Lax: a state-changing request that carries the session cookie
    must come from our own pages. Browsers send Origin with every such request; API clients use a Bearer token
    and no cookie, so they are not affected."""
    if request.method in UNSAFE_METHODS and request.cookies.get("sauda_session"):
        origin = request.headers.get("origin")
        own = f"{request.url.scheme}://{request.headers.get('host', '')}"
        allowed = {own, settings.public_url.rstrip("/")}
        if origin and origin != "null" and origin not in allowed:
            return JSONResponse({"detail": "Запрос с чужого сайта отклонён"}, status_code=403)
    return await call_next(request)


# Faster page changes in browsers that support Speculation Rules (others ignore the header): the next page is
# fetched ahead of the click. Pages whose GET only reads are fetched on hover; a listing (its view is counted)
# and a search (it is logged) only when the press has already begun, so nothing is counted that was not opened.
# Chats, notifications, profile and the language switch (?hl=) are never fetched ahead.
SPECULATION_RULES = {"prefetch": [
    {"where": {"and": [{"href_matches": ["/", "/catalog", "/bot", "/help", "/login", "/post"]},
                       {"not": {"href_matches": "/*\\?*=*"}},
                       {"not": {"selector_matches": "[download], [target=_blank]"}}]},
     "eagerness": "moderate"},
    {"where": {"and": [{"href_matches": ["/listing/*", "/catalog\\?*=*", *[f"/{p}" for p in places.SLUGS], *[f"/{p}/*" for p in places.SLUGS]]},
                       {"not": {"href_matches": "/*\\?*hl=*"}},
                       {"not": {"selector_matches": "[download], [target=_blank]"}}]},
     "eagerness": "conservative"},
]}


@app.get("/speculation-rules.json", include_in_schema=False)
def speculation_rules():
    return JSONResponse(SPECULATION_RULES, media_type="application/speculationrules+json",
                        headers={"Cache-Control": "public, max-age=86400"})


def _cache_policy(path: str, query: str) -> str:
    """Browser cache for files. Fonts, vendor libraries, uploaded photos (unique names) and files asked for with the
    version of their current content (web/assets.py) never change under the same address, so the browser keeps them a
    year; anything else, a number typed by hand included, is rechecked after an hour."""
    current = path.startswith("/static/") and query == f"v={assets.version(path)}"
    if current or path.startswith(("/static/fonts/", "/static/vendor/", "/media/")):
        return "public, max-age=31536000, immutable"
    return "public, max-age=3600"


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    for key, value in SECURITY_HEADERS.items():
        response.headers.setdefault(key, value)
    path = request.url.path
    if response.status_code == 200 and path.startswith(("/static/", "/media/")):
        response.headers.setdefault("Cache-Control", _cache_policy(path, request.url.query))
    if response.headers.get("content-type", "").startswith("text/html"):
        response.headers.setdefault("Speculation-Rules", '"/speculation-rules.json"')
    if not request.url.path.startswith(("/docs", "/redoc")):  # Swagger UI loads its scripts from a CDN
        media = (settings.s3_public_url or settings.s3_endpoint) if settings.media_backend == "s3" else ""
        tiles = map_tiles_origin() if path == "/map" else ""  # map tiles (settings.map_tiles_url), only there
        response.headers.setdefault("Content-Security-Policy",
                                    CSP.format(media=media, tiles=tiles).replace("   ", " ").replace("  ", " "))
    if settings.environment != "development":
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response


app.add_middleware(langprefix.LangPrefix)  # the last one added is the first to see a request


@app.get(f"{settings.api_prefix}/health", tags=["system"])
def health():
    return {"status": "ok", "environment": settings.environment}


@app.get(f"{settings.api_prefix}/health/ready", tags=["system"])
def ready():
    """Readiness for the balancer: the database answers. 503 takes the instance out of rotation."""
    from sqlalchemy import text

    from .core.db import engine

    try:
        with engine.connect() as c:
            c.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001 - any failure means not ready
        return JSONResponse({"status": "db_unavailable"}, status_code=503)
    return {"status": "ready"}


@app.get("/metrics", include_in_schema=False)
def metrics(authorization: str = Header(default="")):
    """Prometheus metrics. Outside development a token is required (SAUDA_METRICS_TOKEN)."""
    if settings.metrics_token:
        if authorization != f"Bearer {settings.metrics_token}":
            raise HTTPException(401)
    elif settings.environment != "development":
        raise HTTPException(404)
    return PlainTextResponse(observability.render(), media_type="text/plain; version=0.0.4")


@app.exception_handler(StarletteHTTPException)
async def say_in_their_language(request: Request, exc: StarletteHTTPException):
    """Errors for the app and for page scripts: the reason in the reader's language."""
    if isinstance(exc.detail, str):
        exc.detail = i18n.message(exc.detail)
    return await http_exception_handler(request, exc)


@app.exception_handler(404)
async def not_found(request: Request, exc):
    if request.url.path.startswith(settings.api_prefix):
        return await say_in_their_language(request, exc)
    response = ui.render(request, "404.html")
    response.status_code = 404
    return response
