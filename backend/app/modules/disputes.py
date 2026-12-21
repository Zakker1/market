"""Disputes on safe-deal orders: «Проблема с заказом» (ADR-0016).

1. The buyer presses «Проблема с заказом» on a paid or shipped order and picks a reason. The order becomes
   `disputed`: the money stays frozen, the 14-day auto-close does not apply.
2. The buyer and the seller write in the dispute (what happened, track number, what they offer). The moderator
   sees everything and can ask questions there too.
3. The buyer may withdraw the complaint: the order goes back to where it was.
4. A moderator decides: refund (all money back, the listing returns to sale), release (the money goes to the
   seller, the listing is sold) or partial (part back to the buyer, the rest to the seller). A moderator who is
   a side of the deal cannot decide it. Every step notifies both sides and is written to the audit log.
A decision gives no review: a review needs the receipt code.
"""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..core import notify, repo
from ..core.db import AccountRow, DisputeMessageRow, DisputeRow, OrderRow, SessionLocal, utcnow
from ..core.models import Account, ListingStatus
from ..core.rbac import Perm, can, require
from .auth import current_account

router = APIRouter(tags=["disputes"])

REASONS = {"not_received": "Товар не пришёл", "not_as_described": "Не соответствует описанию",
           "damaged": "Товар повреждён", "incomplete": "Не хватает комплектации", "other": "Другое"}
DECISIONS = {"refund": "Деньги возвращены покупателю", "release": "Деньги переведены продавцу",
             "partial": "Часть денег возвращена покупателю"}
STATUS_NAMES = {"open": "Ждём ответа продавца", "answered": "Продавец ответил, решает модератор",
                "resolved": "Решён", "withdrawn": "Отозван покупателем"}
MAX_MESSAGES = 50


class MessageOut(BaseModel):
    role: str
    text: str
    at: datetime


class DisputeOut(BaseModel):
    id: int
    order_id: str
    title: str
    amount: int
    reason: str
    reason_name: str
    text: str
    status: str
    status_name: str
    decision: str = ""
    decision_name: str = ""
    refund_amount: int = 0
    decision_note: str = ""
    created_at: datetime
    decided_at: datetime | None = None
    role: str  # buyer | seller | moderator
    buyer_id: str
    seller_id: str
    messages: list[MessageOut] = Field(default_factory=list)
    can_write: bool = False
    can_withdraw: bool = False
    can_decide: bool = False


def _out(s, d: DisputeRow, order: OrderRow, account: Account) -> DisputeOut:
    role = "buyer" if account.id == d.buyer_id else "seller" if account.id == d.seller_id else "moderator"
    live = d.status in ("open", "answered")
    msgs = s.scalars(select(DisputeMessageRow).where(DisputeMessageRow.dispute_id == d.id)
                     .order_by(DisputeMessageRow.at, DisputeMessageRow.id)).all()
    return DisputeOut(id=d.id, order_id=d.order_id, title=order.title, amount=order.amount, reason=d.reason,
                      reason_name=REASONS.get(d.reason, d.reason), text=d.text, status=d.status,
                      status_name=STATUS_NAMES[d.status], decision=d.decision,
                      decision_name=DECISIONS.get(d.decision, ""), refund_amount=d.refund_amount,
                      decision_note=d.decision_note, created_at=d.created_at, decided_at=d.decided_at, role=role,
                      buyer_id=d.buyer_id, seller_id=d.seller_id,
                      messages=[MessageOut(role=m.role, text=m.text, at=m.at) for m in msgs],
                      can_write=live and len(msgs) < MAX_MESSAGES, can_withdraw=live and role == "buyer",
                      can_decide=live and role == "moderator" and can(account, Perm.moderate))


def _tell(account_id: str | None, title: str, body: str, order_id: str) -> None:
    if account_id:
        notify.notify(account_id, "order", title, body, f"/order/{order_id}#dispute")


def _staff() -> list[str]:
    with SessionLocal() as s:
        return list(s.scalars(select(AccountRow.id).where(AccountRow.role.in_(["moderator", "admin"]))).all())


def _load(s, order_id: str, account: Account, lock: bool = False) -> tuple[DisputeRow, OrderRow]:
    q = select(DisputeRow).where(DisputeRow.order_id == order_id)
    d = s.scalar(q.with_for_update() if lock else q)
    if d is None or (account.id not in (d.buyer_id, d.seller_id) and not can(account, Perm.moderate)):
        raise HTTPException(404, "Спор не найден")
    return d, s.get(OrderRow, d.order_id, with_for_update=lock)


# ---------- steps ----------

