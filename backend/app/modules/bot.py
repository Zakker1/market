"""Bot & Matching module.

Turns a free-text request into search parameters, shows them for confirmation
and classifies matches as full, partial, aggregate or undetermined.

This is a rule-based placeholder for the NLP contour: it understands simple
Russian and Kazakh phrasing so the flow can be demonstrated. The real parser
(model, confidence thresholds, test set) is a separate phase (E).
"""
from __future__ import annotations

import re
from decimal import Decimal

from fastapi import APIRouter, Header
from pydantic import BaseModel

from ..core import repo
from ..core.models import Direction, Listing, ListingStatus, Match, MatchType, SearchTaskParams

router = APIRouter(prefix="/bot", tags=["bot"])

CATEGORY_WORDS = {
    "phones": ["iphone", "айфон", "смартфон", "телефон", "galaxy", "samsung", "xiaomi"],
    "laptops": ["ноутбук", "ноутбуков", "ноутбука", "macbook", "макбук", "thinkpad", "lenovo", "ноутбук"],
    "tv": ["телевизор", "теледидар", "oled", "tv"],
    "gaming": ["ps5", "playstation", "приставк", "xbox", "nintendo", "switch"],
    "audio": ["наушник", "airpods", "колонк", "құлаққап"],
    "appliances": ["стиральн", "холодильник", "пылесос"],
    "furniture": ["диван", "шкаф", "стол", "кресло", "жиһаз"],
    "kids": ["коляск", "детск"],
    "autoparts": ["шин", "диск", "запчаст"],
}

STOP_WORDS = {
    "куплю", "ищу", "нужен", "нужна", "нужно", "нужны", "до", "за", "в", "во", "на", "и", "или", "с",
    "для", "от", "штук", "шт", "тенге", "тг", "₸", "млн", "тыс", "сатып", "аламын", "керек", "іздеймін",
    "дейін", "бюджет", "можно", "хорошем", "состоянии", "городе", "по", "казахстану", "всему",
}


def _number(raw: str) -> Decimal:
    return Decimal(raw.replace(" ", "").replace(" ", "").replace(",", "."))


def parse_request(text: str) -> SearchTaskParams:
    low = text.lower()
    params = SearchTaskParams(text=text)

    for slug, words in CATEGORY_WORDS.items():
        if any(w in low for w in words):
            params.category = slug
            break

    m = re.search(r"(\d+)\s*(?:шт|штук|ноутбук|телефон|смартфон|дана|единиц)", low)
    if m:
        params.quantity = max(1, int(m.group(1)))

    m = re.search(r"(?:до|бюджет|за|дейін)\s*([\d\s .,]+)\s*(млн|тыс)?", low)
    if not m:
        m = re.search(r"([\d\s .,]+)\s*(млн|тыс)?\s*(?:₸|тг|тенге|теңге)?\s*дейін", low)
    if m and m.group(1).strip(" .,"):
        value = _number(m.group(1).strip(" .,"))
        mult = {"млн": 1_000_000, "тыс": 1_000}.get(m.group(2) or "", 1)
        params.budget_max = value * mult

    for city in repo.CITIES:
        if city.lower()[:5] in low:
            params.city = city
            break

    if "нов" in low or "жаңа" in low:
        from ..core.models import Condition
        params.condition = Condition.new

    tokens = re.findall(r"[a-zа-яёәғқңөұүһі0-9]+", low)
    params.keywords = [
        t for t in tokens
        if t not in STOP_WORDS and not t.isdigit() and len(t) > 2
        and not any(t.startswith(c.lower()[:5]) for c in repo.CITIES)
    ][:6]
    return params


def _score(listing: Listing, keywords: list[str]) -> float:
    if not keywords:
        return 0.0
    hay = " ".join([listing.title, *listing.attributes.values()]).lower()
    hits = sum(1 for k in keywords if k[:5] in hay)
    return hits / len(keywords)


def find_matches(p: SearchTaskParams) -> list[Match]:
    pool = repo.find_listings(direction=Direction.sale, statuses=(ListingStatus.active,),
                              categories_in=repo.child_slugs(p.category) if p.category else None)
    if p.city:
        pool = [x for x in pool if x.city == p.city] or pool
    scored = sorted(((x, _score(x, p.keywords)) for x in pool), key=lambda t: -t[1])
    relevant = [(x, s) for x, s in scored if s >= 0.34 or (p.category and not p.keywords)]

    # Budget is for the whole batch when quantity > 1, otherwise for one item.
    def fits(total: Decimal) -> bool:
        return p.budget_max is None or total <= p.budget_max

    matches: list[Match] = []
    used: set[str] = set()
    for x, s in relevant:
        total = x.price * p.quantity
        if x.quantity >= p.quantity and fits(total):
            matches.append(Match(type=MatchType.full, listings=[x], total_quantity=p.quantity,
                                 total_price=total, confidence=round(0.6 + 0.4 * s, 2),
                                 reason="Все указанные критерии совпадают"))
            used.add(x.id)

    if p.quantity > 1 and not matches:
        batch, have, total = [], 0, Decimal(0)
        for x, _ in sorted(relevant, key=lambda t: t[0].price):
            take = min(x.quantity, p.quantity - have)
            batch.append(x)
            have += take
            total += x.price * take
            if have >= p.quantity:
                break
        if len(batch) > 1 and have >= p.quantity and fits(total):
            matches.append(Match(type=MatchType.aggregate, listings=batch, total_quantity=have,
                                 total_price=total, confidence=0.7,
                                 reason=f"Партия собрана из {len(batch)} объявлений"))
            used.update(x.id for x in batch)

    for x, s in relevant:
        if x.id in used:
            continue
        gaps = []
        if x.quantity < p.quantity:
            gaps.append(f"в наличии {x.quantity} из {p.quantity}")
        if not fits(x.price * min(p.quantity, x.quantity)):
            over = x.price * min(p.quantity, x.quantity) - (p.budget_max or 0)
            gaps.append(f"дороже бюджета на {over:,.0f} ₸".replace(",", " "))
        kind = MatchType.partial if s >= 0.5 else MatchType.undetermined
        reason = "Отклонения: " + ", ".join(gaps) if gaps else "Совпадают не все характеристики"
        if kind == MatchType.undetermined:
            reason = "Недостаточно данных для точной оценки"
        matches.append(Match(type=kind, listings=[x], total_quantity=min(x.quantity, p.quantity),
                             total_price=x.price * min(x.quantity, p.quantity),
                             confidence=round(0.3 + 0.4 * s, 2), reason=reason))
    order = [MatchType.full, MatchType.aggregate, MatchType.partial, MatchType.undetermined]
    matches.sort(key=lambda m: (order.index(m.type), -m.confidence))
    return matches[:8]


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
