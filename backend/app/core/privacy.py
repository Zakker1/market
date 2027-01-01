"""Personal data: export everything we hold about a person, and erase an account on their request.

Erasure keeps records other people or the law rely on, but cuts them off from the person:
- the account row stays (chats, deals and payments point to it) with phone, name and e-mail replaced;
- listings are archived and lose the seller's name; photos of those listings are deleted from storage;
- sessions, push devices, favourites, notifications, saved searches and hidden listings are deleted;
- messages stay for the other side of the conversation, shown from a deleted user;
- payments stay: accounting records must be kept, they hold no card data.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from sqlalchemy import delete, or_, select

from . import media
from .db import (
    AccountRow,
    ConfirmCodeRow,
    ConversationRow,
    FavoriteRow,
    HiddenListingRow,
    IdentityCheckRow,
    ListingRow,
    MessageRow,
    NotificationRow,
    OrderRow,
    PaymentRow,
    PhotoRow,
    PushDeviceRow,
    SearchTaskRow,
    SessionLocal,
    SessionRow,
    ShopFollowRow,
    ShopRow,
    SmsCodeRow,
    TaskResultRow,
    TelegramLinkRow,
    ViewHistoryRow,
    WebPushRow,
    utcnow,
)

log = logging.getLogger("sauda.privacy")
DELETED_NAME = "Удалённый пользователь"


def _plain(row) -> dict:
    out = {}
    for col in row.__table__.columns:
        value = getattr(row, col.key)
        out[col.key] = value.isoformat() if hasattr(value, "isoformat") else (
            str(value) if value is not None and not isinstance(value, (int, float, bool, str, list, dict)) else value)
    return out


def export(account_id: str) -> dict:
    """Everything stored about the account, as plain JSON-ready data (the right to access one's data)."""
    with SessionLocal() as s:
        acc = s.get(AccountRow, account_id)
        listings = s.scalars(select(ListingRow).where(ListingRow.owner_id == account_id)).all()
        convs = s.scalars(select(ConversationRow).where(
            or_(ConversationRow.owner_id == account_id, ConversationRow.peer_id == account_id))).all()
        return {
            "account": _plain(acc),
            "listings": [_plain(r) for r in listings],
            "favorites": [r.listing_id for r in s.scalars(select(FavoriteRow).where(FavoriteRow.account_id == account_id))],
            "messages_sent": [_plain(r) for r in s.scalars(select(MessageRow).where(MessageRow.sender_id == account_id))],
            "conversations": [c.id for c in convs],
            "view_history": [_plain(r) for r in s.scalars(select(ViewHistoryRow).where(ViewHistoryRow.account_id == account_id))],
            "saved_searches": [_plain(r) for r in s.scalars(select(SearchTaskRow).where(SearchTaskRow.account_id == account_id))],
            "payments": [_plain(r) for r in s.scalars(select(PaymentRow).where(PaymentRow.account_id == account_id))],
            "identity_checks": [_plain(r) for r in s.scalars(select(IdentityCheckRow).where(IdentityCheckRow.account_id == account_id))],
            "push_devices": len(s.scalars(select(PushDeviceRow).where(PushDeviceRow.account_id == account_id)).all()),
        }


def erase(account_id: str) -> None:
    keys: list[str] = []
    with SessionLocal.begin() as s:
        acc = s.get(AccountRow, account_id)
        if acc is None:
            return
        s.execute(delete(SmsCodeRow).where(SmsCodeRow.phone == acc.phone))
        s.execute(delete(TelegramLinkRow).where(TelegramLinkRow.phone == acc.phone))
        s.execute(delete(ConfirmCodeRow).where(ConfirmCodeRow.key.like(f"%:{account_id}")))
        for r in s.scalars(select(ListingRow).where(ListingRow.owner_id == account_id)):
            r.seller_name = DELETED_NAME
            if r.status != "archived":
                r.status = "archived"
            for p in s.scalars(select(PhotoRow).where(PhotoRow.listing_id == r.id)):
                keys += [p.key, p.thumb_key]
                s.delete(p)
        tasks = select(SearchTaskRow.id).where(SearchTaskRow.account_id == account_id)
        s.execute(delete(TaskResultRow).where(TaskResultRow.task_id.in_(tasks)))
        for model in (SearchTaskRow, SessionRow, PushDeviceRow, WebPushRow, FavoriteRow, NotificationRow, HiddenListingRow,
                      ViewHistoryRow, IdentityCheckRow):
            s.execute(delete(model).where(model.account_id == account_id))
        s.execute(delete(ShopFollowRow).where((ShopFollowRow.account_id == account_id) | (ShopFollowRow.shop_id == account_id)))
        s.execute(delete(ShopRow).where(ShopRow.account_id == account_id))
        for o in s.scalars(select(OrderRow).where(OrderRow.buyer_id == account_id)):
            o.recipient_name = o.point_address = ""
        acc.phone = ("del" + account_id.replace("-", ""))[:16]
        acc.name, acc.email, acc.notify_prefs = DELETED_NAME, "", None
        acc.blocked, acc.blocked_reason = True, "Аккаунт удалён по просьбе владельца"
        acc.access_until = None
        acc.identity_verified_at = None
    for key in keys:  # files go after the commit, so a failed transaction never loses photos
        try:
            media.storage.delete(key)
        except Exception:  # noqa: BLE001 - a missing file is fine, the record is gone
            log.warning("photo %s was not deleted from storage", key)


# ---------- deactivation and delayed deletion (ТЗ section 16) ----------

ERASE_DELAY = timedelta(days=30)


def deactivate(account_id: str, *, erase_later: bool = False) -> None:
    """Hide the listings and pause saved searches; with erase_later=True the account is erased after 30 days
    unless the owner signs in before then. All sessions end."""
    with SessionLocal.begin() as s:
        acc = s.get(AccountRow, account_id)
        acc.deactivated = True
        acc.delete_after = utcnow() + ERASE_DELAY if erase_later else None
        s.execute(delete(SessionRow).where(SessionRow.account_id == account_id))


def reactivate(account_id: str) -> bool:
    """Signing in again cancels deactivation and a scheduled deletion. True if something was cancelled."""
    with SessionLocal.begin() as s:
        acc = s.get(AccountRow, account_id)
        if acc is None or not (acc.deactivated or acc.delete_after):
            return False
        acc.deactivated, acc.delete_after = False, None
        return True


def erase_due() -> int:
    """Erase accounts whose 30 days have passed. Called by the background loop."""
    with SessionLocal() as s:
        due = list(s.scalars(select(AccountRow.id).where(AccountRow.delete_after.is_not(None),
                                                          AccountRow.delete_after <= utcnow())))
    for account_id in due:
        erase(account_id)
        with SessionLocal.begin() as s:
            s.get(AccountRow, account_id).delete_after = None
    return len(due)


def export_zip(account_id: str) -> bytes:
    """ТЗ 16: the export as a ZIP: data.json for machines and a readable page that prints to PDF."""
    import html
    import io
    import json
    import zipfile

    from . import legal

    data = export(account_id)
    data["consents"] = legal.history(account_id)
    text = json.dumps(data, ensure_ascii=False, indent=2, default=str)
    acc = data.get("account", {})
    rows = "".join(f"<tr><th>{html.escape(str(k))}</th><td>{html.escape(str(v))}</td></tr>" for k, v in acc.items())
    counts = "".join(f"<li>{html.escape(k)}: {len(v) if isinstance(v, list) else html.escape(str(v))}</li>"
                     for k, v in data.items() if k != "account")
    page = (f"<!doctype html><meta charset='utf-8'><title>Мои данные</title>"
            f"<style>body{{font:15px system-ui;margin:32px;max-width:860px}}th{{text-align:left;padding-right:16px}}"
            f"td,th{{border-bottom:1px solid #ddd;padding:6px 0}}</style>"
            f"<h1>Данные аккаунта</h1><p>Выгрузка от {html.escape(str(utcnow())[:16])} UTC. "
            f"Чтобы сохранить в PDF, откройте файл в браузере и выберите «Печать» → «Сохранить как PDF».</p>"
            f"<h2>Профиль</h2><table>{rows}</table><h2>Что ещё в архиве</h2><ul>{counts}</ul>"
            f"<p>Все записи целиком — в файле data.json.</p>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("data.json", text)
        z.writestr("Мои данные.html", page)
    return buf.getvalue()

