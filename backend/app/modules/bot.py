"""Bot & Matching module.

Turns a free-text request into search parameters, shows them for confirmation
and classifies matches as full, partial, aggregate or undetermined.

Parsing is rule-based (core/nlp.py) and measured on a labeled set of Russian, Kazakh and mixed requests:
scripts/nlp_eval.py prints per-field accuracy.
"""
from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Header
from pydantic import BaseModel

from ..core import nlp, realty, repo
from ..core.models import Condition, Direction, Listing, ListingStatus, Match, MatchType, SearchTaskParams, SellerType

router = APIRouter(prefix="/bot", tags=["bot"])

def parse_request(text: str) -> SearchTaskParams:
    """Free text to parameters for the person to confirm; the rules live in core/nlp.py."""
    p = nlp.parse(text)
    keywords = p.keywords
    return SearchTaskParams(text=text, category=p.category, keywords=keywords, quantity=p.quantity,
                            budget_max=p.budget_max, city=p.city,
                            condition=Condition(p.condition) if p.condition else None, model=p.model,
                            language=p.language, unclear=p.unclear)


def _score(listing: repo.Brief, keywords: list[str]) -> float:
    if not keywords:
        return 0.0
    hay = " ".join([listing.title, *listing.attributes.values()]).lower()
    hits = sum(1 for k in keywords if k[:5] in hay)
    return hits / len(keywords)


def _pool(p: SearchTaskParams) -> list[repo.Brief]:
    """What the bot chooses from: listings on sale, or exactly what the saved catalog search shows."""
    if not p.filters:
        return repo.find_briefs(direction=Direction.sale, statuses=(ListingStatus.active,),
                                categories_in=repo.child_slugs(p.category) if p.category else None)
    from . import search

    f = p.filters
    one = lambda k: f.get(k) if isinstance(f.get(k), str) and f.get(k) else None
    many = lambda k: [v for v in f.get(k) or [] if isinstance(v, str)] if isinstance(f.get(k), list) else []
    price = one("price_min")
    found = search.search_briefs(
        None, Direction(one("direction")) if one("direction") in ("buy", "exchange") else Direction.sale, p.category, p.city,
        Decimal(price) if price and price.isdigit() else None, None, None, "new", search.parse_attrs(many("attr")),
        seller_type=SellerType(one("seller_type")) if one("seller_type") in ("private", "business") else None,
        with_photo=bool(one("with_photo")), delivery=bool(one("delivery")), district=one("district"),
        ranges=search.parse_ranges(many("range")))
    return [x for x in found if x.status == ListingStatus.active]


def _deviations(x: repo.Brief, p: SearchTaskParams) -> list[str]:
    """Where a listing differs from the request although the words and the price fit."""
    out = []
    if p.city and x.city != p.city:
        out.append("другой город")
    if p.condition and x.condition != p.condition.value:
        out.append("не новое" if p.condition == Condition.new else "новое, а не б/у")
    return out


def find_matches(p: SearchTaskParams) -> list[Match]:
    pool = _pool(p)
    pool = [x for x in pool if not x.stale]  # ADV-007: the bot does not offer listings of inactive sellers
    scored = sorted(((x, _score(x, p.keywords)) for x in pool), key=lambda t: -t[1])
    relevant = [(x, s) for x, s in scored if s >= 0.34 or (p.category and not p.keywords)]
    # Nothing suitable in this city or condition: the others are shown, and each says how it differs.
    if p.city:
        relevant = [t for t in relevant if t[0].city == p.city] or ([] if p.filters else relevant)
    if p.condition:
        relevant = [t for t in relevant if t[0].condition == p.condition.value] or ([] if p.filters else relevant)

    # Budget is for the whole batch when quantity > 1, otherwise for one item.
    def fits(total: Decimal) -> bool:
        return p.budget_max is None or total <= p.budget_max

    matches: list[dict] = []
    used: set[str] = set()
    for x, s in relevant:
        total = x.price * p.quantity
        if x.quantity >= p.quantity and fits(total) and not _deviations(x, p):
            matches.append(dict(type=MatchType.full, listings=[x], total_quantity=p.quantity, take=[p.quantity],
                                 total_price=total, confidence=round(0.6 + 0.4 * s, 2),
                                 reason="Все указанные критерии совпадают"))
            used.add(x.id)

    if p.quantity > 1 and not matches:
        batch, takes, have, total = [], [], 0, Decimal(0)
        for x, _ in sorted(relevant, key=lambda t: t[0].price):
            take = min(x.quantity, p.quantity - have)
            batch.append(x)
            takes.append(take)
            have += take
            total += x.price * take
            if have >= p.quantity:
                break
        if len(batch) > 1 and have >= p.quantity and fits(total):
            matches.append(dict(type=MatchType.aggregate, listings=batch, total_quantity=have, take=takes,
                                 total_price=total, confidence=0.7,
                                 reason=f"Партия собрана из {len(batch)} объявлений"))
            used.update(x.id for x in batch)

    for x, s in relevant:
        if x.id in used:
            continue
        gaps = _deviations(x, p)
        if x.quantity < p.quantity:
            gaps.append(f"в наличии {x.quantity} из {p.quantity}")
        if not fits(x.price * min(p.quantity, x.quantity)):
            over = x.price * min(p.quantity, x.quantity) - (p.budget_max or 0)
            gaps.append(f"дороже бюджета на {over:,.0f} ₸".replace(",", " "))
        kind = MatchType.partial if s >= 0.5 else MatchType.undetermined
        reason = "Отклонения: " + ", ".join(gaps) if gaps else "Совпадают не все характеристики"
        if kind == MatchType.undetermined:
            reason = "Недостаточно данных для точной оценки"
        matches.append(dict(type=kind, listings=[x], total_quantity=min(x.quantity, p.quantity),
                             take=[min(x.quantity, p.quantity)],
                             total_price=x.price * min(x.quantity, p.quantity),
                             confidence=round(0.3 + 0.4 * s, 2), reason=reason))
    order = [MatchType.full, MatchType.aggregate, MatchType.partial, MatchType.undetermined]
    matches.sort(key=lambda m: (order.index(m["type"]), -m["confidence"]))
    matches = matches[:8]
    full = {x.id: x for x in repo.hydrate([x for m in matches for x in m["listings"]])}
    return [Match(**{**m, "listings": [full[x.id] for x in m["listings"]]}) for m in matches
            if all(x.id in full for x in m["listings"])]


