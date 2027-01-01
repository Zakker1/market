"""Addresses of catalog pages in words (ADR-0026): /almaty/phones instead of ?category=phones&city=Алматы.

Each city has a latin name for the address and the form that answers «where?» for titles: a search engine shows
«Смартфоны в Алматы», which is what people type. `kz` stands for the whole country.
"""
from __future__ import annotations

import re

COUNTRY = "kz"
# city: (address, «где» in Russian, «где» in Kazakh)
CITIES: dict[str, tuple[str, str, str]] = {
    "Алматы": ("almaty", "в Алматы", "Алматыда"),
    "Астана": ("astana", "в Астане", "Астанада"),
    "Шымкент": ("shymkent", "в Шымкенте", "Шымкентте"),
    "Караганда": ("karaganda", "в Караганде", "Қарағандыда"),
    "Актобе": ("aktobe", "в Актобе", "Ақтөбеде"),
    "Атырау": ("atyrau", "в Атырау", "Атырауда"),
    "Павлодар": ("pavlodar", "в Павлодаре", "Павлодарда"),
    "Усть-Каменогорск": ("ust-kamenogorsk", "в Усть-Каменогорске", "Өскеменде"),
    "Костанай": ("kostanay", "в Костанае", "Қостанайда"),
    "Тараз": ("taraz", "в Таразе", "Таразда"),
    "Актау": ("aktau", "в Актау", "Ақтауда"),
    "Уральск": ("uralsk", "в Уральске", "Оралда"),
    "Семей": ("semey", "в Семее", "Семейде"),
    "Кызылорда": ("kyzylorda", "в Кызылорде", "Қызылордада"),
    "Петропавловск": ("petropavlovsk", "в Петропавловске", "Петропавлда"),
    "Туркестан": ("turkestan", "в Туркестане", "Түркістанда"),
    "Талдыкорган": ("taldykorgan", "в Талдыкоргане", "Талдықорғанда"),
    "Кокшетау": ("kokshetau", "в Кокшетау", "Көкшетауда"),
    "Экибастуз": ("ekibastuz", "в Экибастузе", "Екібастұзда"),
    "Жезказган": ("zhezkazgan", "в Жезказгане", "Жезқазғанда"),
}
BY_SLUG = {v[0]: city for city, v in CITIES.items()}
SLUGS = [COUNTRY, *BY_SLUG]

_LATIN = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюяәғқңөұүһі",
                  ["a", "b", "v", "g", "d", "e", "e", "zh", "z", "i", "y", "k", "l", "m", "n", "o", "p", "r", "s", "t",
                   "u", "f", "h", "ts", "ch", "sh", "sch", "", "y", "", "e", "yu", "ya", "a", "g", "k", "n", "o", "u",
                   "u", "h", "i"], strict=True))


def slug(text: str) -> str:
    """`iPhone 13 Pro` -> `iphone-13-pro`, `E-Класс` -> `e-klass`."""
    latin = "".join(_LATIN.get(ch, ch) for ch in text.lower().replace("+", " plus "))
    return re.sub(r"[^a-z0-9]+", "-", latin).strip("-")[:60]


def where(city: str, lang: str) -> str:
    """«в Алматы», «Алматыда»; the whole country when there is no city."""
    if city in CITIES:
        return CITIES[city][2 if lang == "kk" else 1]
    return "Қазақстанда" if lang == "kk" else "в Казахстане"


def path(category: str = "", city: str = "", *facet: str) -> str:
    """Address of a catalog page: /almaty/phones/apple/iphone-13, /kz/phones, /almaty; /catalog for everything."""
    place = CITIES[city][0] if city in CITIES else COUNTRY
    if not category:
        return "/catalog" if place == COUNTRY else f"/{place}"
    return "/" + "/".join([place, category, *(slug(f) for f in facet)])
