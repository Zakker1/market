"""Server-rendered web pages. They call the same module functions as the API."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError

from ..core import store
from ..core.config import settings
from ..core.models import Account, Condition, Direction, MatchType
from ..modules import auth, bot
from ..modules.listings import ListingIn, create_listing
from ..modules.search import SORTS, search_listings

router = APIRouter(include_in_schema=False)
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
        return "Бесплатно"
    return f"{value:,.0f}".replace(",", " ") + " ₸"


def ago(dt: datetime) -> str:
    minutes = int((datetime.now(timezone.utc) - dt).total_seconds() // 60)
    if minutes < 60:
        return f"{max(minutes, 1)} мин назад"
    if minutes < 60 * 24:
        return f"{minutes // 60} ч назад"
    return f"{minutes // (60 * 24)} дн назад"


templates.env.filters["money"] = money
templates.env.filters["ago"] = ago
templates.env.globals.update(
    app_name=settings.app_name,
    categories=store.CATEGORIES,
    top_categories=[c for c in store.CATEGORIES if c.slug not in ("electronics", "other")],
    cities=store.CITIES,
    directions=DIRECTIONS,
    match_labels=MATCH_LABELS,
    category_by_slug=store.category_by_slug,
)


def user_of(request: Request) -> Account | None:
    account_id = store.SESSIONS.get(request.cookies.get(COOKIE, ""))
    return store.ACCOUNTS.get(account_id) if account_id else None


def render(request: Request, name: str, **ctx) -> HTMLResponse:
    return templates.TemplateResponse(request, name, {"user": user_of(request), **ctx})


def _dec(raw: str | None) -> Decimal | None:
    try:
        return Decimal(raw.replace(" ", "")) if raw else None
    except InvalidOperation:
        return None


@router.get("/", response_class=HTMLResponse)
def home(request: Request):
    fresh = search_listings(direction=Direction.sale)[:8]
    requests_ = search_listings(direction=Direction.buy)[:3]
    stats = {
        "listings": len(store.LISTINGS),
        "cities": len(store.CITIES),
        "categories": len(store.CATEGORIES),
    }
    return render(request, "home.html", fresh=fresh, requests=requests_, stats=stats)


@router.get("/catalog", response_class=HTMLResponse)
def catalog(request: Request, q: str = "", direction: str = "", category: str = "", city: str = "",
            price_min: str = "", price_max: str = "", condition: str = "", sort: str = "new"):
    d = Direction(direction) if direction in Direction._value2member_map_ else None
    c = Condition(condition) if condition in Condition._value2member_map_ else None
    items = search_listings(q or None, d, category or None, city or None, _dec(price_min), _dec(price_max),
                            c, sort if sort in SORTS else "new")
    filters = dict(q=q, direction=direction, category=category, city=city, price_min=price_min,
                   price_max=price_max, condition=condition, sort=sort)
    return render(request, "catalog.html", items=items, filters=filters, sorts=SORTS,
                  current_category=store.category_by_slug(category))


@router.get("/listing/{listing_id}", response_class=HTMLResponse)
def listing_page(request: Request, listing_id: str):
    listing = store.listing_by_id(listing_id)
    if not listing:
        raise HTTPException(404)
    similar = [x for x in search_listings(category=listing.category) if x.id != listing.id][:4]
    return render(request, "listing.html", listing=listing, similar=similar,
                  category=store.category_by_slug(listing.category))


@router.get("/post", response_class=HTMLResponse)
def post_form(request: Request):
    if not user_of(request):
        return RedirectResponse("/login?next=/post", status_code=303)
    return render(request, "post.html", errors=[], form={})


@router.post("/post", response_class=HTMLResponse)
async def post_submit(request: Request):
    user = user_of(request)
    if not user:
        return RedirectResponse("/login?next=/post", status_code=303)
    form = dict(await request.form())
    try:
        data = ListingIn(
            direction=form.get("direction", "sale"), title=form.get("title", ""),
            description=form.get("description", ""), category=form.get("category", ""),
            price=_dec(form.get("price")) or 0, quantity=int(form.get("quantity") or 1),
            condition=form.get("condition", "used"), city=form.get("city", ""),
            exchange_for=form.get("exchange_for") or None,
        )
        listing = create_listing(data, user.name or "Пользователь", user.id)
    except (ValidationError, ValueError) as exc:
        return render(request, "post.html", errors=[str(exc).splitlines()[0]], form=form)
    except HTTPException as exc:
        return render(request, "post.html", errors=[exc.detail], form=form)
    return RedirectResponse(f"/listing/{listing.id}?new=1", status_code=303)


@router.get("/bot", response_class=HTMLResponse)
def bot_page(request: Request, q: str = ""):
    params = bot.parse_request(q) if q.strip() else None
    matches = bot.find_matches(params) if params else []
    examples = [
        "Куплю 15 ноутбуков Lenovo ThinkPad до 2,7 млн в Алматы",
        "Ищу iPhone 15 Pro до 470 000",
        "PlayStation 5 сатып аламын 270 000 дейін",
    ]
    return render(request, "bot.html", q=q, params=params, matches=matches, examples=examples)


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request, next: str = "/profile"):
    return render(request, "login.html", step="phone", phone="", error="", next=_safe(next))


def _safe(path: str) -> str:
    return path if path.startswith("/") and not path.startswith("//") else "/profile"


@router.post("/login", response_class=HTMLResponse)
def login_submit(request: Request, phone: str = Form(""), code: str = Form(""), next: str = Form("/profile")):
    nxt = _safe(next)
    try:
        if not code:
            body = auth.StartIn(phone=phone)
            auth.start(body)
            return render(request, "login.html", step="code", phone=body.phone, error="", next=nxt,
                          dev_code=settings.dev_sms_code if settings.environment == "development" else "")
        result = auth.verify(auth.VerifyIn(phone=phone, code=code))
    except ValidationError:
        return render(request, "login.html", step="phone", phone=phone, next=nxt,
                      error="Введите номер в формате +7 7XX XXX XX XX")
    except HTTPException as exc:
        return render(request, "login.html", step="code", phone=phone, next=nxt, error=exc.detail,
                      dev_code=settings.dev_sms_code)
    resp = RedirectResponse(nxt, status_code=303)
    resp.set_cookie(COOKIE, result.token, httponly=True, samesite="lax", max_age=60 * 60 * 24 * 30)
    return resp


@router.post("/logout")
def logout(request: Request):
    store.SESSIONS.pop(request.cookies.get(COOKIE, ""), None)
    resp = RedirectResponse("/", status_code=303)
    resp.delete_cookie(COOKIE)
    return resp


@router.get("/profile", response_class=HTMLResponse)
def profile_page(request: Request):
    user = user_of(request)
    if not user:
        return RedirectResponse("/login?next=/profile", status_code=303)
    mine = [x for x in store.LISTINGS if x.owner_id == user.id]
    return render(request, "profile.html", mine=mine)


@router.post("/profile", response_class=HTMLResponse)
def profile_save(request: Request, name: str = Form(""), city: str = Form("")):
    user = user_of(request)
    if not user:
        return RedirectResponse("/login?next=/profile", status_code=303)
    user.name = name.strip()[:60]
    if city in store.CITIES:
        user.city = city
    return RedirectResponse("/profile?saved=1", status_code=303)