class ParseIn(BaseModel):
    text: str


@router.post("/parse", response_model=SearchTaskParams)
def api_parse(body: ParseIn):
    """Extract parameters for the user to confirm before the task starts."""
    return parse_request(body.text)


@router.post("/matches", response_model=list[Match])
def api_matches(params: SearchTaskParams, authorization: str = Header(default="")):
    """Run a confirmed task once and return classified matches. Needs paid access when the paywall is on."""
    from .payments import require_access

    account = repo.account_for_token(authorization.removeprefix("Bearer ").strip())
    require_access(account, "умному поиску")
    return find_matches(params)


# ---------- price check (BOT-007) ----------

PRICE_SAMPLES = 5        # fewer similar listings: say nothing
LOW, HIGH = Decimal("0.6"), Decimal("1.8")


def price_note(listing: Listing) -> dict | None:
    """A neutral note when the price is far from similar listings. Never a verdict about the seller (BOT-007)."""
    if listing.direction != Direction.sale or listing.price <= 0:
        return None
    pool = [x for x in repo.find_briefs(direction=Direction.sale, categories_in={listing.category})
            if x.id != listing.id and x.price > 0 and realty.deal(x) == realty.deal(listing)]  # a night ≠ a flat
    words = set(nlp.keywords(nlp.normalize(listing.title)))
    similar = [x for x in pool if words & set(nlp.keywords(nlp.normalize(x.title)))]
    sample = similar if len(similar) >= PRICE_SAMPLES else pool
    if len(sample) < PRICE_SAMPLES:
        return None
    prices = sorted(x.price for x in sample)
    mid = prices[len(prices) // 2] if len(prices) % 2 else (prices[len(prices) // 2 - 1] + prices[len(prices) // 2]) / 2
    if listing.price < mid * LOW:
        side = "lower"
    elif listing.price > mid * HIGH:
        side = "higher"
    else:
        return None
    return {"side": side, "median": mid, "count": len(sample)}


MARKET_MIN = 3


def price_market(listing: Listing) -> dict | None:
    """Prices of similar listings for the «Цены на похожие» strip: neutral facts, no verdict."""
    if listing.direction != Direction.sale or listing.price <= 0:
        return None
    pool = [x for x in repo.find_briefs(direction=Direction.sale, categories_in={listing.category})
            if x.id != listing.id and x.price > 0 and realty.deal(x) == realty.deal(listing)]  # a night ≠ a flat
    words = set(nlp.keywords(nlp.normalize(listing.title)))
    sample = [x for x in pool if words & set(nlp.keywords(nlp.normalize(x.title)))]
    if len(sample) < MARKET_MIN:
        return None
    prices = sorted(float(x.price) for x in sample)[:60]
    n = len(prices)
    mid = prices[n // 2] if n % 2 else (prices[n // 2 - 1] + prices[n // 2]) / 2
    lo, hi = min(prices + [float(listing.price)]), max(prices + [float(listing.price)])
    span = (hi - lo) or 1.0
    pos = lambda p: round(4 + 92 * (p - lo) / span, 2)
    in_city = sum(1 for x in sample if x.city == listing.city)
    cheaper = sum(1 for p in prices if p < float(listing.price))
    return {"count": n, "in_city": in_city, "min": prices[0], "max": prices[-1], "median": mid,
            "dots": [pos(p) for p in prices], "me": pos(float(listing.price)), "mid": pos(mid),
            "cheaper": round(100 * cheaper / n)}
