"""Safe deal: buying goods through Sauda in one tap, Kaspi-style.

Three ways to start a purchase, all ending on the same order page:
- «Купить» on the listing: one tap creates the order and opens the checkout;
- QR: the seller shows the listing's QR, the buyer scans it with the phone camera and pays on the page it opens;
- SMS invoice: the seller types the buyer's number, the buyer gets an SMS with a link and pays in one tap.

Handed over in person (QR, or a meeting): the deal ends as soon as the payment is confirmed.
Sent by delivery: the money waits. The seller presses «Отправлено», the buyer gets a 6-digit code by SMS and
in the app, and enters it when the parcel arrives. Only then the money goes to the seller. With no code and no
complaint, the deal closes by itself AUTO_RELEASE after shipping.

Every step notifies both sides (kind "order"). Payments go through payments.Provider: the test cashier until the
Kaspi Pay contract is signed.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from ..core import channels, notify, repo
from ..core.config import settings
from ..core.db import AccountRow, DealRow, OrderRow, SessionLocal, utcnow
from ..core.models import Account, Direction, ListingStatus
from ..core.ratelimit import RateLimiter
from . import payments as pay
from . import shipping
from .auth import current_account, normalize_phone

router = APIRouter(prefix="/orders", tags=["orders"])

PAY_TIME = timedelta(minutes=30)  # an unpaid order expires; an SMS invoice waits longer
INVOICE_TIME = timedelta(hours=24)
AUTO_RELEASE = timedelta(days=14)
CODE_TRIES = 5
INVOICES_PER_DAY = 20
code_limiter = RateLimiter(limit=3, window_seconds=60 * 60, name="receipt-code")  # receipt codes per order: SMS costs money
STATUS_NAMES = {"awaiting": "Ждёт оплаты", "paid": "Оплачено", "shipped": "Отправлено", "completed": "Завершено",
                "cancelled": "Отменено", "disputed": "Спор: деньги заморожены", "refunded": "Деньги возвращены"}


# ---------- model ----------

class DeliveryOut(BaseModel):
    company: str
    can_choose: bool = False  # the buyer can pick or change the office
    can_send: bool = False  # the seller can make the company's request
    city: str = ""  # where the parcel goes
    point: str = ""  # the office address, for the buyer only
    cost: int = 0  # the buyer pays the company on receipt
    registered: bool = False
    status: str = ""  # the company's last step, in words


class OrderOut(BaseModel):
    id: str
    listing_id: str
    title: str
    amount: int
    method: str
    mode: str
    status: str
    status_name: str
    role: str  # buyer | seller
    seller_id: str
    buyer_id: str | None = None
    buyer_phone: str = ""  # masked
    tracking: str = ""
    note: str = ""
    created_at: datetime
    paid_at: datetime | None = None
    shipped_at: datetime | None = None
    completed_at: datetime | None = None
    checkout_url: str = ""
    payment_id: str | None = None
    actions: list[str] = Field(default_factory=list)  # what this person can press now
    can_review: bool = False  # the buyer closed it with the receipt code
    review_rating: int | None = None
    dispute_id: int | None = None
    delivery: DeliveryOut | None = None  # a company carries the parcel (modules/shipping.py); None = by hand


def _mask(phone: str) -> str:
    return f"{phone[:5]} ••• •• {phone[-2:]}" if len(phone) > 8 else phone


def _expired(r: OrderRow) -> bool:
    return r.status == "awaiting" and utcnow() - r.created_at > (INVOICE_TIME if r.method == "sms" else PAY_TIME)


def _actions(r: OrderRow, role: str) -> list[str]:
    if r.status == "awaiting":
        return ["pay", "cancel"] if role == "buyer" else ["cancel"]
    if r.status == "paid":
        if role == "seller":
            return ["ship", "cancel"]
        return ["dispute"]
    if r.status == "shipped":
        return ["receive", "resend", "dispute"] if role == "buyer" else []
    if r.status == "disputed":
        return ["withdraw"] if role == "buyer" else []
    return []


def status_name(status: str, mode: str) -> str:
    """«Отправлено» is for a delivery; hand to hand the same step is «Передано», as on the seller's button."""
    return "Передано" if status == "shipped" and mode != "remote" else STATUS_NAMES[status]


