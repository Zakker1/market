"""Product analytics for staff (ТЗ ADM-003): activity, sign-ups, listings, the bot, support, regions, conversion,
retention and paid features. Only counts leave this module; no visitor is identified.

Activity comes from daily_active (one row per person and day, written when a session is used).
A/B tests are not run yet; `variant(account_id, test)` gives a stable bucket so an experiment can be added
without new storage.
"""
from __future__ import annotations

import hashlib
from datetime import timedelta

from sqlalchemy import distinct, func, select

from .db import (
    AccountRow,
    ConversationRow,
    DailyActiveRow,
    DealRow,
    FeedbackRow,
    ListingEventRow,
    ListingRow,
    OrderRow,
    PaymentRow,
    SearchLogRow,
    SearchTaskRow,
    SessionLocal,
    utcnow,
)
from .repo import _kz_day


def variant(account_id: str, test: str, arms: int = 2) -> int:
    """Stable A/B bucket for a person and a test name."""
    return int(hashlib.sha256(f"{test}:{account_id}".encode()).hexdigest(), 16) % arms


def _pct(a: int, b: int) -> float | None:
    return round(100 * a / b, 1) if b else None


def log_search(q: str, results: int, source: str = "catalog") -> int | None:
    from . import nlp

    # PostgreSQL text cannot hold NUL, and no control character belongs in a search log
    text = "".join(ch for ch in nlp.normalize(q) if ch.isprintable())[:80]
    if not text:
        return None
    with SessionLocal.begin() as s:
        row = SearchLogRow(q=text, results=results, source=source)
        s.add(row)
        s.flush()
        return row.id


def search_clicked(log_id: int) -> None:
    """The first opened result of a search; later clicks keep the first time."""
    with SessionLocal.begin() as s:
        row = s.get(SearchLogRow, log_id)
        if row and row.clicked_at is None and utcnow() - row.at < timedelta(hours=2):
            row.clicked_at = utcnow()


def search_quality(since) -> dict:
    with SessionLocal() as s:
        rows = s.execute(select(SearchLogRow.q, SearchLogRow.results, SearchLogRow.at, SearchLogRow.clicked_at)
                         .where(SearchLogRow.at >= since)).all()
    total = len(rows)
    empty = [r.q for r in rows if r.results == 0]
    waits = sorted((r.clicked_at - r.at).total_seconds() for r in rows if r.clicked_at)
    top_empty: dict[str, int] = {}
    for q in empty:
        top_empty[q] = top_empty.get(q, 0) + 1
    return {
        "searches": total,
        "zero_share": _pct(len(empty), total),
        "click_share": _pct(len(waits), total - len(empty)),
        "time_to_click": round(waits[len(waits) // 2]) if waits else None,  # median, seconds
        "top_empty": sorted(top_empty.items(), key=lambda kv: -kv[1])[:10],
    }


def report(days: int = 30) -> dict:
    now = utcnow()
    today = _kz_day(now)
    since = now - timedelta(days=days)
    day_keys = [(today - timedelta(days=i)).isoformat() for i in range(days - 1, -1, -1)]

    def active(n: int) -> int:
        start = (today - timedelta(days=n - 1)).isoformat()
        return s.scalar(select(func.count(distinct(DailyActiveRow.account_id))).where(DailyActiveRow.day >= start)) or 0

    with SessionLocal() as s:
        per_day = dict(s.execute(select(DailyActiveRow.day, func.count()).where(DailyActiveRow.day >= day_keys[0])
                                 .group_by(DailyActiveRow.day)).all())
        new_ids = list(s.scalars(select(AccountRow.id).where(AccountRow.created_at >= since,
                                                             AccountRow.phone.not_like("del%"))))
        signup_days: dict[str, int] = {}
        for (created,) in s.execute(select(AccountRow.created_at).where(AccountRow.created_at >= since)):
            k = _kz_day(created).isoformat()
            signup_days[k] = signup_days.get(k, 0) + 1
        publishers = set(s.scalars(select(ListingEventRow.actor_id).distinct().where(
            ListingEventRow.kind.in_(("published", "created")), ListingEventRow.at >= since)))
        published = s.scalar(select(func.count()).select_from(ListingEventRow).where(
            ListingEventRow.kind.in_(("published", "created")), ListingEventRow.at >= since)) or 0
        active_listings = s.scalar(select(func.count()).select_from(ListingRow).where(ListingRow.status == "active")) or 0
        tasks_new = s.scalar(select(func.count()).select_from(SearchTaskRow).where(SearchTaskRow.created_at >= since)) or 0
        tasks_active = s.scalar(select(func.count()).select_from(SearchTaskRow).where(SearchTaskRow.active)) or 0
        support = s.scalar(select(func.count()).select_from(FeedbackRow).where(FeedbackRow.at >= since)) or 0
        chats = s.scalar(select(func.count()).select_from(ConversationRow).where(ConversationRow.created_at >= since)) or 0
        deals = s.scalar(select(func.count()).select_from(DealRow).where(DealRow.confirmed_at >= since)) or 0
        # the platform's own income (access, shop, packages, closing fees); money for goods only passes through
        paid = s.execute(select(func.count(), func.coalesce(func.sum(PaymentRow.amount), 0)).where(
            PaymentRow.status == "paid", PaymentRow.plan != "order", PaymentRow.paid_at >= since)).one()
        goods = s.execute(select(func.count(), func.coalesce(func.sum(OrderRow.amount), 0)).where(
            OrderRow.paid_at.is_not(None), OrderRow.paid_at >= since)).one()
        goods_done = s.scalar(select(func.count()).select_from(OrderRow).where(
            OrderRow.status == "completed", OrderRow.completed_at >= since)) or 0
        cities = s.execute(select(ListingRow.city, func.count()).where(ListingRow.status == "active")
                           .group_by(ListingRow.city).order_by(func.count().desc()).limit(8)).all()
        categories = s.execute(select(ListingRow.category, func.count()).where(ListingRow.status == "active")
                               .group_by(ListingRow.category).order_by(func.count().desc()).limit(8)).all()
        # retention: people who signed up 8-30 days ago and came back in the last 7 days
        cohort = set(s.scalars(select(AccountRow.id).where(AccountRow.created_at >= now - timedelta(days=30),
                                                           AccountRow.created_at < now - timedelta(days=7))))
        week_start = (today - timedelta(days=6)).isoformat()
        back = set(s.scalars(select(DailyActiveRow.account_id).distinct().where(DailyActiveRow.day >= week_start)))
        dau, wau, mau = active(1), active(7), active(30)

    return {
        "days": days,
        "dau": dau, "wau": wau, "mau": mau, "stickiness": _pct(dau, mau),
        "activity": [(k, per_day.get(k, 0)) for k in day_keys],
        "signups": len(new_ids), "signups_by_day": [(k, signup_days.get(k, 0)) for k in day_keys],
        "published": published, "active_listings": active_listings,
        "signup_to_listing": _pct(len(set(new_ids) & publishers), len(new_ids)),
        "tasks_new": tasks_new, "tasks_active": tasks_active,
        "support": support,
        "chats": chats, "deals": deals, "chat_to_deal": _pct(deals, chats),
        "payments": paid[0], "revenue": int(paid[1]),
        "orders_paid": goods[0], "orders_turnover": int(goods[1]), "orders_done": goods_done,
        "retention_7d": _pct(len(cohort & back), len(cohort)), "cohort": len(cohort),
        "cities": [tuple(r) for r in cities], "categories": [tuple(r) for r in categories],
        "search": search_quality(since),
    }
