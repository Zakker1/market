"""Search module: catalog filtering and sorting over the listing store.

In production this module talks to the search index; here it filters in memory.
Sorting is by objective criteria only (no paid boosts), as the concept requires.
"""
from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, HTTPException, Query

from ..core import store
from ..core.models import Condition, Direction, Listing, ListingStatus

router = APIRouter(prefix="/search", tags=["search"])

SORTS = {"new": "Сначала новые", "cheap": "Сначала дешёвые", "expensive": "Сначала дорогие"}


def search_listings(
    q: str | None = None,
    direction: Direction | None = None,
    category: str | None = None,
    city: str | None = None,
    price_min: Decimal | None = None,
    price_max: Decimal | None = None,
    condition: Condition | None = None,
    sort: str = "new",
) -> list[Listing]:
    items = [x for x in store.LISTINGS if x.status in (ListingStatus.active, ListingStatus.reserved)]
    if direction:
        items = [x for x in items if x.direction == direction]
    if category:
        slugs = store.child_slugs(category)
        items = [x for x in items if x.category in slugs]
    if city:
        items = [x for x in items if x.city == city]
    if price_min is not None:
        items = [x for x in items if x.price >= price_min]
    if price_max is not None:
        items = [x for x in items if x.price <= price_max]
    if condition:
        items = [x for x in items if x.condition == condition]
    if q:
        words = q.lower().split()
        def hay(x: Listing) -> str:
            return " ".join([x.title, x.description, *x.attributes.values()]).lower()
        items = [x for x in items if all(w in hay(x) for w in words)]
    if sort == "cheap":
        items.sort(key=lambda x: x.price)
    elif sort == "expensive":
        items.sort(key=lambda x: x.price, reverse=True)
    else:
        items.sort(key=lambda x: x.created_at, reverse=True)
    return items


@router.get("", response_model=list[Listing])
def api_search(
    q: str | None = None,
    direction: Direction | None = None,
    category: str | None = None,
    city: str | None = None,
    price_min: Decimal | None = Query(None, ge=0),
    price_max: Decimal | None = Query(None, ge=0),
    condition: Condition | None = None,
    sort: str = "new",
):
    if sort not in SORTS:
        raise HTTPException(422, "Unknown sort")
    return search_listings(q, direction, category, city, price_min, price_max, condition, sort)