def _out(r: OrderRow, account_id: str) -> OrderOut:
    role = "seller" if r.seller_id == account_id else "buyer"
    status = "cancelled" if _expired(r) else r.status
    return OrderOut(id=r.id, listing_id=r.listing_id, title=r.title, amount=r.amount, method=r.method, mode=r.mode,
                    status=status, status_name=status_name(status, r.mode), role=role, seller_id=r.seller_id,
                    buyer_id=r.buyer_id, buyer_phone=_mask(r.buyer_phone), tracking=r.tracking, note=r.note,
                    created_at=r.created_at, paid_at=r.paid_at, shipped_at=r.shipped_at, completed_at=r.completed_at,
                    payment_id=r.payment_id, actions=[] if status == "cancelled" else _actions(r, role))


def _code_hash(order_id: str, code: str) -> str:
    return hashlib.sha256(f"{order_id}:{code}".encode()).hexdigest()


def _can_see(r: OrderRow, account: Account) -> bool:
    if account.id in (r.seller_id, r.buyer_id):
        return True
    return r.buyer_id is None and r.buyer_phone == account.phone  # an SMS invoice to this number


def _load(s, order_id: str, account: Account, lock: bool = False) -> OrderRow:
    r = s.get(OrderRow, order_id, with_for_update=lock)
    if r is None or not _can_see(r, account):
        raise HTTPException(404, "Заказ не найден")
    return r


def _money(v: int) -> str:
    return f"{v:,}".replace(",", " ") + " ₸"


def _tell(account_id: str | None, title: str, body: str, order_id: str) -> None:
    if account_id:
        notify.notify(account_id, "order", title, body, f"/order/{order_id}")


# ---------- QR ----------

def qr_token(listing) -> str:
    """The listing's QR signature: tied to its id and price, so a new price needs a new QR."""
    msg = f"qr:{listing.id}:{int(listing.price)}".encode()
    return hmac.new(settings.payment_webhook_secret.encode(), msg, hashlib.sha256).hexdigest()[:16]


def qr_url(listing) -> str:
    return f"{settings.public_url.rstrip('/')}/buy/{listing.id}?qr={qr_token(listing)}"


def qr_svg(data: str) -> str:
    import segno

    return segno.make(data, error="m").svg_inline(scale=8, border=2, dark="#111", light="#fff")


# ---------- creating ----------

def _buyable(listing_id: str):
    listing = repo.listing_by_id(listing_id)
    if listing is None:
        raise HTTPException(404, "Объявление не найдено")
    if listing.direction != Direction.sale or listing.items or listing.category in NO_BUTTON:
        raise HTTPException(409, "Это объявление нельзя оплатить через Sauda")
    if listing.status != ListingStatus.active:
        raise HTTPException(409, "Товар уже зарезервирован или продан")
    amount = int(listing.price)
    if amount <= 0:
        raise HTTPException(409, "У объявления нет цены, договоритесь с продавцом в чате")
    if not listing.owner_id:
        raise HTTPException(409, "Это объявление нельзя оплатить через Sauda")
    return listing, amount


def _new_order(listing, amount: int, method: str, mode: str, buyer_id: str | None, phone: str = "") -> OrderRow:
    return OrderRow(id=secrets.token_hex(6), listing_id=listing.id, seller_id=listing.owner_id, buyer_id=buyer_id,
                    buyer_phone=phone, title=listing.title[:160], amount=amount, method=method, mode=mode)


def buy(account: Account, listing_id: str, method: str = "button", qr: str = "", remote: bool | None = None) -> OrderOut:
    """«Купить» or a scanned QR: create the order (or reuse the buyer's unpaid one) and return its checkout."""
    listing, amount = _buyable(listing_id)
    if listing.owner_id == account.id:
        raise HTTPException(409, "Это ваше объявление")
    if method == "qr":
        if not hmac.compare_digest(qr, qr_token(listing)):
            raise HTTPException(409, "QR устарел: попросите продавца показать его ещё раз")
        mode = "meet"  # the seller is right there
    else:
        mode = "remote" if (listing.delivery if remote is None else remote) else "meet"
    with SessionLocal.begin() as s:
        r = s.scalar(select(OrderRow).where(OrderRow.listing_id == listing.id, OrderRow.buyer_id == account.id,
                                            OrderRow.status == "awaiting").order_by(OrderRow.created_at.desc()))
        if r is not None and _expired(r):
            r.status = "cancelled"
            r = None
        if r is None:
            r = _new_order(listing, amount, method, mode, account.id, account.phone)
            s.add(r)
        elif r.method != "offer":  # an agreed price from the chat stays
            r.method, r.mode, r.amount = method, mode, amount
        s.flush()
        order_id = r.id
    repo.audit(account.id, "order.create", "order", order_id,
               {"объявление": listing.id, "сумма": amount, "способ": "QR продавца" if method == "qr" else "«Купить»",
                "передача": "доставка" if mode == "remote" else "встреча"})
    return _checkout(order_id, account)


