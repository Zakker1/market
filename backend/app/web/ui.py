"""Shared by all web pages: templates with their filters and globals, the signed-in user, form helpers."""
from __future__ import annotations

import re
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

from fastapi import Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from ..core import geo, i18n, legal, notify, places, repo
from ..core.config import settings
from ..core.models import Account, Direction, MatchType
from ..core.rbac import ROLE_NAMES, Perm, can
from ..modules import listings as lst
from .assets import AssetVersions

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
templates.env.add_extension(AssetVersions)
templates.env.install_gettext_callables(i18n.gettext, i18n.ngettext, newstyle=True)
templates.env.filters["t"] = i18n.gettext  # for labels that come from data: categories, statuses
templates.env.filters["msg"] = i18n.message  # finished messages: errors from the API layer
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
templates.env.globals["now_year"] = lambda: datetime.now(KZ_TIME).year
templates.env.globals["dev_site"] = settings.environment == "development"
templates.env.globals["hero_3d"] = settings.hero_3d
# «№ FB90-D281-053A» instead of «fb90d281053a»: the same unguessable id, easy to read out to support
templates.env.filters["order_no"] = lambda oid: "-".join(str(oid).upper()[i:i + 4] for i in range(0, len(str(oid)), 4))
templates.env.globals["google_verification"] = settings.google_site_verification
templates.env.globals["yandex_verification"] = settings.yandex_verification
templates.env.globals["districts"] = geo.DISTRICTS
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


# Links to pages that exist for search engines in both languages (the rest follows the cookie)
PUBLIC_LINK = re.compile(r'(<a\b[^>]*?\shref=")(/(?:(?:' + "|".join(places.SLUGS)
                         + r')(?:/[^"?]*)?|listing/[^"/?]+|user/[^"/?]+|catalog|bot|help|map|legal/[^"/?]+)?")')


def render(request: Request, name: str, **ctx) -> HTMLResponse:
    # /kk/… gives every page its own address per language, so search engines index both versions (hreflang)
    lang = i18n.of_request(request)
    prefix = "/kk" if getattr(request.state, "lang", None) == "kk" else ""
    i18n.set_lang(lang)
    cats = repo.categories()
    user = user_of(request)
    common = {"user": user, "categories": cats, "unread": repo.unread_total(user.id) if user else 0,
              "bell": notify.unread_count(user.id) if user else 0,
              "fav_ids": repo.favorite_ids(user.id) if user else set(),
              "top_categories": [c for c in cats if c.parent is None and c.slug != "other"],
              "sections": [(c, [x for x in cats if x.parent == c.slug]) for c in cats if c.parent is None],
              "lang": lang, "lang_prefix": prefix, "langs": i18n.LANGS,
              "js_i18n": {x: i18n.gettext(x) for x in JS_STRINGS} if lang != i18n.DEFAULT else None, "consent_docs": legal.missing(user.id) if user else [],
              "legal_docs": legal.DOCS,
              # light or dark, chosen with the toggle in the header and kept in a cookie (no inline script under the CSP)
              "theme": "dark" if request.cookies.get("theme") == "dark" else "light"}
    response = templates.TemplateResponse(request, name, {**common, **ctx})
    if prefix:  # links from a /kk/ page lead to /kk/ pages: a search engine walks the Kazakh site without a cookie
        response.body = PUBLIC_LINK.sub(r'\1/kk\2', response.body.decode("utf-8")).encode("utf-8")
        response.headers["content-length"] = str(len(response.body))
        # and a person who came from a search stays in Kazakh after a form or a sign-in
        response.set_cookie(i18n.COOKIE, lang, max_age=365 * 24 * 3600, samesite="lax", httponly=True)
    return response


def parse_decimal(raw: str | None) -> Decimal | None:
    try:
        return Decimal(raw.replace(" ", "")) if raw else None
    except InvalidOperation:
        return None


def safe_path(path: str) -> str:
    # "//host" and "/\\host" would leave the site (browsers read a backslash as a slash). Browsers also drop tabs
    # and line breaks from a URL, so "/\t/host" turns into "//host": any control character is refused.
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in path):
        return "/profile"
    return path if path.startswith("/") and not path.startswith(("//", "/\\")) else "/profile"


# The page shows the dialog; app.js asks /chats/{id}/poll every few seconds for new messages.

def need_user(request: Request, back: str) -> Account | RedirectResponse:
    user = user_of(request)
    return user or RedirectResponse(f"/login?next={quote(back)}", status_code=303)
