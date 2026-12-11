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

from sqlalchemy import delete, or_, select

from . import media
from .db import (
    AccountRow,
    ConversationRow,
    FavoriteRow,
    HiddenListingRow,
    ListingRow,
    MessageRow,
    NotificationRow,
    PaymentRow,
    PhotoRow,
    PushDeviceRow,
    SearchTaskRow,
    SessionLocal,
    SessionRow,
    SmsCodeRow,
    TaskResultRow,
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
            "saved_searches": [_plain(r) for r in s.scalars(select(SearchTaskRow).where(SearchTaskRow.account_id == account_id))],
            "payments": [_plain(r) for r in s.scalars(select(PaymentRow).where(PaymentRow.account_id == account_id))],
            "push_devices": len(s.scalars(select(PushDeviceRow).where(PushDeviceRow.account_id == account_id)).all()),
        }


def erase(account_id: str) -> None:
    keys: list[str] = []
    with SessionLocal.begin() as s:
        acc = s.get(AccountRow, account_id)
        if acc is None:
            return
        s.execute(delete(SmsCodeRow).where(SmsCodeRow.phone == acc.phone))
        for r in s.scalars(select(ListingRow).where(ListingRow.owner_id == account_id)):
            r.seller_name = DELETED_NAME
            if r.status != "archived":
                r.status = "archived"
            for p in s.scalars(select(PhotoRow).where(PhotoRow.listing_id == r.id)):
                keys += [p.key, p.thumb_key]
                s.delete(p)
        tasks = select(SearchTaskRow.id).where(SearchTaskRow.account_id == account_id)
        s.execute(delete(TaskResultRow).where(TaskResultRow.task_id.in_(tasks)))
        for model in (SearchTaskRow, SessionRow, PushDeviceRow, FavoriteRow, NotificationRow, HiddenListingRow):
            s.execute(delete(model).where(model.account_id == account_id))
        acc.phone = ("del" + account_id.replace("-", ""))[:16]
        acc.name, acc.email, acc.notify_prefs = DELETED_NAME, "", None
        acc.blocked, acc.blocked_reason = True, "Аккаунт удалён по просьбе владельца"
        acc.access_until = None
    for key in keys:  # files go after the commit, so a failed transaction never loses photos
        try:
            media.storage.delete(key)
        except Exception:  # noqa: BLE001 - a missing file is fine, the record is gone
            log.warning("photo %s was not deleted from storage", key)