def accept_offer(seller: Account, listing_id: str, buyer_id: str, amount: int) -> OrderOut:
    """The seller agreed to the buyer's price in the chat: an order for that buyer at that price, waiting for payment.
    The listing price stays as it is for everyone else."""
    listing, price = _buyable(listing_id)
    if listing.owner_id != seller.id:
        raise HTTPException(403, "Принять предложение может продавец")
    if buyer_id == seller.id:
        raise HTTPException(409, "Это ваше объявление")
    if not 0 < amount <= price:
        raise HTTPException(409, "Цена предложения выше цены объявления")
    buyer = repo.account_by_id(buyer_id)
    if buyer is None:
        raise HTTPException(404, "Покупатель не найден")
    mode = "remote" if listing.delivery else "meet"
    with SessionLocal.begin() as s:
        r = s.scalar(select(OrderRow).where(OrderRow.listing_id == listing.id, OrderRow.buyer_id == buyer_id,
                                            OrderRow.status == "awaiting").order_by(OrderRow.created_at.desc()))
        if r is None or _expired(r):
            if r is not None:
                r.status = "cancelled"
            r = _new_order(listing, amount, "offer", mode, buyer_id, buyer.phone)
            s.add(r)
        else:
            r.method, r.amount, r.payment_id = "offer", amount, None  # the old checkout was for another sum
        s.flush()
        order_id = r.id
    pay.void_pending(order_id, "price agreed in chat")
    repo.audit(seller.id, "order.offer_accept", "order", order_id, {"объявление": listing.id, "сумма": amount})
    _tell(buyer_id, "Продавец согласился на вашу цену", f"«{listing.title}», {_money(amount)}. Оплатите заказ", order_id)
    return get(order_id, seller)


def _checkout(order_id: str, account: Account) -> OrderOut:
    with SessionLocal.begin() as s:
        r = _load(s, order_id, account, lock=True)
        if _expired(r):
            r.status = "cancelled"
            raise HTTPException(409, "Время на оплату вышло")
        if r.status != "awaiting":
            raise HTTPException(409, "Заказ уже оплачен или отменён")
        if r.seller_id == account.id:
            raise HTTPException(409, "Это ваше объявление")
        if r.buyer_id is None:  # the person the SMS invoice was sent to opened it
            r.buyer_id = account.id
        amount = r.amount
    p = pay.create_for_order(account.id, order_id, amount)
    with SessionLocal.begin() as s:
        r = s.get(OrderRow, order_id)
        r.payment_id = p.id
        out = _out(r, account.id)
    out.checkout_url = p.checkout_url
    return out


def invoice(seller: Account, listing_id: str, phone: str, remote: bool | None = None) -> OrderOut:
    """Remote payment, as in Kaspi: the seller types the buyer's number, the buyer gets an SMS with a link."""
    listing, amount = _buyable(listing_id)
    if listing.owner_id != seller.id:
        raise HTTPException(404, "Объявление не найдено")
    phone = normalize_phone(phone)
    if len(phone) != 12 or not phone.startswith("+7"):
        raise HTTPException(422, "Введите номер в формате +7 7XX XXX XX XX")
    if phone == seller.phone:
        raise HTTPException(409, "Это ваш номер")
    since = utcnow() - timedelta(days=1)
    with SessionLocal.begin() as s:
        sent = s.scalar(select(func.count()).select_from(OrderRow).where(
            OrderRow.seller_id == seller.id, OrderRow.method == "sms", OrderRow.created_at >= since)) or 0
        if sent >= INVOICES_PER_DAY:
            raise HTTPException(429, "Слишком много счетов за сутки")
        buyer = s.scalar(select(AccountRow.id).where(AccountRow.phone == phone))
        mode = "remote" if (listing.delivery if remote is None else remote) else "meet"
        r = _new_order(listing, amount, "sms", mode, buyer, phone)
        s.add(r)
        s.flush()
        out = _out(r, seller.id)
    repo.audit(seller.id, "order.invoice", "order", out.id, {"объявление": listing.id, "сумма": amount,
                                                             "кому": _mask(phone)})
    link = f"{settings.public_url.rstrip('/')}/order/{out.id}"
    channels.sms.send(phone, f"{settings.app_name}: счёт {_money(amount)} за «{listing.title[:40]}». Оплатить: {link}")
    _tell(buyer, "Вам выставлен счёт", f"«{listing.title}», {_money(amount)}. Оплата в одно нажатие", out.id)
    _tell(seller.id, "Счёт отправлен", f"SMS на {_mask(phone)}: «{listing.title}», {_money(amount)}", out.id)
    return out


