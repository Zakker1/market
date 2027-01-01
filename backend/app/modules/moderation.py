"""Moderation: automatic checks, the moderator queue, user reports and appeals (ТЗ MOD-001, MOD-002).

Automatic checks only look at what the seller wrote and the numbers; they never invent properties of the item
(MOD-002 acceptance). Each check gives one of three outcomes:
- approve: publish at once;
- review: an unclear case, the listing waits in the moderator queue (status "pending");
- reject: clearly forbidden content (status "rejected"); the owner sees the reason and may edit or appeal.
Every decision and its reasons are stored as a case and in the listing history.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal
from statistics import median
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..core import i18n, notify, realty, repo
from ..core.models import Account, Listing, ListingStatus, ModerationCase
from ..core.rbac import Perm, require

router = APIRouter(prefix="/moderation", tags=["moderation"])

S = ListingStatus
Decision = Literal["approve", "review", "reject"]

# Lists are deliberately short and conservative; real ones are kept by the trust & safety team.
FORBIDDEN = {
    "наркотик": "Запрещённые вещества", "марихуан": "Запрещённые вещества", "спайс": "Запрещённые вещества",
    "есірткі": "Запрещённые вещества",
    "огнестрел": "Оружие", "патрон": "Оружие", "пистолет": "Оружие", "травмат": "Оружие",
    "поддельн": "Поддельные документы и товары", "фальшив": "Поддельные документы и товары",
    "диплом на заказ": "Поддельные документы и товары", "паспорт": "Документы", "куәлік": "Документы",
    "казино": "Азартные игры", "ставки на спорт": "Азартные игры",
}
SUSPICIOUS = {
    "предоплат": "Просьба о предоплате", "алдын ала төлем": "Просьба о предоплате",
    "перевод на карту": "Оплата переводом вне сервиса", "kaspi перевод": "Оплата переводом вне сервиса",
    "каспи перевод": "Оплата переводом вне сервиса", "whatsapp": "Уход из сервиса в мессенджер",
    "ватсап": "Уход из сервиса в мессенджер", "telegram": "Уход из сервиса в мессенджер",
    "телеграм": "Уход из сервиса в мессенджер",
}
PHONE_RE = re.compile(r"(?:\+7|\b8)[\s\-()]*7\d{2}[\s\-()]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}")
LINK_RE = re.compile(r"https?://|www\.|\b[\w-]+\.(?:kz|ru|com|net|org)\b", re.IGNORECASE)
SENSITIVE_CATEGORIES = {"pets": "Животные: отдельные правила публикации"}
CHEAP_FACTOR = Decimal("0.2")  # cheaper than 20% of the category median looks like bait
MIN_PRICE_SAMPLES = 5
REPORTS_TO_HIDE = 3
SIGNIFICANT_FIELDS = {"title", "description", "category"}
REPORT_REASONS = {
    "fraud": "Мошенничество", "forbidden": "Запрещённый товар", "wrong_category": "Не та категория",
    "duplicate": "Дубликат", "sold": "Уже продано", "offensive": "Оскорбительное содержание", "other": "Другое",
}


@dataclass
class CheckResult:
    decision: Decision = "approve"
    reasons: list[str] = field(default_factory=list)

    def flag(self, decision: Decision, reason: str) -> None:
        order = {"approve": 0, "review": 1, "reject": 2}
        if order[decision] > order[self.decision]:
            self.decision = decision
        if reason not in self.reasons:
            self.reasons.append(reason)


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", text.lower())).strip()


def check(listing: Listing) -> CheckResult:
    """Run every automatic rule on a listing and return the strictest outcome with all reasons."""
    result = CheckResult()
    text = _norm(f"{listing.title} {listing.description} {listing.exchange_for or ''}")
    raw = f"{listing.title} {listing.description}"

    for word, reason in FORBIDDEN.items():
        if word in text:
            result.flag("reject", reason)
    for word, reason in SUSPICIOUS.items():
        if word in text:
            result.flag("review", reason)
    if PHONE_RE.search(raw):
        result.flag("review", "Телефон в тексте: контакты показываются только через сервис")
    if LINK_RE.search(raw):
        result.flag("review", "Ссылка в тексте")
    if len(_norm(listing.title)) < 3:
        result.flag("reject", "Слишком короткий заголовок")
    section = next((c.slug for c in repo.category_path(listing.category) if c.slug in SENSITIVE_CATEGORIES), None)
    if section:
        result.flag("review", SENSITIVE_CATEGORIES[section])

    if listing.direction.value == "sale" and listing.price > 0:
        prices = repo.category_prices(listing.category, "sale")
        if listing.category in realty.REALTY:  # a night or a month of rent is not compared with a sale price
            prices = [x.price for x in repo.find_briefs(direction=listing.direction, categories_in={listing.category})
                      if x.price > 0 and realty.deal(x) == realty.deal(listing)]
        if len(prices) >= MIN_PRICE_SAMPLES and listing.price < Decimal(median(prices)) * CHEAP_FACTOR:
            result.flag("review", "Цена намного ниже обычной для категории")

    if listing.owner_id:
        title = _norm(listing.title)
        if any(_norm(t) == title for _, t in repo.owner_titles(listing.owner_id, listing.id)):
            result.flag("review", "Похоже на дубликат вашего объявления")
    return result


STATUS_FOR = {"approve": S.active, "review": S.pending, "reject": S.rejected}


def moderate_new(listing: Listing) -> Listing:
    """Called right after a listing is created: publish, hold for review or reject."""
    result = check(listing)
    status = STATUS_FOR[result.decision]
    if status == S.active:
        return listing
    _record(listing, "auto", result, status)
    if listing.owner_id:
        notify.moderation(listing.owner_id, listing.id, listing.title, result.decision, result.reasons)
    return repo.update_listing(listing.id, None, "moderation", {"status": status},
                               {"decision": result.decision, "reasons": result.reasons})


def moderate_edit(listing: Listing, changed: set[str]) -> Listing:
    """Significant edits are checked again (concept 3.4, ТЗ ADV-003)."""
    if not changed & SIGNIFICANT_FIELDS or listing.status in (S.draft, S.archived):
        return listing
    result = check(listing)
    if result.decision == "approve":
        if listing.status == S.rejected:  # the owner fixed the problem
            repo.resolve_cases(listing.id, "approve", "Исправлено владельцем", None)
            return repo.update_listing(listing.id, None, "moderation", {"status": S.active},
                                       {"decision": "approve", "reasons": ["Исправлено"]})
        return listing
    status = STATUS_FOR[result.decision]
    _record(listing, "auto", result, status)
    return repo.update_listing(listing.id, None, "moderation", {"status": status, "reserved_until": None},
                               {"decision": result.decision, "reasons": result.reasons})


def _record(listing: Listing, kind: str, result: CheckResult, status: ListingStatus) -> None:
    if status == S.rejected:  # decided automatically; kept for the record and for a possible appeal
        repo.open_case(listing.id, kind, result.reasons, status="resolved", decision="reject")
    else:
        repo.open_case(listing.id, kind, result.reasons)


def reasons_for(listing_id: str) -> list[str]:
    """Reasons of the latest decision, shown to the owner of a pending or rejected listing."""
    latest = [c for c in repo.cases(listing_id=listing_id) if c.kind in ("auto", "appeal")]
    return latest[-1].reasons if latest else []


# ---------- reports and appeals ----------

class ReportIn(BaseModel):
    reason: str
    text: str = Field(default="", max_length=1000)


class AppealIn(BaseModel):
    text: str = Field(min_length=10, max_length=2000)


class ResolveIn(BaseModel):
    decision: Literal["approve", "reject", "dismiss"]
    note: str = Field(default="", max_length=1000)


def report(listing: Listing, account: Account, body: ReportIn) -> ModerationCase:
    if body.reason not in REPORT_REASONS:
        raise HTTPException(422, "Неизвестная причина жалобы")
    if listing.owner_id == account.id:
        raise HTTPException(409, "Нельзя пожаловаться на своё объявление")
    if listing.status not in (S.active, S.reserved):
        raise HTTPException(409, "Объявление уже снято или на проверке")
    if repo.cases(listing_id=listing.id, kind="report", reporter_id=account.id, status="open"):
        raise HTTPException(409, "Вы уже пожаловались на это объявление")
    case = repo.open_case(listing.id, "report", [REPORT_REASONS[body.reason]], body.text.strip(), account.id)
    reporters = {c.reporter_id for c in repo.cases(listing_id=listing.id, kind="report", status="open")}
    if len(reporters) >= REPORTS_TO_HIDE:
        # Several independent people complained: hide it until a moderator looks.
        if listing.status != S.pending and listing.owner_id:
            notify.moderation(listing.owner_id, listing.id, listing.title, "hidden")
        repo.update_listing(listing.id, None, "moderation", {"status": S.pending, "reserved_until": None},
                            {"decision": "review", "reasons": [f"{len(reporters)} жалобы от пользователей"]})
    return case


def appeal(listing: Listing, account: Account, body: AppealIn) -> ModerationCase:
    if listing.owner_id != account.id:
        raise HTTPException(403, "Обжаловать можно только своё объявление")
    if listing.status != S.rejected:
        raise HTTPException(409, "Обжаловать можно только отклонённое объявление")
    if repo.cases(listing_id=listing.id, kind="appeal", status="open"):
        raise HTTPException(409, "Апелляция уже на рассмотрении")
    return repo.open_case(listing.id, "appeal", reasons_for(listing.id), body.text.strip(), account.id)


def resolve(case: ModerationCase, body: ResolveIn, moderator: Account) -> ModerationCase:
    """A moderator's decision closes every open case of the listing and sets its status."""
    if case.status != "open":
        raise HTTPException(409, "Кейс уже закрыт")
    listing = repo.listing_by_id(case.listing_id)
    if listing is None:
        raise HTTPException(404, "Объявление не найдено")
    if case.kind == "appeal" and moderator.id in {c.resolver_id for c in repo.cases(listing_id=listing.id, status="resolved")
                                                  if c.decision == "reject"}:
        raise HTTPException(409, "Апелляцию рассматривает другой модератор, не тот, кто отклонил объявление")
    repo.audit(moderator.id, f"moderation.{body.decision}", "listing", listing.id,
               {"case": case.id, "kind": case.kind, "note": body.note})
    if body.decision == "dismiss":  # the report was unfounded: close just this case
        repo.resolve_cases(listing.id, "dismiss", body.note, moderator.id, only_id=case.id)
        if listing.status == S.pending and not repo.cases(listing_id=listing.id, status="open"):
            repo.update_listing(listing.id, moderator.id, "moderation", {"status": S.active},
                                {"decision": "approve", "reasons": ["Жалобы не подтвердились"], "note": body.note})
        return repo.case_by_id(case.id)
    repo.resolve_cases(listing.id, body.decision, body.note, moderator.id)
    status = S.active if body.decision == "approve" else S.rejected
    if listing.status != status:
        reasons = case.reasons if body.decision == "reject" else []
        repo.update_listing(listing.id, moderator.id, "moderation", {"status": status},
                            {"decision": body.decision, "reasons": reasons, "note": body.note})
        if listing.owner_id:
            notify.moderation(listing.owner_id, listing.id, listing.title, body.decision, reasons, body.note)
    return repo.case_by_id(case.id)


# ---------- roles ----------

require_moderator = require(Perm.moderate)


# ---------- endpoints ----------

class QueueItem(BaseModel):
    case: ModerationCase
    listing: Listing


@router.get("/reasons", response_model=dict[str, str])
def report_reasons():
    return {k: i18n.gettext(v) for k, v in REPORT_REASONS.items()}


@router.get("/queue", response_model=list[QueueItem])
def queue(_: Account = Depends(require_moderator)):
    items = []
    for c in repo.cases(status="open"):
        listing = repo.listing_by_id(c.listing_id)
        if listing:
            items.append(QueueItem(case=c, listing=listing))
    return items


@router.post("/cases/{case_id}/resolve", response_model=ModerationCase)
def resolve_case(case_id: int, body: ResolveIn, moderator: Account = Depends(require_moderator)):
    case = repo.case_by_id(case_id)
    if case is None:
        raise HTTPException(404, "Кейс не найден")
    return resolve(case, body, moderator)
