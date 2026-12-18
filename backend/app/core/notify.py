"""Notifications: one record in the app, copies by push, SMS and email per the person's settings.

notify() stores the notification and hands delivery to a background thread, so a slow provider never
slows the request. A dedup key keeps one unread notification per subject (one per dialog, not per
message) and does not push again while it is unread.
"""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from sqlalchemy import func, select, update

from . import channels
from .config import settings
from .db import AccountRow, NotificationRow, PushDeviceRow, SessionLocal, utcnow
from .models import Notification

log = logging.getLogger("sauda.notify")
_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="notify")

# Kinds people can tune, with default channels. SMS costs money, so it is on only where it matters.
# Telegram is free and works without a domain, so it is on wherever the person linked the bot (ADR-0005).
KINDS: dict[str, tuple[str, dict[str, bool]]] = {
    "chat": ("Новые сообщения", {"push": True, "telegram": True, "sms": False, "email": False}),
    "moderation": ("Решения модерации", {"push": True, "telegram": True, "sms": False, "email": True}),
    "order": ("Покупки и продажи: оплата, отправка, получение", {"push": True, "telegram": True, "sms": False,
                                                                 "email": True}),
    "listing": ("Резерв и срок объявлений", {"push": True, "telegram": True, "sms": False, "email": False}),
    "price": ("Цены в избранном", {"push": True, "telegram": True, "sms": False, "email": False}),
    "search": ("Новые совпадения по поиску", {"push": True, "telegram": True, "sms": False, "email": False}),
    "shop": ("Новое в магазинах, на которые вы подписаны", {"push": True, "telegram": True, "sms": False, "email": False}),
    "digest": ("Сводка за неделю: что подешевело", {"push": False, "telegram": True, "sms": False, "email": True}),
}
CHANNELS = {"push": "Push и браузер", "telegram": "Telegram", "sms": "SMS", "email": "Email"}
KEEP = timedelta(days=90)


def prefs_of(raw: dict | None) -> dict[str, dict[str, bool]]:
    raw = raw or {}
    return {k: {c: bool(raw.get(k, {}).get(c, default[c])) for c in CHANNELS} for k, (_, default) in KINDS.items()}


def notify(account_id: str, kind: str, title: str, body: str = "", link: str = "",
           dedup_key: str | None = None) -> int | None:
    """Store a notification and send its copies. Returns its id, or None when it only refreshed one."""
    assert kind in KINDS, kind
    with SessionLocal.begin() as s:
        if dedup_key:
            existing = s.scalars(select(NotificationRow).where(
                NotificationRow.account_id == account_id, NotificationRow.dedup_key == dedup_key,
                NotificationRow.read_at.is_(None))).first()
            if existing:
                existing.title, existing.body, existing.created_at = title, body[:300], utcnow()
                return None
        row = NotificationRow(account_id=account_id, kind=kind, title=title[:120], body=body[:300],
                              link=link[:200], dedup_key=dedup_key)
        s.add(row)
        s.flush()
        nid = row.id
    job = (account_id, kind, title, body, link)
    if settings.notify_async:
        _pool.submit(_deliver_safely, *job)
    else:
        _deliver_safely(*job)
    return nid


def _deliver_safely(*job) -> None:
    try:
        deliver(*job)
    except Exception:  # a provider failure must never break the action that caused it
        log.exception("notification delivery failed")


def deliver(account_id: str, kind: str, title: str, body: str, link: str) -> None:
    with SessionLocal() as s:
        acc = s.get(AccountRow, account_id)
        if acc is None or acc.blocked:
            return
        tokens = s.scalars(select(PushDeviceRow.token).where(PushDeviceRow.account_id == account_id)).all()
        phone, email, prefs = acc.phone, acc.email, prefs_of(acc.notify_prefs)[kind]
    url = settings.public_url.rstrip("/") + link if link.startswith("/") else link
    if prefs["push"] and tokens:
        dead = channels.push.send(list(tokens), title, body, {"link": link})
        if dead:
            remove_devices(dead)
    if prefs["push"]:
        from . import webpush

        webpush.send(account_id, title, body, link)
    if prefs["telegram"] and settings.telegram_bot_token:
        from . import otp

        chat = otp.telegram_chat(phone)
        if chat:
            try:
                otp.bot_api("sendMessage", chat_id=chat, text=f"{title}\n{body}\n{url}".strip()[:1000],
                            disable_web_page_preview=True)
            except Exception:  # noqa: BLE001 - Telegram down or the person blocked the bot
                log.warning("telegram notification failed for %s", account_id)
    if prefs["sms"]:
        channels.sms.send(phone, f"{settings.app_name}: {title}. {url}"[:300])
    if prefs["email"] and email:
        channels.email.send(email, title, f"{body}\n\n{url}")