# ---------- steps ----------

def on_paid(order_id: str, payment_id: str | None = None, paid_amount: int | None = None) -> None:
    """Called by payments.confirm once the provider confirmed the money.

    Money that cannot be matched to a waiting order goes straight back: the order was cancelled while the
    checkout page was open, the sum differs from the order's, or the payment is not the order's."""
    with SessionLocal.begin() as s:
        r = s.get(OrderRow, order_id, with_for_update=True)
        stale = (r is None or r.status != "awaiting"
                 or (payment_id is not None and r.payment_id not in (None, payment_id))
                 or (paid_amount is not None and paid_amount != r.amount))
        if stale:
            late_buyer, late_title = (r.buyer_id, r.title) if r is not None else (None, "")
        elif payment_id is not None:
            r.payment_id = payment_id
    if stale:
        repo.audit(None, "order.late_payment", "order", order_id, {"платёж": payment_id or ""})
        if payment_id:
            pay.refund(payment_id, "payment for an order that is no longer waiting")
            _tell(late_buyer, "Заказ уже закрыт, деньги вернутся", f"«{late_title}». Оплата пришла после отмены заказа", order_id)
        return
    with SessionLocal.begin() as s:
        r = s.get(OrderRow, order_id, with_for_update=True)
        if r is None or r.status != "awaiting":
            return
        taken = s.scalar(select(OrderRow.id).where(OrderRow.listing_id == r.listing_id, OrderRow.id != r.id,
                                                   OrderRow.status.in_(["paid", "shipped", "completed", "disputed"]))
                         .limit(1))
        if taken:  # two buyers paid at the same moment: the first one gets it, the second gets the money back
            r.status = "cancelled"
            refund_id, buyer, title = r.payment_id, r.buyer_id, r.title
        else:
            refund_id = None
    if refund_id is not None or taken:
        repo.audit(buyer, "order.taken", "order", order_id, {"возврат": refund_id or ""})
        if refund_id:
            pay.refund(refund_id, "listing already paid by another buyer")
        _tell(buyer, "Товар уже купили", f"«{title}». Деньги вернутся на ваш счёт", order_id)
        return
    with SessionLocal.begin() as s:
        r = s.get(OrderRow, order_id, with_for_update=True)
        now = utcnow()
        r.status, r.paid_at = "paid", now
        meet_qr = r.method == "qr"
        if meet_qr:  # paid face to face: the buyer holds the item, the deal is done
            r.status, r.completed_at = "completed", now
        listing_id, seller, buyer, title, amount = r.listing_id, r.seller_id, r.buyer_id, r.title, r.amount
        mode = r.mode
    repo.audit(buyer, "order.paid", "order", order_id, {"сумма": amount, "платёж": payment_id or ""})
    listing = repo.listing_by_id(listing_id)
    if listing and listing.status == ListingStatus.active and listing.quantity <= 1:
        # held for the buyer until the deal ends; not the usual 72-hour reserve
        repo.update_listing(listing.id, seller, "status", {"status": ListingStatus.reserved,
                                                           "reserved_until": utcnow() + AUTO_RELEASE * 2,
                                                           "reserve_extended": True},
                            {"from": "active", "to": "reserved", "order": order_id})
    if meet_qr:
        _finish(order_id, listing_id, seller, buyer)
        _tell(seller, "Оплата получена", f"«{title}», {_money(amount)}. Можно отдавать товар", order_id)
        _tell(buyer, "Оплата прошла", f"«{title}», {_money(amount)}. Товар ваш", order_id)
        return
    if mode == "remote":
        _tell(seller, "Заказ оплачен, отправьте товар",
              f"«{title}», {_money(amount)}. После отправки нажмите «Отправлено»", order_id)
        _tell(buyer, "Оплата прошла",
              f"«{title}», {_money(amount)}. Деньги дойдут продавцу, когда вы подтвердите получение", order_id)
    else:
        _tell(seller, "Заказ оплачен", f"«{title}», {_money(amount)}. При встрече нажмите «Передал товар»",
              order_id)
        _tell(buyer, "Оплата прошла", f"«{title}», {_money(amount)}. При встрече продавец передаст товар, "
                                      "а вы получите код подтверждения", order_id)


