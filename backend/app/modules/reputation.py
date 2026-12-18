"""Public seller profile, levels, confirmed deals, reviews and listing statistics (concept 6, ТЗ PROF, USER-003).

- Level depends only on the number of listings marked sold, never on ratings or complaints.
- A review is allowed only after a safe-deal order the buyer closed with the receipt code (DealRow.by_code).
  A purchase confirmed from the chat still counts as a confirmed sale, but gives no review: anyone can say
  «I bought it», only the code proves the item reached the buyer.
- «Проверенный продавец»: phone confirmed by SMS and identity confirmed through eGov. Free, never sold.
- The average rating and the reviews are published once the seller has three ratings.
- The seller may post one editable reply to a negative review (rating up to 3: the documents leave the
  criterion open, this is the working choice).
- Statistics count unique views per day with a salted hash, so no visitor data is kept or shown.
"""
from __future__ import annotations

import hashlib
from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from ..core import notify, repo
from ..core.config import settings
from ..core.db import (
    AccountRow,
    ConversationRow,
    DealRow,
    FavoriteRow,
    ListingEventRow,
    ListingRow,
    ListingViewRow,
    ReviewRow,
    SessionLocal,
    utcnow,
)
from ..core.models import Account, Listing, ListingStatus
from ..core.rbac import Perm, can, require
from . import identity
from .auth import current_account
from .listings import optional_account

router = APIRouter(tags=["reputation"])

LEVELS = [(500, "Мастер продаж"), (100, "Эксперт продаж"), (50, "Профессиональный продавец"),
          (20, "Опытный продавец"), (5, "Активный продавец"), (1, "Начинающий продавец")]
MIN_RATINGS = 3
NEGATIVE = 3  # a reply is allowed to reviews rated this or lower


def level_for(sales: int) -> str | None:
    return next((name for n, name in LEVELS if sales >= n), None)


class ReviewOut(BaseModel):
    id: int
    rating: int
    text: str
    author_name: str
    listing_title: str
    created_at: datetime
    reply: str = ""
    replied_at: datetime | None = None
    by_code: bool = True  # every published review comes from an order closed with the receipt code


class PublicProfile(BaseModel):
    id: str
    name: str
    city: str
    seller_type: str
    business_verified: bool = False  # ID-003: a staff member checked the documents
    identity_verified: bool = False  # ID-001: only the fact, never the data
    verified_seller: bool = False  # «Проверенный продавец»: phone by SMS + identity via eGov; free
    since: datetime | None = None  # hidden by the person's choice
    level: str | None = None
    sales: int | None = None       # hidden by the person's choice
    confirmed_sales: int = 0
    rating: float | None = None    # shown from three ratings
    ratings_count: int = 0
    reviews: list[ReviewOut] = Field(default_factory=list)
    reply_time: str | None = None  # «обычно отвечает в течение часа»; shown from three dialogs
    seen: str | None = None  # «Был в сети сегодня»: only the day, never the exact time
    active: list[Listing] = Field(default_factory=list)
    sold: list[Listing] = Field(default_factory=list)


REPLY_MIN_DIALOGS = 3