def open_dispute(buyer: Account, order_id: str, reason: str, text: str) -> DisputeOut:
    if reason not in REASONS:
        reason = "other"
    text = text.strip()[:1000]
    from . import orders  # late import: orders imports this module

    with SessionLocal() as s:
        o = s.get(OrderRow, order_id)
        listing = repo.listing_by_id(o.listing_id) if o else None
    if listing and orders.no_return(listing.category) and reason not in orders.NO_RETURN_REASONS:
        raise HTTPException(409, "Животных не возвращают: сообщить можно, только если животное не передали")
    if len(text) < 3:
        raise HTTPException(422, "Опишите проблему в паре слов")
    with SessionLocal.begin() as s:
        r = s.get(OrderRow, order_id, with_for_update=True)
        if r is None or r.buyer_id != buyer.id or r.status not in ("paid", "shipped"):
            raise HTTPException(409, "Сообщить о проблеме можно по оплаченному заказу до подтверждения получения")
        d = s.scalar(select(DisputeRow).where(DisputeRow.order_id == order_id))
        if d is not None and d.status in ("resolved",):
            raise HTTPException(409, "По этому заказу уже есть решение")
        if d is None:
            d = DisputeRow(order_id=order_id, buyer_id=buyer.id, seller_id=r.seller_id, reason=reason, text=text,
                           prev_status=r.status)
            s.add(d)
        else:  # the buyer withdrew earlier and opens it again
            d.reason, d.text, d.prev_status, d.status, d.created_at = reason, text, r.status, "open", utcnow()
        r.status, r.note = "disputed", text[:300]
        s.flush()
        s.add(DisputeMessageRow(dispute_id=d.id, author_id=buyer.id, role="buyer",
                                text=f"{REASONS[reason]}. {text}"[:1000]))
        seller, title = r.seller_id, r.title
    repo.audit(buyer.id, "order.dispute", "order", order_id, {"reason": reason, "text": text[:300]})
    _tell(seller, "Покупатель сообщил о проблеме",
          f"«{title}»: {REASONS[reason].lower()}. Ответьте в споре, деньги заморожены до решения", order_id)
    _tell(buyer.id, "Мы разберёмся", f"«{title}». Деньги не уйдут продавцу, пока модератор не примет решение",
          order_id)
    for staff_id in _staff():
        if staff_id not in (buyer.id, seller):
            notify.notify(staff_id, "moderation", "Новый спор по заказу", f"«{title}»: {REASONS[reason]}",
                          "/moderation#disputes")
    return get(order_id, buyer)


def write(account: Account, order_id: str, text: str) -> DisputeOut:
    text = text.strip()[:1000]
    if len(text) < 2:
        raise HTTPException(422, "Напишите сообщение")
    with SessionLocal.begin() as s:
        d, r = _load(s, order_id, account, lock=True)
        out = _out(s, d, r, account)
        if not out.can_write:
            raise HTTPException(409, "Спор закрыт" if d.status not in ("open", "answered") else "Слишком много сообщений")
        s.add(DisputeMessageRow(dispute_id=d.id, author_id=account.id, role=out.role, text=text))
        if out.role == "seller" and d.status == "open":
            d.status = "answered"
        buyer, seller, title = d.buyer_id, d.seller_id, r.title
    who = {"buyer": "Покупатель", "seller": "Продавец", "moderator": "Модератор"}[out.role]
    for target in (buyer, seller):
        if target != account.id:
            _tell(target, f"{who} написал в споре", f"«{title}»: {text[:120]}", order_id)
    return get(order_id, account)


def withdraw(buyer: Account, order_id: str) -> DisputeOut:
    with SessionLocal.begin() as s:
        d, r = _load(s, order_id, buyer, lock=True)
        if d.buyer_id != buyer.id or d.status not in ("open", "answered"):
            raise HTTPException(409, "Отозвать можно открытый спор")
        d.status, d.decided_at = "withdrawn", utcnow()
        r.status = d.prev_status
        if d.prev_status == "shipped":  # the 14 days start again, so the buyer has time to receive the item
            r.shipped_at = utcnow()
        s.add(DisputeMessageRow(dispute_id=d.id, author_id=buyer.id, role="buyer", text="Покупатель отозвал жалобу"))
        seller, title = d.seller_id, r.title
    repo.audit(buyer.id, "order.dispute_withdraw", "order", order_id)
    _tell(seller, "Покупатель отозвал жалобу", f"«{title}». Сделка продолжается", order_id)
    return get(order_id, buyer)


class DecisionIn(BaseModel):
    decision: str = Field(pattern="^(refund|release|partial)$")
    refund_amount: int = Field(default=0, ge=0)
    note: str = Field(default="", max_length=1000)