def _send_code(order_id: str) -> None:
    code = f"{secrets.randbelow(10**6):06d}"
    with SessionLocal.begin() as s:
        r = s.get(OrderRow, order_id, with_for_update=True)
        r.code_hash, r.code_tries = _code_hash(order_id, code), 0
        buyer, title, remote = r.buyer_id, r.title, r.mode == "remote"
        phone = s.get(AccountRow, buyer).phone if buyer else r.buyer_phone
    channels.sms.send(phone, f"{settings.app_name}: код получения «{title[:40]}»: {code}. Введите его, когда "
                             "товар будет у вас. Не сообщайте код до получения.")
    _tell(buyer, "Товар отправлен" if remote else "Продавец передаёт товар",
          f"«{title}». Код получения: {code}. Введите его, когда товар будет у вас", order_id)


def ship(seller: Account, order_id: str, tracking: str = "") -> OrderOut:
    with SessionLocal.begin() as s:
        r = _load(s, order_id, seller, lock=True)
        if r.seller_id != seller.id:
            raise HTTPException(403, "Отправку отмечает продавец")
        if r.status != "paid":
            raise HTTPException(409, "Отправить можно оплаченный заказ")
        r.status, r.shipped_at, r.tracking = "shipped", utcnow(), tracking.strip()[:60] or r.tracking
        title = r.title
    repo.audit(seller.id, "order.ship", "order", order_id, {"трек": tracking.strip()[:60]} if tracking.strip() else {})
    _send_code(order_id)
    _tell(seller.id, "Отмечено: отправлено", f"«{title}». Деньги придут, когда покупатель введёт код", order_id)
    return get(order_id, seller)


def receive(buyer: Account, order_id: str, code: str) -> OrderOut:
    with SessionLocal.begin() as s:
        r = _load(s, order_id, buyer, lock=True)
        if r.buyer_id != buyer.id:
            raise HTTPException(403, "Получение подтверждает покупатель")
        if r.status != "shipped":
            raise HTTPException(409, "Товар ещё не отправлен")
        if r.code_tries >= CODE_TRIES:
            raise HTTPException(429, "Слишком много попыток. Запросите новый код")
        if not hmac.compare_digest(r.code_hash, _code_hash(order_id, "".join(ch for ch in code if ch.isdigit()))):
            r.code_tries += 1
            left = CODE_TRIES - r.code_tries
            # the failed try must be saved, so the error is raised after the commit
            wrong = f"Неверный код, осталось попыток: {left}"
        else:
            wrong = ""
            r.status, r.completed_at, r.code_hash = "completed", utcnow(), ""
        listing_id, seller, title, amount = r.listing_id, r.seller_id, r.title, r.amount
    if wrong:
        repo.audit(buyer.id, "order.code_wrong", "order", order_id)
        raise HTTPException(422, wrong)
    repo.audit(buyer.id, "order.receive", "order", order_id, {"сумма": amount})
    _finish(order_id, listing_id, seller, buyer.id, by_code=True)
    _tell(seller, "Покупатель получил товар", f"«{title}». {_money(amount)} переведены вам", order_id)
    _tell(buyer.id, "Сделка завершена", f"«{title}». Оставьте отзыв продавцу", order_id)
    return get(order_id, buyer)


def resend(buyer: Account, order_id: str) -> OrderOut:
    with SessionLocal() as s:
        r = _load(s, order_id, buyer)
        if r.buyer_id != buyer.id or r.status != "shipped":
            raise HTTPException(409, "Новый код можно получить после отправки товара")
    code_limiter.hit(order_id)
    _send_code(order_id)
    return get(order_id, buyer)


def _finish(order_id: str, listing_id: str, seller: str, buyer: str | None, by_code: bool = False) -> None:
    """The deal is done: the listing is sold. A deal closed with the receipt code gives a review (PROF-003)."""
    from .listings import change_status

    listing = repo.listing_by_id(listing_id)
    if listing and listing.quantity <= 1 and listing.status in (ListingStatus.active, ListingStatus.reserved):
        try:
            change_status(listing, ListingStatus.sold, seller)
        except HTTPException:
            pass
    if buyer:
        with SessionLocal.begin() as s:
            deal = s.scalar(select(DealRow).where(DealRow.listing_id == listing_id, DealRow.buyer_id == buyer))
            if deal is None:
                s.add(DealRow(listing_id=listing_id, seller_id=seller, buyer_id=buyer, by_code=by_code,
                              order_id=order_id))
            elif by_code and not deal.by_code:
                deal.by_code, deal.order_id = True, order_id