# ---------- storage for the API ----------

def _model(r: NotificationRow) -> Notification:
    return Notification(id=r.id, kind=r.kind, title=r.title, body=r.body, link=r.link, created_at=r.created_at,
                        read_at=r.read_at)


def list_for(account_id: str, limit: int = 100) -> list[Notification]:
    with SessionLocal.begin() as s:
        s.execute(NotificationRow.__table__.delete().where(NotificationRow.created_at < utcnow() - KEEP))
        rows = s.scalars(select(NotificationRow).where(NotificationRow.account_id == account_id)
                         .order_by(NotificationRow.created_at.desc()).limit(limit)).all()
        return [_model(r) for r in rows]


def unread_count(account_id: str) -> int:
    with SessionLocal() as s:
        return s.scalar(select(func.count()).select_from(NotificationRow).where(
            NotificationRow.account_id == account_id, NotificationRow.read_at.is_(None))) or 0


def mark_read(account_id: str, ids: list[int] | None = None) -> None:
    q = update(NotificationRow).where(NotificationRow.account_id == account_id, NotificationRow.read_at.is_(None))
    if ids is not None:
        q = q.where(NotificationRow.id.in_(ids))
    with SessionLocal.begin() as s:
        s.execute(q.values(read_at=utcnow()))


def mark_read_by_key(account_id: str, dedup_key: str) -> None:
    with SessionLocal.begin() as s:
        s.execute(update(NotificationRow).where(
            NotificationRow.account_id == account_id, NotificationRow.dedup_key == dedup_key,
            NotificationRow.read_at.is_(None)).values(read_at=utcnow()))


def get_settings(account_id: str) -> tuple[dict, str]:
    with SessionLocal() as s:
        acc = s.get(AccountRow, account_id)
        return prefs_of(acc.notify_prefs), acc.email or ""


def save_settings(account_id: str, prefs: dict, email: str | None = None) -> None:
    with SessionLocal.begin() as s:
        acc = s.get(AccountRow, account_id)
        acc.notify_prefs = prefs_of(prefs)
        if email is not None and email.lower() != (acc.email or "").lower():
            if acc.email_verified and acc.email:
                return  # a confirmed address changes only with codes to both addresses (/account/email, AUTH-004)
            acc.email = email


def add_device(account_id: str, token: str, platform: str) -> None:
    with SessionLocal.begin() as s:
        row = s.get(PushDeviceRow, token)
        if row is None:
            s.add(PushDeviceRow(token=token, account_id=account_id, platform=platform))
        else:  # the same phone signed in to another account
            row.account_id, row.platform = account_id, platform


def remove_devices(tokens: list[str], account_id: str | None = None) -> None:
    q = PushDeviceRow.__table__.delete().where(PushDeviceRow.token.in_(tokens))
    if account_id:
        q = q.where(PushDeviceRow.account_id == account_id)
    with SessionLocal.begin() as s:
        s.execute(q)


# ---------- events from other modules ----------

def chat_message(recipient_id: str, conversation_id: int, sender_name: str, text: str, listing_title: str) -> None:
    notify(recipient_id, "chat", f"{sender_name or 'Пользователь'}: {listing_title}"[:120], text[:200],
           f"/chats/{conversation_id}", dedup_key=f"chat:{conversation_id}")


MODERATION_TEXT = {
    "approve": "Объявление прошло проверку и опубликовано",
    "reject": "Объявление отклонено модератором",
    "review": "Объявление отправлено на проверку",
    "hidden": "Объявление скрыто после жалоб и ждёт проверки",
}


def moderation(owner_id: str, listing_id: str, listing_title: str, decision: str, reasons: list[str] | None = None,
               note: str = "") -> None:
    details = "; ".join([*(reasons or []), note] if note else (reasons or []))
    notify(owner_id, "moderation", MODERATION_TEXT[decision], f"«{listing_title}». {details}".strip(),
           f"/listing/{listing_id}")


def price_drop(watchers: list[str], listing_id: str, title: str, old, new) -> None:
    for account_id in watchers:
        notify(account_id, "price", f"Цена снижена: {title}"[:120], f"Было {_money(old)}, стало {_money(new)}",
               f"/listing/{listing_id}", dedup_key=f"price:{listing_id}")


def _money(v) -> str:
    return f"{int(v):,}".replace(",", " ") + " ₸"


def listing_expired(owner_id: str, listing_id: str, title: str, kind: str) -> None:
    text = ("Резерв закончился, объявление снова активно" if kind == "reserve_expired"
            else "Срок запроса истёк, он перенесён в архив")
    notify(owner_id, "listing", text, f"«{title}»", f"/listing/{listing_id}")
