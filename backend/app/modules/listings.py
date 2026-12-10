"""Listing module: create, read, change price and status."""
from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from ..core import media, repo
from ..core.config import settings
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
    if not repo.category_by_slug(data.category):
        raise HTTPException(422, "Неизвестная категория")
    if data.city not in repo.CITIES:
        raise HTTPException(422, "Неизвестный город")
    now = datetime.now(UTC)
    listing = Listing(
        id=repo.new_listing_id(), seller_name=seller_name or "Пользователь", owner_id=owner_id,
        created_at=now,
        price_history=[PricePoint(price=data.price, changed_at=now)],
        hue=sum(map(ord, data.title)) % 360, **data.model_dump(),
    )
    return repo.add_listing(listing)


@router.get("/{listing_id}", response_model=Listing)
def get_listing(listing_id: str):
    found = repo.listing_by_id(listing_id)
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
    _own(listing_id, account)
    return repo.set_price(listing_id, body.price)


@router.patch("/{listing_id}/status", response_model=Listing)
def change_status(listing_id: str, body: StatusIn, account: Account = Depends(current_account)):
    _own(listing_id, account)
    return repo.set_status(listing_id, body.status)


def attach_photo(listing: Listing, data: bytes) -> Listing:
    """Shared by the API and the web form."""
    if len(listing.photos) >= settings.max_photos:
        raise HTTPException(400, f"Не больше {settings.max_photos} фото")
    try:
        key, thumb_key = media.save(listing.id, data)
    except media.PhotoError as exc:
        raise HTTPException(400, str(exc)) from exc
    return repo.add_photo(listing.id, key, thumb_key)


async def read_limited(upload: UploadFile) -> bytes:
    """Read at most max_photo_mb + 1 byte, so a huge upload is refused without filling memory."""
    limit = settings.max_photo_mb * 1024 * 1024
    data = await upload.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(400, f"Фото больше {settings.max_photo_mb} МБ")
    return data


@router.post("/{listing_id}/photos", response_model=Listing, status_code=201)
async def upload_photo(listing_id: str, file: UploadFile = File(...), account: Account = Depends(current_account)):
    listing = _own(listing_id, account)
    return attach_photo(listing, await read_limited(file))


@router.delete("/{listing_id}/photos/{photo_id}", response_model=Listing)
def delete_photo(listing_id: str, photo_id: int, account: Account = Depends(current_account)):
    _own(listing_id, account)
    keys = repo.remove_photo(listing_id, photo_id)
    if keys is None:
        raise HTTPException(404, "Фото не найдено")
    for key in keys:
        media.storage.delete(key)
    return repo.listing_by_id(listing_id)