def cancel(account: Account, order_id: str) -> OrderOut:
    """Before payment: either side. After payment and before shipping: the seller (the money goes back)."""
    with SessionLocal.begin() as s:
        r = _load(s, order_id, account, lock=True)
        role = "seller" if r.seller_id == account.id else "buyer"
        if r.status == "awaiting" or _expired(r):
            refund_id = None
        elif r.status == "paid" and role == "seller":
            refund_id = r.payment_id
        else:
            raise HTTPException(409, "Этот заказ уже нельзя отменить. Если что-то не так, нажмите «Проблема»")
        was_paid = r.status == "paid"
        r.status, parcel, r.delivery_uid, r.recipient_name = "cancelled", r.delivery_uid, "", ""
        listing_id, seller, buyer, title = r.listing_id, r.seller_id, r.buyer_id, r.title
    repo.audit(account.id, "order.cancel", "order", order_id,
               {"кто": "продавец" if role == "seller" else "покупатель", "возврат": "да" if refund_id else "нет"})
    shipping.drop(parcel)
    if not was_paid:
        pay.void_pending(order_id, f"cancelled by {role}")
    if refund_id:
        pay.refund(refund_id, f"cancelled by {role}")
    if was_paid:
        listing = repo.listing_by_id(listing_id)
        if listing and listing.status == ListingStatus.reserved:
            from .listings import change_status

            change_status(listing, ListingStatus.active, seller)
        _tell(buyer, "Продавец отменил заказ", f"«{title}». Деньги вернутся на ваш счёт", order_id)
        _tell(seller, "Заказ отменён", f"«{title}». Деньги возвращены покупателю", order_id)
    else:
        other = buyer if role == "seller" else seller
        _tell(other, "Заказ отменён", f"«{title}»", order_id)
    return get(order_id, account)


def dispute(buyer: Account, order_id: str, text: str, reason: str = "other") -> OrderOut:
    """«Проблема с заказом»: opens a dispute; the money stays frozen until a moderator decides."""
    from . import disputes

    disputes.open_dispute(buyer, order_id, reason, text)
    return get(order_id, buyer)


def auto_release() -> int:
    """Background pass: a shipped order with no code and no complaint closes itself after AUTO_RELEASE."""
    cutoff = utcnow() - AUTO_RELEASE
    with SessionLocal() as s:
        # a parcel carried by a company closes only after the company handed it over (shipping.sync)
        due = s.scalars(select(OrderRow.id).where(
            OrderRow.status == "shipped", OrderRow.shipped_at <= cutoff,
            or_(OrderRow.delivery_uid == "", OrderRow.delivery_status == "DELIVERED"))).all()
    for oid in due:
        with SessionLocal.begin() as s:
            r = s.get(OrderRow, oid, with_for_update=True)
            if r.status != "shipped":
                continue
            r.status, r.completed_at = "completed", utcnow()
            args = (r.listing_id, r.seller_id, r.buyer_id, r.title, r.amount)
        repo.audit(None, "order.auto_close", "order", oid, {"сумма": args[4]})
        _finish(oid, *args[:3])
        _tell(args[1], "Сделка закрыта автоматически", f"«{args[3]}». {_money(args[4])} переведены вам", oid)
        _tell(args[2], "Сделка закрыта автоматически", f"«{args[3]}»: прошло 14 дней после отправки", oid)
    return len(due)


# ---------- reading ----------

def get(order_id: str, account: Account) -> OrderOut:
    from ..core.db import DisputeRow, ReviewRow

    with SessionLocal() as s:
        r = _load(s, order_id, account)
        out = _out(r, account.id)
        out.delivery = shipping.describe(r, out.role)
        out.dispute_id = s.scalar(select(DisputeRow.id).where(DisputeRow.order_id == order_id))
        if out.role == "buyer" and r.status == "completed":
            deal = s.scalar(select(DealRow).where(DealRow.order_id == order_id, DealRow.by_code.is_(True)))
            if deal is not None:
                out.can_review = True
                out.review_rating = s.scalar(select(ReviewRow.rating).where(ReviewRow.deal_id == deal.id))
    if "pay" in out.actions and out.payment_id:
        with SessionLocal() as s:
            from ..core.db import PaymentRow

            p = s.get(PaymentRow, out.payment_id)
            if p is not None and p.status == "pending":
                out.checkout_url = pay.provider().checkout_url(p)
    return out


def mine(account: Account) -> list[OrderOut]:
    with SessionLocal() as s:
        rows = s.scalars(select(OrderRow).where(or_(
            OrderRow.seller_id == account.id, OrderRow.buyer_id == account.id,
            (OrderRow.buyer_id.is_(None)) & (OrderRow.buyer_phone == account.phone)))
            .order_by(OrderRow.created_at.desc()).limit(100)).all()
        return [_out(r, account.id) for r in rows]


