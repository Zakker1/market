"""Side-by-side comparison of up to five listings (concept 5.5, BOT-006).

Only what the listings say is shown: a missing characteristic stays "не указано", nothing is guessed,
and the system does not name a best option. The lowest price per item is marked as a fact, not advice.
"""
from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from ..core import repo
from ..core.i18n import gettext as _
from ..core.i18n import message
from ..core.models import Account, Listing
from .listings import optional_account, visible_listing

router = APIRouter(prefix="/compare", tags=["compare"])

MAX_ITEMS = 5
UNKNOWN = "не указано"
AS_WRITTEN = ("Описание", "Обмен на")  # the sellers' own words


class Column(BaseModel):
    listing: Listing
    seller_level: str | None = None
    seller_rating: float | None = None
    cheapest: bool = False


class Row(BaseModel):
    label: str
    values: list[str]
    differs: bool


class Comparison(BaseModel):
    columns: list[Column]
    rows: list[Row]


def _money(value: Decimal) -> str:
    return f"{value:,.0f} ₸".replace(",", " ")


def compare(ids: list[str], account: Account | None) -> Comparison:
    from .reputation import profile

    unique = list(dict.fromkeys(i for i in ids if i))[:MAX_ITEMS]
    if len(unique) < 2:
        raise HTTPException(422, "Выберите от двух до пяти объявлений")
    listings = []
    for lid in unique:
        try:
            listings.append(visible_listing(lid, account))
        except HTTPException:
            continue  # removed or hidden since it was picked
    if len(listings) < 2:
        raise HTTPException(404, "Объявления для сравнения недоступны")
    columns = []
    for x in listings:
        seller = profile(x.owner_id) if x.owner_id else None
        columns.append(Column(listing=x, seller_level=seller.level if seller else None,
                              seller_rating=seller.rating if seller else None))
    low = min(x.price for x in listings)
    if sum(1 for x in listings if x.price == low) == 1:
        next(c for c in columns if c.listing.price == low).cheapest = True

    def cat(slug: str) -> str:
        c = repo.category_by_slug(slug)
        return c.name if c else slug

    base: list[tuple[str, list[str]]] = [
        ("Цена", [_money(x.price) + (" за шт." if x.quantity > 1 else "") for x in listings]),
        ("Категория", [cat(x.category) for x in listings]),
        ("Состояние", ["Новое" if x.condition.value == "new" else "Б/у" for x in listings]),
        ("Количество", [f"{x.quantity} шт." for x in listings]),
        ("Город", [x.city for x in listings]),
        ("Продавец", [("Бизнес" if x.seller_type.value == "business" else "Частное лицо") for x in listings]),
        ("Уровень продавца", [c.seller_level or UNKNOWN for c in columns]),
        ("Рейтинг продавца", [f"★ {c.seller_rating}" if c.seller_rating else "мало оценок" for c in columns]),
    ]
    from .listings import category_attributes

    keys: list[str] = []
    for x in listings:  # every characteristic of the categories involved, then any extra the sellers filled in
        keys += [k for k in category_attributes(x.category)[0] if k not in keys]
    keys += [k for x in listings for k in x.attributes if k not in keys]
    base += [(k, [x.attributes.get(k) or UNKNOWN for x in listings]) for k in keys]
    if any(x.exchange_for for x in listings):
        base.append(("Обмен на", [x.exchange_for or UNKNOWN for x in listings]))
    base += [
        ("Опубликовано", [x.created_at.strftime("%d.%m.%Y") for x in listings]),
        ("Описание", [x.description or UNKNOWN for x in listings]),
    ]
    rows = [Row(label=_(label), values=values if label in AS_WRITTEN else [message(v) for v in values],
                differs=len(set(values)) > 1) for label, values in base]
    return Comparison(columns=columns, rows=rows)


@router.get("", response_model=Comparison)
def api_compare(ids: str = Query(..., description="До пяти id через запятую"),
                account: Account | None = Depends(optional_account)):
    return compare(ids.split(","), account)
