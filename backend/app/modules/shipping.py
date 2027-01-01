"""The delivery company inside a safe deal: the buyer picks an office, the seller makes the request, the steps come
back by themselves (ADR-0025). The company is behind core/delivery.py; without one these functions stay quiet and the
order works as before: the seller types a track number.

Money rule: a parcel the company carries never closes the deal by time alone. Not collected and sent back, or lost
for LOST days: a dispute opens by itself and a moderator decides.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from ..core import delivery, repo
from ..core.db import OrderRow, SessionLocal, utcnow
from ..core.models import Account
from ..core.ratelimit import RateLimiter

log = logging.getLogger("sauda.shipping")
LOST = timedelta(days=45)
limiter = RateLimiter(limit=40, window_seconds=60 * 60, name="delivery")  # calls to the company per person


class PointOut(BaseModel):
    code: str
    address: str
    hours: str = ""


class PointsOut(BaseModel):
    city: str
    cost: int = 0  # for the buyer: about this much for a parcel of 1 kg
    days_min: int = 0
    days_max: int = 0
    points: list[PointOut]


def _company() -> delivery.Provider:
    p = delivery.provider()
    if p is None:
        raise HTTPException(404, "Доставка через компанию не подключена")
    return p


def _ask(fn, *args):
    try:
        return fn(*args)
    except delivery.DeliveryError as exc:
        raise HTTPException(502, str(exc)) from exc


def describe(r: OrderRow, role: str):
    from .orders import DeliveryOut

    p = delivery.provider()
    if r.mode != "remote" or (p is None and not r.delivery_uid):
        return None
    open_ = p is not None and not r.delivery_uid
    return DeliveryOut(
        company=p.name if p else "СДЭК",
        can_choose=open_ and role == "buyer" and r.status in ("awaiting", "paid"),
        can_send=open_ and role == "seller" and r.status == "paid" and bool(r.point_code),
        city=r.point_city, point=r.point_address if role == "buyer" else "", cost=r.delivery_cost,
        registered=bool(r.delivery_uid), status=NAMES.get(r.delivery_status, "В пути") if r.delivery_uid else "")


NAMES = {"": "Заявка создана", "ACCEPTED": "Заявка создана", "CREATED": "Ждём посылку от продавца",
         delivery.AT_POINT: "В пункте выдачи, можно забирать", delivery.DELIVERED: "Получена в пункте выдачи",
         delivery.NOT_DELIVERED: "Не получена, едет обратно"}


def _order(order_id: str, account: Account) -> OrderRow:
    from .orders import _load

    with SessionLocal() as s:
        r = _load(s, order_id, account)
        s.expunge(r)
    if r.mode != "remote":
        raise HTTPException(409, "Это заказ с личной встречей")
    return r


def _home(r: OrderRow) -> str:
    listing = repo.listing_by_id(r.listing_id)
    if listing is None:
        raise HTTPException(404, "Объявление не найдено")
    return listing.city


def points(account: Account, order_id: str, city: str = "") -> PointsOut:
    p = _company()
    r = _order(order_id, account)
    limiter.hit(account.id)
    home = _home(r)
    if r.seller_id == account.id:
        return PointsOut(city=home, points=[_point(x) for x in _ask(p.points, home) if x.takes_parcels])
    if city not in repo.CITIES:
        raise HTTPException(422, "Выберите город")
    found = [_point(x) for x in _ask(p.points, city) if x.gives_parcels]
    q = _ask(p.quote, home, city, 1000)
    return PointsOut(city=city, cost=q.cost, days_min=q.days_min, days_max=q.days_max, points=found)


def _point(x: delivery.Point) -> PointOut:
    return PointOut(code=x.code, address=x.address, hours=x.hours)


def choose(buyer: Account, order_id: str, city: str, code: str, name: str) -> None:
    from .orders import _load, _tell

    p = _company()
    r = _order(order_id, buyer)
    if r.seller_id == buyer.id:
        raise HTTPException(403, "Пункт выдачи выбирает покупатель")
    if city not in repo.CITIES:
        raise HTTPException(422, "Выберите город")
    name = " ".join(name.split())[:80]
    if len(name) < 3:
        raise HTTPException(422, "Укажите имя и фамилию получателя")
    limiter.hit(buyer.id)
    point = next((x for x in _ask(p.points, city) if x.code == code and x.gives_parcels), None)
    if point is None:
        raise HTTPException(422, "Выберите пункт из списка")
    cost = _ask(p.quote, _home(r), city, 1000).cost
    with SessionLocal.begin() as s:
        r = _load(s, order_id, buyer, lock=True)
        if r.status not in ("awaiting", "paid") or r.delivery_uid:
            raise HTTPException(409, "Посылка уже оформлена, пункт выдачи не поменять")
        r.point_code, r.point_city, r.point_address = point.code, city, point.address[:200]
        r.recipient_name, r.delivery_cost = name, cost
        seller, title, paid = r.seller_id, r.title, r.status == "paid"
    repo.audit(buyer.id, "order.point", "order", order_id, {"город": city, "пункт": code})
    if paid:
        _tell(seller, "Покупатель выбрал пункт выдачи", f"«{title}», {city}. Оформите отправку в заказе", order_id)


def send(seller: Account, order_id: str, point: str, weight_kg: float) -> None:
    from .orders import _load, _money, _tell

    p = _company()
    r = _order(order_id, seller)
    if r.seller_id != seller.id:
        raise HTTPException(403, "Отправку оформляет продавец")
    limiter.hit(seller.id)
    home = _home(r)
    if point not in {x.code for x in _ask(p.points, home) if x.takes_parcels}:
        raise HTTPException(422, "Выберите пункт из списка")
    grams = max(100, round(weight_kg * 1000))
    cost = _ask(p.quote, home, r.point_city or home, grams).cost
    # The row stays locked while the company answers: two taps must not make two requests.
    with SessionLocal.begin() as s:
        r = _load(s, order_id, seller, lock=True)
        if r.status != "paid" or not r.point_code:
            raise HTTPException(409, "Покупатель ещё не выбрал пункт выдачи" if r.status == "paid"
                                else "Отправить можно оплаченный заказ")
        if r.delivery_uid:
            raise HTTPException(409, "Посылка уже оформлена")
        buyer = repo.account_by_id(r.buyer_id)
        uid = r.delivery_uid = _ask(p.create, delivery.Parcel(
            order_id=r.id, listing_id=r.listing_id, title=r.title, price=r.amount, weight_g=grams, cost=cost,
            from_point=point, to_point=r.point_code, sender_name=seller.name or "Продавец",
            sender_phone=seller.phone, recipient_name=r.recipient_name,
            recipient_phone=buyer.phone if buyer else r.buyer_phone))
        r.delivery_status, r.delivery_cost = "", cost
        buyer_id, title, company = r.buyer_id, r.title, p.name
    repo.audit(seller.id, "order.parcel", "order", order_id, {"вес, кг": weight_kg, "доставка": cost})
    _tell(buyer_id, "Продавец оформил отправку", f"«{title}». {company}: доставка {_money(cost)}, оплата при получении",
          order_id)
    try:
        _update(order_id, p.state(uid))
    except delivery.DeliveryError:
        pass  # the number comes with the next background pass


def drop(uid: str) -> None:
    """The order is cancelled before the parcel was handed in: the company must not wait for it."""
    p = delivery.provider()
    if uid and p is not None:
        try:
            p.drop(uid)
        except delivery.DeliveryError as exc:
            log.warning("parcel %s was not dropped: %s", uid, exc)


def sync() -> int:
    """Background pass: ask the company about every parcel on its way."""
    p = delivery.provider()
    if p is None:
        return 0
    with SessionLocal() as s:
        rows = s.execute(select(OrderRow.id, OrderRow.delivery_uid).where(
            OrderRow.delivery_uid != "", OrderRow.status.in_(["paid", "shipped"]),
            OrderRow.delivery_status != delivery.DELIVERED)).all()
    for order_id, uid in rows:
        try:
            _update(order_id, p.state(uid))
        except delivery.DeliveryError as exc:
            log.warning("parcel of order %s: %s", order_id, exc)
        except Exception:
            log.exception("parcel of order %s", order_id)
    return len(rows)


def _update(order_id: str, st: delivery.State) -> None:
    from . import disputes, orders

    with SessionLocal.begin() as s:
        r = s.get(OrderRow, order_id, with_for_update=True)
        if r is None or not r.delivery_uid or r.status not in ("paid", "shipped"):
            return
        r.tracking = st.number or r.tracking
        lost = r.status == "shipped" and r.shipped_at is not None and utcnow() - r.shipped_at > LOST
        changed = st.code != r.delivery_status
        if not changed and not lost:
            return
        r.delivery_status = st.code
        handed_in = r.status == "paid" and st.code not in delivery.WAITING | delivery.DEAD
        if st.code in delivery.DEAD:
            r.delivery_uid, r.delivery_status, r.tracking = "", "", ""
        elif handed_in:
            r.recipient_name = ""  # the company has it, we no longer need it
        seller_id, buyer_id, title = r.seller_id, r.buyer_id, r.title
    if st.code in delivery.DEAD:
        orders._tell(seller_id, "Компания доставки не приняла заявку",
                     f"«{title}». {st.name or 'Оформите отправку ещё раз'}", order_id)
        return
    if handed_in:
        orders.ship(repo.account_by_id(seller_id), order_id)
    if changed and st.code == delivery.AT_POINT:
        orders._tell(buyer_id, "Посылка в пункте выдачи", f"«{title}». Возьмите удостоверение личности", order_id)
    elif changed and st.code == delivery.DELIVERED:
        orders._tell(buyer_id, "Проверьте товар и введите код", f"«{title}». Если что-то не так, нажмите «Проблема»",
                     order_id)
    elif st.code == delivery.NOT_DELIVERED or lost:
        disputes.open_dispute(repo.account_by_id(buyer_id), order_id, "not_received",
                              "Открыто автоматически: посылка не получена в пункте выдачи"
                              + (" и возвращается продавцу" if st.code == delivery.NOT_DELIVERED else " за 45 дней"))