def staff_list(status: str = "", search: str = "", limit: int = 200) -> list[dict]:
    """Every order for the admin «Сделки» tab, newest first: both sides' phones, sum, step, dispute mark."""
    from ..core.db import DisputeRow

    q = select(OrderRow).order_by(OrderRow.created_at.desc()).limit(limit)
    if status:
        q = q.where(OrderRow.status == status)
    search = search.strip()
    if re.fullmatch(r"(?:№\s*)?[0-9A-Fa-f]{4}(?:-[0-9A-Fa-f]{4}){2}", search):
        search = search.lstrip("№ ").replace("-", "").lower()  # the order number as the page shows it
    with SessionLocal() as s:
        if search:
            digits = "".join(ch for ch in search if ch.isdigit())
            people = select(AccountRow.id).where(AccountRow.phone.contains(digits)) if len(digits) >= 4 else None
            cond = or_(OrderRow.id.startswith(search), OrderRow.listing_id.startswith(search),
                       OrderRow.title.contains(search))
            if people is not None:
                cond = or_(cond, OrderRow.buyer_id.in_(people), OrderRow.seller_id.in_(people),
                           OrderRow.buyer_phone.contains(digits))
            q = q.where(cond)
        rows = s.scalars(q).all()
        ids = {i for r in rows for i in (r.buyer_id, r.seller_id) if i}
        phones = dict(s.execute(select(AccountRow.id, AccountRow.phone).where(AccountRow.id.in_(ids))).all()) if ids else {}
        disputed = set(s.scalars(select(DisputeRow.order_id).where(DisputeRow.order_id.in_([r.id for r in rows]))))
        return [{"id": r.id, "title": r.title, "listing_id": r.listing_id, "amount": r.amount, "status": r.status,
                 "method": r.method, "mode": r.mode, "created_at": r.created_at, "paid_at": r.paid_at,
                 "completed_at": r.completed_at, "buyer": phones.get(r.buyer_id, r.buyer_phone),
                 "seller": phones.get(r.seller_id, ""), "dispute": r.id in disputed} for r in rows]


def latest_paid(listing_id: str, seller: Account, since: datetime) -> OrderOut | None:
    """For the seller's QR screen: the order paid on this listing after the QR was opened."""
    with SessionLocal() as s:
        r = s.scalar(select(OrderRow).where(OrderRow.listing_id == listing_id, OrderRow.seller_id == seller.id,
                                            OrderRow.paid_at.is_not(None), OrderRow.paid_at >= since)
                     .order_by(OrderRow.paid_at.desc()).limit(1))
        return _out(r, seller.id) if r else None


# Not sold by the button: a flat, house or car changes owner at a notary or a registration office, and a daily
# rental is booked through the calendar, so «Купить» would promise what the platform cannot do.
NO_BUTTON = {"realty", "apartments", "houses", "land", "commercial", "garages", "transport", "cars", "moto", "trucks"}
# Live animals are not taken back: a dispute covers only an animal that was never handed over.
NO_RETURN = {"pets", "dogs", "cats", "farm", "other-pets"}
NO_RETURN_REASONS = ("not_received", "other")


def no_return(category: str | None) -> bool:
    return (category or "") in NO_RETURN


def can_buy(listing) -> bool:
    """Whether the listing page shows «Купить» (and the seller's QR and SMS invoice)."""
    return (listing.direction == Direction.sale and not listing.items and listing.status == ListingStatus.active
            and int(listing.price) > 0 and bool(listing.owner_id) and listing.category not in NO_BUTTON)


def current_for(listing_id: str, account: Account) -> OrderOut | None:
    """The person's latest live order on this listing, for the banner on the listing page."""
    with SessionLocal() as s:
        r = s.scalar(select(OrderRow).where(OrderRow.listing_id == listing_id,
                                            or_(OrderRow.seller_id == account.id, OrderRow.buyer_id == account.id),
                                            OrderRow.status.in_(["awaiting", "paid", "shipped", "disputed"]))
                     .order_by(OrderRow.created_at.desc()).limit(1))
        out = _out(r, account.id) if r else None
    return None if out is None or out.status == "cancelled" else out


# ---------- API ----------

class BuyIn(BaseModel):
    listing_id: str = Field(max_length=16)
    method: str = Field(default="button", pattern="^(button|qr)$")
    qr: str = Field(default="", max_length=32)
    remote: bool | None = None  # None: delivery if the listing offers it


