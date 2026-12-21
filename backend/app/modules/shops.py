"""Shop pages and the shop subscription. Neither moves a listing up: the search does not read anything here.

- Every business seller has a shop page (the public profile): name, description, opening hours, search within
  the shop, and buyers can follow it to hear about its new listings.
- The paid shop subscription (concept 9: monthly subscription; its price is not approved yet, ТЗ 18) gives tools,
  not visibility: more publications a day and a CSV export of listing statistics.
"""
from __future__ import annotations

import csv
import io
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from ..core import notify, repo
from ..core.config import settings
from ..core.db import SessionLocal, ShopFollowRow, ShopRow, utcnow
from ..core.models import Account, SellerType
from .auth import current_account

router = APIRouter(prefix="/shops", tags=["shops"])


class ShopIn(BaseModel):
    name: str = Field(default="", max_length=80)
    about: str = Field(default="", max_length=1500)
    hours: str = Field(default="", max_length=80)


class ShopOut(ShopIn):
    account_id: str
    followers: int = 0
    subscribed_until: str | None = None


def _row(s, account_id: str) -> ShopRow | None:
    return s.get(ShopRow, account_id)


def shop(account_id: str) -> ShopOut:
    with SessionLocal() as s:
        r = _row(s, account_id)
        n = s.scalar(select(func.count()).select_from(ShopFollowRow).where(ShopFollowRow.shop_id == account_id)) or 0
        until = r.until if r and r.until and r.until > utcnow() else None
        return ShopOut(account_id=account_id, name=r.name if r else "", about=r.about if r else "",
                       hours=r.hours if r else "", followers=n, subscribed_until=until.isoformat() if until else None)


def save(account: Account, body: ShopIn) -> ShopOut:
    if account.seller_type != SellerType.business:
        raise HTTPException(409, "Страница магазина доступна бизнес-продавцам: выберите «Бизнес» в профиле")
    with SessionLocal.begin() as s:
        r = _row(s, account.id)
        if r is None:
            r = ShopRow(account_id=account.id)
            s.add(r)
        r.name, r.about, r.hours, r.updated_at = body.name.strip(), body.about.strip(), body.hours.strip(), utcnow()
    return shop(account.id)


def subscribed(account_id: str) -> bool:
    with SessionLocal() as s:
        r = _row(s, account_id)
        return bool(r and r.until and r.until > utcnow())


def extend(s, account_id: str, days: int):
    """Called by payments in the same transaction when a shop subscription is paid."""
    r = _row(s, account_id)
    if r is None:
        r = ShopRow(account_id=account_id)
        s.add(r)
    now = utcnow()
    start = max(now, r.until) if r.until else now
    r.until = start + timedelta(days=days)
    return start, r.until


def daily_limit(account_id: str) -> int:
    """ADV-001 limit: the base one, a shop's, or a seller package's (ТЗ 12), whichever is higher."""
    from .payments import package_of  # payments imports this module lazily too

    limit = settings.shop_daily_publications if subscribed(account_id) else settings.daily_publications
    daily, _ = package_of(account_id)
    return max(limit, daily or 0)


def is_following(account_id: str, shop_id: str) -> bool:
    with SessionLocal() as s:
        return s.get(ShopFollowRow, (account_id, shop_id)) is not None


def follow(account: Account, shop_id: str, on: bool = True) -> bool:
    if shop_id == account.id:
        raise HTTPException(409, "Нельзя подписаться на свой магазин")
    owner = repo.account_by_id(shop_id)
    if owner is None or owner.seller_type != SellerType.business:
        raise HTTPException(404, "Магазин не найден")
    with SessionLocal.begin() as s:
        row = s.get(ShopFollowRow, (account.id, shop_id))
        if on and row is None:
            s.add(ShopFollowRow(account_id=account.id, shop_id=shop_id))
        elif not on and row is not None:
            s.delete(row)
    return on


def announce(owner_id: str, listing_id: str, title: str) -> int:
    """A shop published a listing: its followers hear about it (one notification per shop and day)."""
    with SessionLocal() as s:
        fans = list(s.scalars(select(ShopFollowRow.account_id).where(ShopFollowRow.shop_id == owner_id)))
    if not fans:
        return 0
    info = shop(owner_id)
    owner = repo.account_by_id(owner_id)
    name = info.name or (owner.name if owner else "") or "Магазин"
    day = utcnow().date().isoformat()
    for fan in fans:
        notify.notify(fan, "shop", f"Новое в магазине «{name}»", title, f"/listing/{listing_id}",
                      dedup_key=f"shop:{owner_id}:{day}")
    return len(fans)


def stats_csv(account: Account) -> str:
    if not subscribed(account.id):
        raise HTTPException(402, "Выгрузка статистики входит в подписку магазина")
    from .reputation import stats

    out = io.StringIO()
    w = csv.writer(out, delimiter=";")
    w.writerow(["id", "Название", "Статус", "Цена", "Просмотры", "В избранном", "Следят за ценой", "Чаты"])
    for x in repo.listings_of(account.id):
        st = stats(x.id)
        # a title starting with = + - @ would run as a formula when the file is opened in Excel
        title = "'" + x.title if x.title[:1] in ("=", "+", "-", "@", "\t", "\r") else x.title
        w.writerow([x.id, title, x.status.value, f"{x.price:.0f}", st.views_total, st.favorites, st.watching_price, st.chats])
    return out.getvalue()


@router.get("/{account_id}", response_model=ShopOut)
def get_shop(account_id: str):
    return shop(account_id)


@router.put("/me", response_model=ShopOut)
def put_shop(body: ShopIn, account: Account = Depends(current_account)):
    return save(account, body)


@router.put("/{shop_id}/follow")
def put_follow(shop_id: str, account: Account = Depends(current_account)):
    return {"following": follow(account, shop_id, True)}


@router.delete("/{shop_id}/follow")
def delete_follow(shop_id: str, account: Account = Depends(current_account)):
    return {"following": follow(account, shop_id, False)}


@router.get("/me/stats.csv")
def get_stats_csv(account: Account = Depends(current_account)):
    return Response("﻿" + stats_csv(account), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="sauda-stats.csv"'})
