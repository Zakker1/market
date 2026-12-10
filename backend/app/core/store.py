"""In-memory store with demo data.

Stands in for PostgreSQL in the skeleton so the web pages and API can be
shown end to end. Everything here is synthetic.
"""
from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from .models import (
    Account,
    Category,
    Condition,
    Direction,
    Listing,
    ListingStatus,
    PricePoint,
    SellerType,
)

CITIES = [
    "Алматы", "Астана", "Шымкент", "Караганда", "Актобе",
    "Атырау", "Павлодар", "Усть-Каменогорск", "Костанай", "Тараз",
]

CATEGORIES: list[Category] = [
    Category(slug="electronics", name="Электроника", name_kk="Электроника", icon="cpu"),
    Category(slug="phones", name="Смартфоны", name_kk="Смартфондар", icon="phone", parent="electronics",
             attributes=["Бренд", "Модель", "Память", "Цвет"]),
    Category(slug="laptops", name="Ноутбуки", name_kk="Ноутбуктер", icon="laptop", parent="electronics",
             attributes=["Бренд", "Процессор", "ОЗУ", "Диагональ"]),
    Category(slug="tv", name="Телевизоры", name_kk="Теледидарлар", icon="tv", parent="electronics",
             attributes=["Бренд", "Диагональ", "Разрешение"]),
    Category(slug="appliances", name="Бытовая техника", name_kk="Тұрмыстық техника", icon="washer",
             parent="electronics", attributes=["Тип", "Бренд"]),
    Category(slug="gaming", name="Игровые приставки", name_kk="Ойын приставкалары", icon="gamepad",
             parent="electronics", attributes=["Платформа", "Память"]),
    Category(slug="audio", name="Аудиотехника", name_kk="Аудиотехника", icon="headphones",
             parent="electronics", attributes=["Тип", "Бренд"]),
    Category(slug="furniture", name="Мебель", name_kk="Жиһаз", icon="sofa"),
    Category(slug="clothes", name="Одежда и вещи", name_kk="Киім-кешек", icon="shirt"),
    Category(slug="kids", name="Детские товары", name_kk="Балалар тауарлары", icon="baby"),
    Category(slug="pets", name="Животные", name_kk="Жануарлар", icon="paw"),
    Category(slug="autoparts", name="Автозапчасти", name_kk="Автобөлшектер", icon="wrench"),
    Category(slug="free", name="Отдам даром", name_kk="Тегін беремін", icon="gift"),
    Category(slug="other", name="Прочее", name_kk="Басқа", icon="box"),
]

_NOW = datetime.now(timezone.utc)


def _l(i, direction, title, category, price, city, seller, hours_ago, *, desc="", qty=1,
       cond=Condition.used, stype=SellerType.private, attrs=None, hue=210, old_price=None,
       exchange_for=None, status=ListingStatus.active) -> Listing:
    created = _NOW - timedelta(hours=hours_ago)
    history = [PricePoint(price=Decimal(old_price), changed_at=created)] if old_price else []
    history.append(PricePoint(price=Decimal(price), changed_at=created + timedelta(hours=hours_ago / 3)))
    return Listing(
        id=f"L{i:05d}{secrets.token_hex(2)}",
        direction=direction, title=title, category=category, price=Decimal(price),
        quantity=qty, condition=cond, city=city, seller_name=seller, seller_type=stype,
        description=desc or f"{title}. Состояние хорошее, всё работает. Торг уместен, пишите в чат.",
        attributes=attrs or {}, hue=hue, created_at=created, price_history=history,
        exchange_for=exchange_for, status=status,
    )