class InvoiceIn(BaseModel):
    listing_id: str = Field(max_length=16)
    phone: str = Field(max_length=24)
    remote: bool | None = None


class ShipIn(BaseModel):
    tracking: str = Field(default="", max_length=60)


class PointIn(BaseModel):
    city: str = Field(max_length=60)
    code: str = Field(max_length=20)
    name: str = Field(min_length=3, max_length=80)  # the office asks for a document


class ParcelIn(BaseModel):
    point: str = Field(max_length=20)  # the office where the seller hands the parcel in
    weight_kg: float = Field(gt=0, le=30)


class CodeIn(BaseModel):
    code: str = Field(min_length=4, max_length=12)


class DisputeIn(BaseModel):
    text: str = Field(min_length=3, max_length=1000)
    reason: str = Field(default="other", pattern="^(not_received|not_as_described|damaged|incomplete|other)$")


class OrderReviewIn(BaseModel):
    rating: int = Field(ge=1, le=5)
    text: str = Field(default="", max_length=1000)


@router.get("", response_model=list[OrderOut])
def api_mine(account: Account = Depends(current_account)):
    return mine(account)


@router.post("", response_model=OrderOut, status_code=201)
def api_buy(body: BuyIn, account: Account = Depends(current_account)):
    return buy(account, body.listing_id, body.method, body.qr, body.remote)


@router.post("/invoice", response_model=OrderOut, status_code=201)
def api_invoice(body: InvoiceIn, account: Account = Depends(current_account)):
    return invoice(account, body.listing_id, body.phone, body.remote)


@router.get("/qr/{listing_id}")
def api_qr(listing_id: str, since: datetime | None = None, account: Account = Depends(current_account)):
    """The seller's QR for this listing, and the order paid since the screen opened (the app polls it)."""
    from .listings import owned

    listing = owned(listing_id, account)
    url = qr_url(listing)
    paid = latest_paid(listing.id, account, since) if since else None
    return {"url": url, "amount": int(listing.price), "title": listing.title, "paid": paid}


@router.get("/{order_id}", response_model=OrderOut)
def api_get(order_id: str, account: Account = Depends(current_account)):
    return get(order_id, account)


@router.post("/{order_id}/pay", response_model=OrderOut)
def api_pay(order_id: str, account: Account = Depends(current_account)):
    return _checkout(order_id, account)


@router.post("/{order_id}/ship", response_model=OrderOut)
def api_ship(order_id: str, body: ShipIn, account: Account = Depends(current_account)):
    return ship(account, order_id, body.tracking)


@router.get("/{order_id}/points", response_model=shipping.PointsOut)
def api_points(order_id: str, city: str = "", account: Account = Depends(current_account)):
    """Offices: for the buyer in the chosen city, with the price; for the seller in the listing's city."""
    return shipping.points(account, order_id, city)


@router.post("/{order_id}/point", response_model=OrderOut)
def api_point(order_id: str, body: PointIn, account: Account = Depends(current_account)):
    shipping.choose(account, order_id, body.city, body.code, body.name)
    return get(order_id, account)


@router.post("/{order_id}/parcel", response_model=OrderOut)
def api_parcel(order_id: str, body: ParcelIn, account: Account = Depends(current_account)):
    shipping.send(account, order_id, body.point, body.weight_kg)
    return get(order_id, account)


@router.post("/{order_id}/receive", response_model=OrderOut)
def api_receive(order_id: str, body: CodeIn, account: Account = Depends(current_account)):
    return receive(account, order_id, body.code)


@router.post("/{order_id}/resend", response_model=OrderOut)
def api_resend(order_id: str, account: Account = Depends(current_account)):
    return resend(account, order_id)


@router.post("/{order_id}/cancel", response_model=OrderOut)
def api_cancel(order_id: str, account: Account = Depends(current_account)):
    return cancel(account, order_id)


@router.post("/{order_id}/dispute", response_model=OrderOut)
def api_dispute(order_id: str, body: DisputeIn, account: Account = Depends(current_account)):
    return dispute(account, order_id, body.text, body.reason)


@router.put("/{order_id}/review", response_model=OrderOut)
def api_review(order_id: str, body: OrderReviewIn, account: Account = Depends(current_account)):
    """A review of the seller: only after the buyer entered the receipt code for this order."""
    from . import reputation

    out = get(order_id, account)
    if not out.can_review:
        raise HTTPException(403, "Отзыв можно оставить после покупки через Sauda, когда вы ввели код получения")
    reputation.write_review(out.listing_id, account, reputation.ReviewIn(rating=body.rating, text=body.text))
    return get(order_id, account)
