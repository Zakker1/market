"""Favorites and price watch (Roadmap D). A lower price is sent to watchers as a "price" notification."""
from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..core import notify, repo
from ..core.models import Account, Favorite, Listing, ListingStatus
from .auth import current_account
from .listings import visible_listing

router = APIRouter(prefix="/favorites", tags=["favorites"])

SAVABLE = (ListingStatus.active, ListingStatus.reserved, ListingStatus.sold)


class FavoriteIn(BaseModel):
    watch: bool | None = None
    target_price: Decimal | None = Field(default=None, ge=0, le=Decimal(10000000000))
    clear_target: bool = False


def save(listing_id: str, account: Account, body: FavoriteIn) -> Favorite:
    listing = visible_listing(listing_id, account)
    if listing.status not in SAVABLE:
        raise HTTPException(409, "Это объявление нельзя добавить в избранное")
    if listing.owner_id == account.id:
        raise HTTPException(409, "Это ваше объявление")
    return repo.set_favorite(account.id, listing_id, watch=body.watch, target_price=body.target_price,
                             clear_target=body.clear_target)


MERGE_MAX = 200


class FavoritesMergeIn(BaseModel):
    listing_ids: list[str] = Field(max_length=MERGE_MAX)


def merge(account: Account, listing_ids: list[str]) -> int:
    """USER-001: a guest's hearts, kept on the device, join the account after sign-in.

    Ones already saved, the user's own, deleted or private listings are skipped quietly; returns how many were added.
    """
    have = repo.favorite_ids(account.id)
    added = 0
    for lid in dict.fromkeys(i.strip() for i in listing_ids[:MERGE_MAX] if i and len(i) <= 64):
        if lid in have:
            continue
        try:
            save(lid, account, FavoriteIn())
        except HTTPException:
            continue
        have.add(lid)
        added += 1
    return added


def on_price_change(before: Listing, after: Listing) -> None:
    """Called by the listings module after the owner changed the price."""
    if after.price < before.price and after.status in (ListingStatus.active, ListingStatus.reserved):
        notify.price_drop(repo.price_watchers(after.id, after.price), after.id, after.title, before.price,
                          after.price)


@router.get("", response_model=list[Favorite])
def list_favorites(account: Account = Depends(current_account)):
    return repo.favorites_of(account.id)


@router.get("/ids")
def ids(account: Account = Depends(current_account)):
    return sorted(repo.favorite_ids(account.id))


@router.post("/merge")
def merge_favorites(body: FavoritesMergeIn, account: Account = Depends(current_account)):
    return {"added": merge(account, body.listing_ids), "ids": sorted(repo.favorite_ids(account.id))}


@router.put("/{listing_id}", response_model=Favorite)
def put_favorite(listing_id: str, body: FavoriteIn, account: Account = Depends(current_account)):
    return save(listing_id, account, body)


@router.delete("/{listing_id}")
def delete_favorite(listing_id: str, account: Account = Depends(current_account)):
    repo.remove_favorite(account.id, listing_id)
    return {"ok": True}
