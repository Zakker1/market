"""«Для вас»: a home feed built from what the person looked at and saved (gap list, 18.12.2026).

Honest by design (concept: no VIP, no paid boosts):
- interests come only from the person's own signals: their view history (USER-002, 90 days), their favourites,
  and for a guest the listing ids kept on the device (guest hearts and recently opened listings);
- money never enters: there is no field a seller could pay for, and views or hearts of OTHER people do not count;
- inside an interest the order is plain freshness from the first publication (ranking.fresh_dates), so a re-post
  does not climb; inactive sellers go last, as everywhere;
- every card says why it is there («вы смотрели „Смартфоны“»).
"""
from __future__ import annotations

from decimal import Decimal
from statistics import median

from fastapi import APIRouter, Header, Query
from pydantic import BaseModel

from ..core import i18n, repo
from ..core.db import utcnow
from ..core.i18n import gettext as _
from ..core.models import Direction, Listing
from .search import search_briefs

router = APIRouter(prefix="/feed", tags=["feed"])

VIEW_W, FAV_W = 1.0, 3.0
RECENT = 10
MAX_SEEDS = 60
TOP_CATEGORIES = 4


class Interest(BaseModel):
    category: str
    name: str
    weight: float
    source: str  # "fav" or "view": what produced most of the weight, for the explanation


class FeedItem(BaseModel):
    listing: Listing
    why: str  # in the request's language, for the site
    reason: str = "fresh"  # view | fav | fresh: the app builds its own text from these
    category: str | None = None  # the interest that brought it
    same_price: bool = False


class Feed(BaseModel):
    items: list[FeedItem]  # «Может понравиться»: new listings in the person's interests
    recent: list[Listing] = []  # «Вы недавно смотрели»: still on sale, newest view first
    interests: list[Interest]
    personal: bool  # False: nothing to go on yet, the feed is just the freshest listings


def _signals(account_id: str | None, seed_ids: list[str], seen_ids: list[str] | None = None
             ) -> list[tuple[Listing, float, str]]:
    """(listing, weight, source). A recent view weighs more than an old one; a favourite weighs most.
    `seed_ids`: a guest's hearts, `seen_ids`: a guest's last opened listings (both kept on the device)."""
    out: list[tuple[Listing, float, str]] = []
    now = utcnow()
    if account_id:
        for at, x in repo.view_history(account_id)[:100]:
            days = max(0.0, (now - at).total_seconds() / 86400)
            out.append((x, VIEW_W * (0.5 if days > 30 else 1.0), "view"))
        for f in repo.favorites_of(account_id)[:100]:
            if f.listing:
                out.append((f.listing, FAV_W, "fav"))
    for ids, w, src in ((seen_ids or [], VIEW_W, "view"), (seed_ids, FAV_W, "fav")):
        for lid in list(dict.fromkeys(s for s in ids if s and len(s) <= 32))[:MAX_SEEDS]:
            x = repo.listing_by_id(lid)
            if x and x.status.value in ("active", "reserved", "sold"):
                out.append((x, w, src))
    return out


def interests(signals: list[tuple[Listing, float, str]]) -> tuple[list[Interest], dict[str, Decimal]]:
    """Top categories by weight, and the median price the person looked at in each."""
    weight: dict[str, float] = {}
    by_src: dict[str, dict[str, float]] = {}
    prices: dict[str, list[Decimal]] = {}
    for x, w, src in signals:
        weight[x.category] = weight.get(x.category, 0) + w
        by_src.setdefault(x.category, {}).setdefault(src, 0)
        by_src[x.category][src] += w
        if x.price > 0:
            prices.setdefault(x.category, []).append(x.price)
    top = sorted(weight, key=lambda c: -weight[c])[:TOP_CATEGORIES]
    out = []
    for slug in top:
        cat = repo.category_by_slug(slug)
        src = max(by_src[slug], key=lambda s: by_src[slug][s])
        out.append(Interest(category=slug, name=cat.name if cat else slug, weight=round(weight[slug], 2), source=src))
    return out, {c: Decimal(median(p)) for c, p in prices.items() if c in top}