LISTINGS: list[Listing] = [
    _l(1, Direction.sale, "iPhone 15 Pro 256 ГБ, титановый", "phones", 465000, "Алматы", "Айдар", 2,
       attrs={"Бренд": "Apple", "Модель": "iPhone 15 Pro", "Память": "256 ГБ", "Цвет": "Титан"},
       hue=200, old_price=499000),
    _l(2, Direction.sale, "Samsung Galaxy S24 Ultra 512 ГБ", "phones", 520000, "Астана", "TechStore KZ", 5,
       cond=Condition.new, stype=SellerType.business, qty=3,
       attrs={"Бренд": "Samsung", "Модель": "Galaxy S24 Ultra", "Память": "512 ГБ"}, hue=260),
    _l(3, Direction.sale, "MacBook Air M3 13\" 16/512", "laptops", 610000, "Алматы", "Дана", 9,
       attrs={"Бренд": "Apple", "Процессор": "M3", "ОЗУ": "16 ГБ", "Диагональ": "13\""}, hue=330),
    _l(4, Direction.sale, "Ноутбук Lenovo ThinkPad T14, 10 штук", "laptops", 180000, "Караганда",
       "ОфисТех ТОО", 20, qty=10, stype=SellerType.business,
       attrs={"Бренд": "Lenovo", "Процессор": "Core i5", "ОЗУ": "16 ГБ"}, hue=150,
       desc="Партия корпоративных ноутбуков после списания. Цена за штуку, возможна продажа частями."),
    _l(5, Direction.sale, "Lenovo ThinkPad T14 Gen 2", "laptops", 175000, "Алматы", "Ерлан", 30,
       qty=5, attrs={"Бренд": "Lenovo", "Процессор": "Core i5", "ОЗУ": "16 ГБ"}, hue=160),
    _l(6, Direction.sale, "Телевизор LG OLED 55\" C3", "tv", 540000, "Шымкент", "Мадина", 12,
       attrs={"Бренд": "LG", "Диагональ": "55\"", "Разрешение": "4K"}, hue=20, old_price=590000),
    _l(7, Direction.sale, "PlayStation 5 Slim + 2 геймпада", "gaming", 265000, "Астана", "Нурлан", 3,
       attrs={"Платформа": "PS5", "Память": "1 ТБ"}, hue=230),
    _l(8, Direction.sale, "Наушники Sony WH-1000XM5", "audio", 135000, "Павлодар", "Асель", 40,
       attrs={"Тип": "Накладные", "Бренд": "Sony"}, hue=290),
    _l(9, Direction.sale, "Стиральная машина Bosch 8 кг", "appliances", 160000, "Актобе", "Галина", 52,
       attrs={"Тип": "Стиральная машина", "Бренд": "Bosch"}, hue=190),
    _l(10, Direction.sale, "Угловой диван, раскладной", "furniture", 120000, "Алматы", "Самат", 70,
       hue=35),
    _l(11, Direction.sale, "Детская коляска 2 в 1", "kids", 85000, "Атырау", "Жанна", 15, hue=340),
    _l(12, Direction.sale, "Зимний пуховик, размер M", "clothes", 28000, "Костанай", "Алия", 26,
       cond=Condition.new, hue=10),
    _l(13, Direction.sale, "Комплект зимних шин R17", "autoparts", 140000, "Усть-Каменогорск", "Виктор", 33,
       qty=4, hue=210),
    _l(14, Direction.sale, "Котята британские, 2 месяца", "pets", 40000, "Тараз", "Айгерим", 8, hue=45),
    _l(15, Direction.sale, "Отдам книжный шкаф", "free", 0, "Астана", "Марат", 6, hue=100),
    _l(16, Direction.sale, "AirPods Pro 2", "audio", 89000, "Алматы", "Тимур", 1, cond=Condition.new,
       attrs={"Тип": "Беспроводные", "Бренд": "Apple"}, hue=180),
    # Запросы покупателей
    _l(101, Direction.buy, "Куплю 15 ноутбуков Lenovo ThinkPad для офиса", "laptops", 2700000, "Алматы",
       "Компания Достык", 4, qty=15, stype=SellerType.business, hue=150,
       desc="Нужны 15 ноутбуков Core i5, 16 ГБ ОЗУ. Бюджет на всю партию до 2,7 млн ₸. Можно из разных городов."),
    _l(102, Direction.buy, "Ищу iPhone 15 Pro до 470 000 ₸", "phones", 470000, "Алматы", "Арман", 7,
       hue=200, desc="Ищу iPhone 15 Pro, 256 ГБ, в хорошем состоянии, бюджет до 470 000 ₸."),
    _l(103, Direction.buy, "Куплю PS5 с играми", "gaming", 250000, "Астана", "Даурен", 11, hue=230),
    # Обмен
    _l(201, Direction.exchange, "Меняю MacBook Pro 2019 на игровой ПК", "laptops", 0, "Шымкент", "Ербол", 10,
       hue=280, exchange_for="Игровой ПК, RTX 3060 или выше"),
    _l(202, Direction.exchange, "Обменяю Nintendo Switch на наушники", "gaming", 0, "Караганда", "Олжас", 18,
       hue=0, exchange_for="Sony WH-1000XM4/XM5, доплата с моей стороны"),
]

ACCOUNTS: dict[str, Account] = {}
SESSIONS: dict[str, str] = {}          # token -> account id
PENDING_CODES: dict[str, str] = {}     # phone -> code


def category_by_slug(slug: str) -> Category | None:
    return next((c for c in CATEGORIES if c.slug == slug), None)


def child_slugs(slug: str) -> set[str]:
    return {slug} | {c.slug for c in CATEGORIES if c.parent == slug}


def listing_by_id(listing_id: str) -> Listing | None:
    return next((x for x in LISTINGS if x.id == listing_id), None)


def new_listing_id() -> str:
    return f"L{len(LISTINGS) + 1000:05d}{secrets.token_hex(2)}"