def decide(moderator: Account, order_id: str, body: DecisionIn) -> DisputeOut:
    from . import orders
    from . import payments as pay
    from .listings import change_status

    with SessionLocal.begin() as s:
        d, r = _load(s, order_id, moderator, lock=True)
        if not can(moderator, Perm.moderate):
            raise HTTPException(403, "Решение принимает модератор")
        if moderator.id in (d.buyer_id, d.seller_id):
            raise HTTPException(409, "Свой спор решает другой модератор")
        if d.status not in ("open", "answered"):
            raise HTTPException(409, "Спор уже закрыт")
        if body.decision == "partial" and not 0 < body.refund_amount < r.amount:
            raise HTTPException(422, f"Укажите сумму возврата от 1 до {r.amount - 1} ₸")
        refund = {"refund": r.amount, "release": 0, "partial": body.refund_amount}[body.decision]
        now = utcnow()
        d.status, d.decision, d.refund_amount, d.decision_note = "resolved", body.decision, refund, body.note.strip()
        d.decided_by, d.decided_at = moderator.id, now
        s.add(DisputeMessageRow(dispute_id=d.id, author_id=moderator.id, role="moderator",
                                text=(f"Решение: {DECISIONS[body.decision].lower()}"
                                      + (f", {refund} ₸" if body.decision == "partial" else "")
                                      + (f". {body.note.strip()}" if body.note.strip() else ""))[:1000]))
        if body.decision == "refund":
            r.status = "refunded"
        else:
            r.status, r.completed_at = "completed", now
        dispute_id = d.id
        payment_id, listing_id, seller, buyer, title, amount = (r.payment_id, r.listing_id, r.seller_id, r.buyer_id,
                                                                 r.title, r.amount)
    if payment_id and refund:
        pay.refund(payment_id, f"dispute {dispute_id}: {body.decision}", amount=refund)
    if body.decision == "refund":
        listing = repo.listing_by_id(listing_id)
        if listing and listing.status == ListingStatus.reserved:
            change_status(listing, ListingStatus.active, seller)
    else:
        orders._finish(order_id, listing_id, seller, buyer)
    repo.audit(moderator.id, "order.dispute_decide", "order", order_id,
               {"decision": body.decision, "refund": refund, "note": body.note[:300]})
    money = orders._money
    to_buyer = {"refund": f"Деньги вернутся на ваш счёт: {money(amount)}",
                "release": "Модератор перевёл деньги продавцу",
                "partial": f"Вам вернётся {money(refund)}, остальное получит продавец"}[body.decision]
    to_seller = {"refund": "Деньги возвращены покупателю, объявление снова в продаже",
                 "release": f"{money(amount)} переведены вам",
                 "partial": f"Вам переведено {money(amount - refund)}, {money(refund)} возвращено покупателю"}
    _tell(buyer, "Решение по спору", f"«{title}». {to_buyer}", order_id)
    _tell(seller, "Решение по спору", f"«{title}». {to_seller[body.decision]}", order_id)
    return get(order_id, moderator)


# ---------- reading ----------

def get(order_id: str, account: Account) -> DisputeOut:
    with SessionLocal() as s:
        d, r = _load(s, order_id, account)
        return _out(s, d, r, account)


def queue(moderator: Account, include_closed: bool = False) -> list[DisputeOut]:
    """Open disputes for moderators, oldest first: the longest-waiting money goes first."""
    with SessionLocal() as s:
        q = select(DisputeRow)
        if not include_closed:
            q = q.where(DisputeRow.status.in_(["open", "answered"]))
        rows = s.scalars(q.order_by(DisputeRow.created_at).limit(200)).all()
        return [_out(s, d, s.get(OrderRow, d.order_id), moderator) for d in rows]


# ---------- API ----------

class TextIn(BaseModel):
    text: str = Field(min_length=2, max_length=1000)


@router.get("/orders/{order_id}/dispute", response_model=DisputeOut)
def api_get(order_id: str, account: Account = Depends(current_account)):
    return get(order_id, account)


@router.post("/orders/{order_id}/dispute/messages", response_model=DisputeOut)
def api_write(order_id: str, body: TextIn, account: Account = Depends(current_account)):
    return write(account, order_id, body.text)


@router.post("/orders/{order_id}/dispute/withdraw", response_model=DisputeOut)
def api_withdraw(order_id: str, account: Account = Depends(current_account)):
    return withdraw(account, order_id)


@router.get("/admin/disputes", response_model=list[DisputeOut])
def api_queue(all: bool = False, moderator: Account = Depends(require(Perm.moderate))):
    return queue(moderator, all)


@router.post("/admin/disputes/{order_id}/decision", response_model=DisputeOut)
def api_decide(order_id: str, body: DecisionIn, moderator: Account = Depends(require(Perm.moderate))):
    return decide(moderator, order_id, body)