def _why(interest: Interest, near_price: bool, lang_name: str) -> str:
    base = (_("похоже на ваше избранное") if interest.source == "fav" else _("вы смотрели")) + f" «{lang_name}»"
    return base + (", " + _("в той же цене") if near_price else "")


def build(account_id: str | None, seed_ids: list[str] | None = None, *, limit: int = 10,
          name_of=lambda c: c.name, seen_ids: list[str] | None = None) -> Feed:
    sig = _signals(account_id, seed_ids or [], seen_ids)
    picked, prices = interests(sig)
    seen = {x.id for x, _w, _s in sig}
    uniq: dict[str, Listing] = {}
    for x, _w, src in sig:  # views come newest first
        if src == "view":
            uniq.setdefault(x.id, x)
    recent = [x for x in uniq.values() if x.status.value in ("active", "reserved")
              and not (account_id and x.owner_id == account_id)][:RECENT]
    fresh_all = search_briefs(direction=Direction.sale)  # the chosen ones are loaded in full at the end
    if not picked:
        return Feed(items=[FeedItem(listing=x, why=_("свежие объявления")) for x in repo.hydrate(fresh_all[:limit])],
                    interests=[], personal=False)
    pools: list[list[tuple[repo.Brief, dict]]] = []
    for it in picked:
        slugs = repo.child_slugs(it.category)
        mid = prices.get(it.category)
        cat = repo.category_by_slug(it.category)
        label = name_of(cat) if cat else it.name
        pool = []
        for x in fresh_all:  # already in honest order: freshness from the first publication, stale sellers last
            if x.category not in slugs or x.id in seen or (account_id and x.owner_id == account_id):
                continue
            near = bool(mid) and mid / 2 <= x.price <= mid * 2
            pool.append((x, {"why": _why(it, near, label), "reason": it.source, "category": it.category,
                             "same_price": near}))
        pools.append(pool)
    # Share of each interest follows its weight, the order inside follows freshness: a weighted round-robin.
    total = sum(i.weight for i in picked)
    quota = [max(1, round(limit * i.weight / total)) for i in picked]
    items: list[tuple[repo.Brief, dict]] = []
    used: set[str] = set()
    while len(items) < limit and any(pools):
        for n, pool in enumerate(pools):
            take = quota[n]
            while take and pool and len(items) < limit:
                f = pool.pop(0)
                if f[0].id in used:
                    continue
                items.append(f)
                used.add(f[0].id)
                take -= 1
    if len(items) < limit:  # not enough in the person's categories: fill with the freshest others
        for x in fresh_all:
            if len(items) >= limit:
                break
            if x.id not in used and x.id not in seen and not (account_id and x.owner_id == account_id):
                items.append((x, {"why": _("свежие объявления")}))
                used.add(x.id)
    full = {x.id: x for x in repo.hydrate([b for b, _about in items])}
    return Feed(items=[FeedItem(listing=full[b.id], **about) for b, about in items if b.id in full], recent=recent, interests=picked, personal=True)


def category_name(c) -> str:
    return c.name_kk if i18n.current() == "kk" and c.name_kk else c.name


@router.get("/for-you", response_model=Feed)
def for_you(authorization: str = Header(default=""),
            seed: list[str] = Query(default_factory=list, max_length=MAX_SEEDS,
                                    description="Гость: id избранного с устройства"),
            seen: list[str] = Query(default_factory=list, max_length=MAX_SEEDS,
                                    description="Гость: id недавно открытых объявлений с устройства, новые первыми"),
            limit: int = Query(10, ge=1, le=40)):
    """«Для вас»: по истории просмотров и избранному; платного продвижения нет."""
    account = None
    if authorization.startswith("Bearer "):
        account = repo.account_for_token(authorization[7:])
    return build(account.id if account else None, seed, limit=limit, name_of=category_name, seen_ids=seen)
