"""Listing module: create, read, change price and status."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..core import store
from ..core.models import Account, Condition, Direction, Listing, ListingStatus, PricePoint
from .auth import current_account

router = APIRouter(prefix="/listings", tags=["listings"])


class ListingIn(BaseModel):
    direction: Direction = Direction.sale
    title: str = Field(min_length=3, max_length=120)
    description: str = Field(default="", max_length=4000)
    category: str
    price: Decimal = Field(ge=0)
    quantity: int = Field(default=1, ge=1, le=10000)
    condition: Condition = Condition.used
    city: str
    exchange_for: str | None = None


class PriceIn(BaseModel):
    price: Decimal = Field(ge=0)


class StatusIn(BaseModel):
    status: ListingStatus


def create_listing(data: ListingIn, seller_name: str, owner_id: str | None = None) -> Listing:
    if not store.category_by_slug(data.category):
        raise HTTPException(422, "Неизвестная категория")
    if data.city not in store.CITIES:
        raise HTTPException(422, "Неизвестный город")
    now = datetime.now(timezone.utc)
    listing = Listing(
        id=store.new_listing_id(), seller_name=seller_name or "Пользователь", owner_id=owner_id,
        created_at=now,
        price_history=[PricePoint(price=data.price, changed_at=now)],
        hue=sum(map(ord, data.title)) % 360, **data.model_dump(),
    )
    store.LISTINGS.append(listing)
    return listing


@router.get("/{listing_id}", response_model=Listing)
def get_listing(listing_id: str):
    found = store.listing_by_id(listing_id)
    if not found:
        raise HTTPException(404, "Объявление не найдено")
    return found


def _own(listing_id: str, account: Account) -> Listing:
    listing = get_listing(listing_id)
    if listing.owner_id != account.id:
        raise HTTPException(403, "Можно менять только свои объявления")
    return listing


@router.post("", response_model=Listing, status_code=201)
def post_listing(body: ListingIn, account: Account = Depends(current_account)):
    return create_listing(body, account.name or account.phone[-4:], account.id)


@router.patch("/{listing_id}/price", response_model=Listing)
def change_price(listing_id: str, body: PriceIn, account: Account = Depends(current_account)):
    listing = _own(listing_id, account)
    listing.price = body.price
    listing.price_history.append(PricePoint(price=body.price, changed_at=datetime.now(timezone.utc)))
    return listing


@router.patch("/{listing_id}/status", response_model=Listing)
def change_status(listing_id: str, body: StatusIn, account: Account = Depends(current_account)):
    listing = _own(listing_id, account)
    listing.status = body.status
    return listing