def reply_time(seller_id: str) -> str | None:
    """Typical answer time from the median of recent dialogs (90 days). None while there is too little data."""
    delays, asked = repo.reply_delays(seller_id)
    if asked < REPLY_MIN_DIALOGS:
        return None
    if len(delays) * 2 < asked:  # answers fewer than half of the people who write
        return "Отвечает не на все сообщения"
    delays.sort()
    median = delays[len(delays) // 2]
    for limit, label in ((900, "Обычно отвечает за 15 минут"), (3600, "Обычно отвечает в течение часа"),
                         (3 * 3600, "Обычно отвечает за несколько часов"), (86400, "Обычно отвечает в течение дня")):
        if median <= limit:
            return label
    return "Отвечает реже раза в день"


def seen_label(account_id: str) -> str | None:
    """Coarse on purpose: an exact «online at 14:32» would let others track a person's day."""
    from ..core.db import utcnow

    at = repo.last_seen(account_id)
    if at is None:
        return None
    days = (utcnow().date() - at.date()).days
    if days <= 0:
        return "Был в сети сегодня"
    if days == 1:
        return "Был в сети вчера"
    if days <= 7:
        return "Был в сети на этой неделе"
    if days <= 31:
        return "Был в сети в этом месяце"
    return "Давно не заходил"


def sales_of(seller_id: str) -> tuple[int, int]:
    """Listings marked sold, and purchases confirmed by buyers."""
    with SessionLocal() as s:
        sold = s.scalar(select(func.count()).select_from(ListingRow).where(
            ListingRow.owner_id == seller_id, ListingRow.status == ListingStatus.sold.value)) or 0
        confirmed = s.scalar(select(func.count()).select_from(DealRow).where(DealRow.seller_id == seller_id)) or 0
    return sold, confirmed


def _reviews(s, seller_id: str) -> list[ReviewOut]:
    rows = s.execute(select(ReviewRow, AccountRow.name, ListingRow.title)
                     .join(DealRow, DealRow.id == ReviewRow.deal_id)
                     .join(AccountRow, AccountRow.id == ReviewRow.author_id)
                     .join(ListingRow, ListingRow.id == DealRow.listing_id, isouter=True)
                     .where(ReviewRow.seller_id == seller_id, ReviewRow.hidden.is_(False), DealRow.by_code.is_(True))
                     .order_by(ReviewRow.created_at.desc()).limit(100)).all()
    return [ReviewOut(id=r.id, rating=r.rating, text=r.text, author_name=(name or "Покупатель")[:1] + "…",
                      listing_title=title or "", created_at=r.created_at, reply=r.reply, replied_at=r.replied_at)
            for r, name, title in rows]


def profile(account_id: str) -> PublicProfile:
    acc = repo.account_by_id(account_id)
    if acc is None or acc.blocked:
        raise HTTPException(404, "Профиль не найден")
    sold_count, confirmed = sales_of(acc.id)
    with SessionLocal() as s:
        reviews = _reviews(s, acc.id)
    listings = [x for x in repo.listings_of(acc.id)]
    identity_ok = identity.verified_at(acc.id) is not None
    out = PublicProfile(
        id=acc.id, name=acc.name or "Пользователь", city=acc.city, seller_type=acc.seller_type.value,
        business_verified=acc.business_verified, identity_verified=identity_ok,
        verified_seller=identity_ok and bool(acc.phone),
        since=None if acc.hide_since else acc.created_at, level=level_for(sold_count),
        sales=None if acc.hide_sales else sold_count, confirmed_sales=confirmed, ratings_count=len(reviews),
        active=[x for x in listings if x.status in (ListingStatus.active, ListingStatus.reserved)][:40],
        sold=[x for x in listings if x.status == ListingStatus.sold][:20], reply_time=reply_time(acc.id),
        seen=seen_label(acc.id))
    if len(reviews) >= MIN_RATINGS:
        out.rating = round(sum(r.rating for r in reviews) / len(reviews), 1)
        out.reviews = reviews
    return out


# ---------- deals and reviews ----------

def confirm_purchase(listing_id: str, buyer: Account) -> int:
    listing = repo.listing_by_id(listing_id)
    if listing is None or listing.owner_id is None:
        raise HTTPException(404, "Объявление не найдено")
    if listing.owner_id == buyer.id:
        raise HTTPException(409, "Нельзя подтвердить покупку своего товара")
    if listing.status not in (ListingStatus.reserved, ListingStatus.sold):
        raise HTTPException(409, "Покупку можно подтвердить после резерва или продажи")
    with SessionLocal.begin() as s:
        talked = s.scalar(select(ConversationRow.id).where(ConversationRow.listing_id == listing_id,
                                                           ConversationRow.peer_id == buyer.id,
                                                           ConversationRow.last_message_at.is_not(None)))
        if talked is None:
            raise HTTPException(409, "Покупку подтверждает покупатель, который переписывался с продавцом")
        existing = s.scalar(select(DealRow).where(DealRow.listing_id == listing_id, DealRow.buyer_id == buyer.id))
        if existing:
            return existing.id
        deal = DealRow(listing_id=listing_id, seller_id=listing.owner_id, buyer_id=buyer.id)
        s.add(deal)
        s.flush()
        deal_id = deal.id
    notify.notify(listing.owner_id, "listing", "Покупатель подтвердил покупку", f"«{listing.title}»",
                  f"/listing/{listing_id}")
    return deal_id


def verified_seller(account_id: str) -> bool:
    acc = repo.account_by_id(account_id)
    return bool(acc and acc.phone and identity.verified_at(account_id))


def deal_for(listing_id: str, buyer_id: str) -> tuple[int | None, bool]:
    """The buyer's code-confirmed deal on this listing (the right to a review) and whether it has a review."""
    with SessionLocal() as s:
        deal = s.scalar(select(DealRow).where(DealRow.listing_id == listing_id, DealRow.buyer_id == buyer_id,
                                              DealRow.by_code.is_(True)))
        if deal is None:
            return None, False
        has = s.scalar(select(ReviewRow.id).where(ReviewRow.deal_id == deal.id)) is not None
        return deal.id, has


class ReviewIn(BaseModel):
    rating: int = Field(ge=1, le=5)
    text: str = Field(default="", max_length=1000)


def write_review(listing_id: str, author: Account, body: ReviewIn) -> int:
    with SessionLocal.begin() as s:
        deal = s.scalar(select(DealRow).where(DealRow.listing_id == listing_id, DealRow.buyer_id == author.id))
        if deal is None or not deal.by_code:
            raise HTTPException(403, "Отзыв можно оставить после покупки через Sauda, когда вы ввели код получения")
        row = s.scalar(select(ReviewRow).where(ReviewRow.deal_id == deal.id))
        if row is None:
            row = ReviewRow(deal_id=deal.id, seller_id=deal.seller_id, author_id=author.id, rating=body.rating,
                            text=body.text.strip())
            s.add(row)
        else:  # the author may edit their review
            row.rating, row.text, row.updated_at = body.rating, body.text.strip(), utcnow()
        s.flush()
        rid, seller = row.id, deal.seller_id
    notify.notify(seller, "listing", f"Новый отзыв: {body.rating} из 5", body.text[:200], f"/user/{seller}")
    return rid


class ReplyIn(BaseModel):
    text: str = Field(min_length=2, max_length=1000)


def reply(review_id: int, seller: Account, body: ReplyIn) -> None:
    with SessionLocal.begin() as s:
        row = s.get(ReviewRow, review_id)
        if row is None or row.seller_id != seller.id or row.hidden:
            raise HTTPException(404, "Отзыв не найден")
        if row.rating > NEGATIVE:
            raise HTTPException(409, "Ответить можно на отрицательный отзыв")
        row.reply, row.replied_at = body.text.strip(), utcnow()


def hide_review(review_id: int, moderator: Account, hidden: bool) -> None:
    with SessionLocal.begin() as s:
        row = s.get(ReviewRow, review_id)
        if row is None:
            raise HTTPException(404, "Отзыв не найден")
        row.hidden = hidden
    repo.audit(moderator.id, "review.hide" if hidden else "review.show", "review", str(review_id))


# ---------- statistics ----------

def _viewer(request: Request, account: Account | None) -> str:
    raw = account.id if account else f"{request.client.host if request.client else ''}|{request.headers.get('user-agent', '')}"
    salt = f"{settings.payment_webhook_secret}:{date.today().isoformat()}"  # daily salt: not linkable across days
    return hashlib.sha256(f"{salt}:{raw}".encode()).hexdigest()[:16]


def record_view(listing: Listing, request: Request, account: Account | None) -> None:
    if account is not None and account.id == listing.owner_id:
        return
    if account is not None:
        repo.remember_view(account.id, listing.id)  # USER-002: the person's own history
    key = (listing.id, utcnow().date().isoformat(), _viewer(request, account))
    with SessionLocal.begin() as s:
        if s.get(ListingViewRow, key) is None:
            s.add(ListingViewRow(listing_id=key[0], day=key[1], viewer=key[2]))


class Stats(BaseModel):
    views_total: int
    views_7d: list[tuple[str, int]]
    favorites: int
    watching_price: int
    chats: int
    messages_from_buyers: int
    price_changes: int


def stats(listing_id: str) -> Stats:
    today = utcnow().date()
    days = [date.fromordinal(today.toordinal() - i).isoformat() for i in range(6, -1, -1)]
    with SessionLocal() as s:
        per_day = dict(s.execute(select(ListingViewRow.day, func.count()).where(
            ListingViewRow.listing_id == listing_id, ListingViewRow.day.in_(days)).group_by(ListingViewRow.day)).all())
        total = s.scalar(select(func.count()).select_from(ListingViewRow)
                         .where(ListingViewRow.listing_id == listing_id)) or 0
        favs = s.scalar(select(func.count()).select_from(FavoriteRow).where(FavoriteRow.listing_id == listing_id)) or 0
        watch = s.scalar(select(func.count()).select_from(FavoriteRow).where(
            FavoriteRow.listing_id == listing_id, FavoriteRow.watch)) or 0
        convs = s.scalars(select(ConversationRow).where(ConversationRow.listing_id == listing_id,
                                                        ConversationRow.last_message_at.is_not(None))).all()
        prices = s.scalar(select(func.count()).select_from(ListingEventRow).where(
            ListingEventRow.listing_id == listing_id, ListingEventRow.kind == "price")) or 0
    return Stats(views_total=total, views_7d=[(d, per_day.get(d, 0)) for d in days], favorites=favs,
                 watching_price=watch, chats=len(convs), messages_from_buyers=len(convs), price_changes=prices)


# ---------- API ----------

@router.get("/users/{account_id}", response_model=PublicProfile)
def get_profile(account_id: str):
    return profile(account_id)


@router.post("/listings/{listing_id}/deal", status_code=201)
def post_deal(listing_id: str, account: Account = Depends(current_account)):
    return {"deal_id": confirm_purchase(listing_id, account)}


@router.put("/listings/{listing_id}/review")
def put_review(listing_id: str, body: ReviewIn, account: Account = Depends(current_account)):
    return {"review_id": write_review(listing_id, account, body)}


@router.post("/reviews/{review_id}/reply")
def post_reply(review_id: int, body: ReplyIn, account: Account = Depends(current_account)):
    reply(review_id, account, body)
    return {"ok": True}


class HideIn(BaseModel):
    hidden: bool = True


@router.post("/reviews/{review_id}/hide")
def post_hide(review_id: int, body: HideIn, moderator: Account = Depends(require(Perm.moderate))):
    hide_review(review_id, moderator, body.hidden)
    return {"ok": True}


@router.get("/listings/{listing_id}/stats", response_model=Stats)
def get_stats(listing_id: str, account: Account | None = Depends(optional_account)):
    listing = repo.listing_by_id(listing_id)
    if listing is None or account is None or (listing.owner_id != account.id and not can(account, Perm.listings_manage)):
        raise HTTPException(404, "Объявление не найдено")
    return stats(listing_id)
