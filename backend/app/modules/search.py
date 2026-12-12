"""Search module: catalog filtering and sorting over the listings table.

Text matching goes through core/search_index.py: built-in matching or OpenSearch (ADR-0003).
Sorting is by objective criteria only (no paid boosts), as the concept requires.
"""
from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, HTTPException, Query, Response

from ..core import repo, search_index
from ..core.models import Condition, Direction, Listing

router = APIRouter(prefix="/search", tags=["search"])

SORTS = {"relevant": "По совпадению", "new": "Сначала новые", "cheap": "Сначала дешёвые", "expensive": "Сначала дорогие"}


def parse_attrs(raw: list[str]) -> dict[str, str]:
    """`Бренд:Apple` pairs from the query string; malformed ones are ignored."""
    out = {}
    for item in raw[:10]:
        name, sep, value = item.partition(":")
        if sep and name.strip() and value.strip():
            out[name.strip()[:40]] = value.strip()[:80]
    return out


def search_listings(
    q: str | None = None,
    direction: Direction | None = None,
    category: str | None = None,
    city: str | None = None,
    price_min: Decimal | None = None,
    price_max: Decimal | None = None,
    condition: Condition | None = None,
    sort: str = "new",
    attrs: dict[str, str] | None = None,
) -> list[Listing]:
    items = repo.find_listings(
        direction=direction, categories_in=repo.child_slugs(category) if category else None, city=city,
        price_min=price_min, price_max=price_max, condition=condition,
    )
    if attrs:
        want = {k: v.casefold() for k, v in attrs.items() if v}
        items = [x for x in items if all(str(x.attributes.get(k, "")).casefold() == v for k, v in want.items())]
    if q and q.strip():
        items = search_index.match(items, q)
        if sort == "relevant":
            return sorted(items, key=lambda x: x.stale)  # stable: relevance order, inactive sellers last
    if sort == "cheap":
        items.sort(key=lambda x: x.price)
    elif sort == "expensive":
        items.sort(key=lambda x: x.price, reverse=True)
    else:
        items.sort(key=lambda x: x.created_at, reverse=True)
    items.sort(key=lambda x: x.stale)  # ADV-007: listings of inactive sellers go below the current ones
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
    attr: list[str] = Query(default_factory=list, max_length=10,
                            description="Характеристика «Название:значение», например `Бренд:Apple`"),
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
    response: Response = None,
):
    """The total count is in the `X-Total-Count` header; pages are `offset`/`limit`."""
    if sort not in SORTS:
        raise HTTPException(422, "Unknown sort")
    items = search_listings(q, direction, category, city, price_min, price_max, condition, sort, parse_attrs(attr))
    if response is not None:
        response.headers["X-Total-Count"] = str(len(items))
    return items[offset:offset + limit]
