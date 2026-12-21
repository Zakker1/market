"""Paid features of ТЗ 12: access to "Покупка", "Обмен" and the bot (24 hours or a month), the shop subscription,
seller packages (a higher daily publication limit) and the fee for finally closing a listing without a sale.
Goods are paid only through a safe deal (plan "order", module orders: the money waits for the buyer's receipt
code). Nothing here changes the order of the search results (no boosts, no VIP).

Rules from the documents:
- no auto-renewal: every period is paid by hand; a new period starts where the current one ends;
- access turns on only after the provider confirms the payment (PAY-001);
- one idempotency key = one payment; a repeated confirmation never extends twice;
- every step is written to payment_events.

Providers sit behind `Provider`. "test" is a built-in checkout page for development; real ones
(Kaspi Pay, card acquiring) need a contract and are added as new classes.
"""
from __future__ import annotations

import hashlib
import hmac
import uuid
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ..core import notify, repo
from ..core.config import settings
from ..core.db import AccountRow, PaymentEventRow, PaymentRow, SessionLocal, utcnow
from ..core.models import Account
from .auth import current_account

router = APIRouter(prefix="/payments", tags=["payments"])

PLANS = {"day": ("Доступ на 24 часа", timedelta(hours=24)), "month": ("Доступ на 30 дней", timedelta(days=30)),
         "shop_month": ("Подписка магазина на 30 дней", timedelta(days=30)),
         "pack_s": ("Пакет продавца «Малый» на 30 дней", timedelta(days=30)),
         "pack_l": ("Пакет продавца «Большой» на 30 дней", timedelta(days=30)),
         "close": ("Закрытие объявления", timedelta(0)),
         "close_multi": ("Закрытие мультиобъявления", timedelta(0)),
         "order": ("Оплата товара", timedelta(0))}
KINDS = {"day": "access", "month": "access", "shop_month": "shop", "pack_s": "pack", "pack_l": "pack",
         "close": "close", "close_multi": "close", "order": "order"}
PLAN_RE = "^(" + "|".join(PLANS) + ")$"


def default_price(plan: str) -> int:
    return {"day": settings.price_day, "month": settings.price_month, "shop_month": settings.price_shop_month,
            "pack_s": settings.price_pack_s, "pack_l": settings.price_pack_l, "close": settings.price_close,
            "close_multi": settings.price_close_multi, "order": 0}[plan]


def pack_daily(plan: str) -> int:
    return {"pack_s": settings.pack_s_daily, "pack_l": settings.pack_l_daily}[plan]


def price_of(plan: str) -> int:
    if plan == "order":  # the price of goods comes from the order, never from tariffs
        return 0
    """The admin's price from the panel (ADM-002) if one was set, else the one in settings.

    A new price applies to payments created after the change; ones already created keep their amount."""
    return repo.tariff_prices().get(plan, default_price(plan))


def plans(kinds: tuple[str, ...] = ("access", "shop", "pack")) -> list[dict]:
    """Plans bought from the payments page. A closing fee is paid from the listing itself, so it is not here."""
    prices = repo.tariff_prices()
    out = []
    for p, (name, d) in PLANS.items():
        price = prices.get(p, default_price(p))
        if KINDS[p] in kinds and price > 0:
            out.append({"id": p, "name": name, "price": price, "days": d.days or 1, "kind": KINDS[p],
                        "daily": pack_daily(p) if KINDS[p] == "pack" else None})
    return out


# ---------- closing fee ----------

def closing_plan(listing) -> str | None:
    """The fee plan due before the owner closes (archives) this listing, or None when closing is free.

    Free: «Продано» and closing after it, requests (they end by themselves), drafts and listings never shown,
    a listing whose closing was already paid, and any closing while the admin price is 0."""
    from ..core.models import Direction, ListingStatus

    if listing.direction != Direction.sale or listing.status not in (ListingStatus.active, ListingStatus.reserved):
        return None
    plan = "close_multi" if listing.items else "close"
    if price_of(plan) <= 0:
        return None
    with SessionLocal() as s:
        paid = s.scalar(select(PaymentRow.id).where(PaymentRow.target_id == listing.id, PaymentRow.status == "paid",
                                                    PaymentRow.plan.in_(["close", "close_multi"])).limit(1))
    return None if paid else plan


# ---------- access ----------

def has_access(account: Account | None) -> bool:
    if not settings.paywall_enabled:
        return True
    if account is None:
        return False
    with SessionLocal() as s:
        until = s.get(AccountRow, account.id).access_until
    return until is not None and until > utcnow()


def access_until(account_id: str):
    with SessionLocal() as s:
        return s.get(AccountRow, account_id).access_until


def require_access(account: Account | None, what: str = "этой функции") -> None:
    if not has_access(account):
        raise HTTPException(402, f"Нужен доступ к {what}: {price_of('day')} ₸ за 24 часа")


# ---------- providers ----------

class Provider:
    name = "base"

    def checkout_url(self, payment: PaymentRow) -> str:
        raise NotImplementedError


class TestProvider(Provider):
    """Development checkout: our own page with "Оплатить" and "Отказ". Never enabled in production."""

    name = "test"

    def checkout_url(self, payment: PaymentRow) -> str:
        return f"/pay/test/{payment.id}"


def provider() -> Provider:
    if settings.payment_provider == "test":
        if settings.environment != "development":
            raise HTTPException(503, "Оплата временно недоступна")
        return TestProvider()
    raise HTTPException(503, "Платёжный провайдер не подключён")


def sign(body: bytes) -> str:
    return hmac.new(settings.payment_webhook_secret.encode(), body, hashlib.sha256).hexdigest()


# ---------- payments ----------

class PaymentOut(BaseModel):
    id: str
    plan: str
    name: str
    amount: int
    currency: str
    status: str
    created_at: datetime
    paid_at: datetime | None = None
    period_start: datetime | None = None
    period_end: datetime | None = None
    checkout_url: str = ""
    provider: str = ""
    provider_ref: str = ""
    kind: str = "access"
    listing_id: str | None = None
    order_id: str | None = None  # a payment for goods (kind "order")


class ReceiptOut(BaseModel):
    """PAY-002: a receipt for a paid (or refunded) payment. The fiscal check, where the law needs one, comes from the
    payment provider."""

    payment: PaymentOut
    payer: str
    operator_name: str
    operator_bin: str
    operator_address: str
    provider_label: str


class CreateIn(BaseModel):
    plan: str = Field(pattern=PLAN_RE)
    idempotency_key: str = Field(min_length=8, max_length=64)
    listing_id: str | None = Field(default=None, max_length=16)  # for a closing fee


def _out(r: PaymentRow, url: str = "") -> PaymentOut:
    return PaymentOut(id=r.id, plan=r.plan, name=PLANS[r.plan][0], amount=r.amount, currency=r.currency,
                      status=r.status, created_at=r.created_at, paid_at=r.paid_at, period_start=r.period_start,
                      period_end=r.period_end, checkout_url=url if r.status == "pending" else "", provider=r.provider,
                      provider_ref=r.provider_ref, kind=(kind := KINDS.get(r.plan, "access")),
                      listing_id=None if kind == "order" else r.target_id,
                      order_id=r.target_id if kind == "order" else None)


def _event(s, payment_id: str, kind: str, data: dict | None = None) -> None:
    s.add(PaymentEventRow(payment_id=payment_id, kind=kind, data=data or {}))


def create(account: Account, plan: str, key: str, listing_id: str | None = None) -> PaymentOut:
    if KINDS[plan] == "order":
        raise HTTPException(422, "Товар оплачивается из заказа")
    if KINDS[plan] == "close":
        from .listings import owned

        listing = owned(listing_id or "", account)  # 404 for someone else's listing
        due = closing_plan(listing)
        if due is None:
            raise HTTPException(409, "Это объявление закрывается бесплатно")
        if due != plan:
            raise HTTPException(422, "Для этого объявления другой тариф закрытия")
    else:
        listing_id = None
    if price_of(plan) <= 0:
        raise HTTPException(409, "Этот тариф пока недоступен")
    prov = provider()

    def replay(row: PaymentRow) -> PaymentOut:
        """The same button press sent twice gets the first payment; the same key for another payment is a bug."""
        if row.account_id != account.id:
            raise HTTPException(409, "Повторите оплату")
        if row.plan != plan or row.target_id != listing_id:
            raise HTTPException(422, "Ключ идемпотентности уже использован для другого платежа")
        return _out(row, prov.checkout_url(row))

    with SessionLocal() as s:
        existing = s.scalar(select(PaymentRow).where(PaymentRow.idempotency_key == key))
        if existing is not None:
            return replay(existing)
        if listing_id:  # one closing is paid once: a second press while the first payment waits gets the same one
            waiting = s.scalar(select(PaymentRow).where(PaymentRow.target_id == listing_id,
                                                        PaymentRow.status == "pending",
                                                        PaymentRow.plan.in_(["close", "close_multi"]),
                                                        PaymentRow.account_id == account.id).limit(1))
            if waiting is not None:
                return _out(waiting, prov.checkout_url(waiting))
    try:
        with SessionLocal.begin() as s:
            row = PaymentRow(id=str(uuid.uuid4()), account_id=account.id, plan=plan, amount=price_of(plan),
                             provider=prov.name, idempotency_key=key, target_id=listing_id)
            s.add(row)
            _event(s, row.id, "created", {"plan": plan, "amount": row.amount, "listing": listing_id})
            s.flush()  # the unique key picks the winner when two retries arrive at once
            return _out(row, prov.checkout_url(row))
    except IntegrityError:
        with SessionLocal() as s:
            existing = s.scalar(select(PaymentRow).where(PaymentRow.idempotency_key == key))
            if existing is None:
                raise
            return replay(existing)


def create_for_order(account_id: str, order_id: str, amount: int) -> PaymentOut:
    """A payment for goods: one per order while it waits; a repeated press gets the same checkout."""
    prov = provider()
    with SessionLocal.begin() as s:
        waiting = s.scalar(select(PaymentRow).where(PaymentRow.target_id == order_id, PaymentRow.plan == "order",
                                                    PaymentRow.status.in_(["pending", "paid"])).limit(1))
        if waiting is not None and waiting.status == "pending" and (waiting.amount != amount
                                                                    or waiting.account_id != account_id):
            # the order's sum changed (a new price) or another person pays it: the old checkout must not be
            # payable any more, or the order would be closed with a sum that is not the order's
            waiting.status = "failed"
            _event(s, waiting.id, "failed", {"source": "replaced", "amount": waiting.amount, "new": amount})
            waiting = None
        if waiting is not None:
            return _out(waiting, prov.checkout_url(waiting))
        row = PaymentRow(id=str(uuid.uuid4()), account_id=account_id, plan="order", amount=amount,
                         provider=prov.name, idempotency_key=f"order-{order_id}-{uuid.uuid4().hex[:8]}",
                         target_id=order_id)
        s.add(row)
        _event(s, row.id, "created", {"plan": "order", "amount": amount, "order": order_id})
        s.flush()
        return _out(row, prov.checkout_url(row))


def void_pending(order_id: str, reason: str) -> None:
    """The order was cancelled before payment: its waiting checkout is closed, so it cannot be paid afterwards."""
    with SessionLocal.begin() as s:
        rows = s.scalars(select(PaymentRow).where(PaymentRow.target_id == order_id, PaymentRow.plan == "order",
                                                  PaymentRow.status == "pending").with_for_update()).all()
        for row in rows:
            row.status = "failed"
            _event(s, row.id, "failed", {"source": "order", "reason": reason})


def refund(payment_id: str, reason: str, amount: int | None = None) -> None:
    """Return a paid order payment (cancelled order, or a dispute decision). The provider's refund call goes here.

    `amount` below the payment is a partial refund (dispute «partial»): the payment stays paid, the event keeps
    the sum."""
    with SessionLocal.begin() as s:
        row = s.get(PaymentRow, payment_id, with_for_update=True)
        if row is None or row.status != "paid":
            return
        if amount is not None and 0 < amount < row.amount:
            _event(s, row.id, "partial_refund", {"reason": reason, "amount": amount})
            return
        row.status = "refunded"
        _event(s, row.id, "refunded", {"reason": reason})
        who, total = row.account_id, row.amount
    repo.audit(who, "payment.refund", "payment", payment_id, {"сумма": total, "причина": reason})


def confirm(payment_id: str, ok: bool, provider_ref: str = "", source: str = "webhook") -> PaymentOut:
    """Apply the provider's answer. Safe to call many times: only the first answer counts."""
    with SessionLocal.begin() as s:
        row = s.get(PaymentRow, payment_id, with_for_update=True)
        if row is None:
            raise HTTPException(404, "Платёж не найден")
        if row.status != "pending":
            _event(s, row.id, "duplicate", {"ok": ok, "source": source})
            return _out(row)
        now = utcnow()
        if not ok:
            row.status = "failed"
            _event(s, row.id, "failed", {"source": source, "ref": provider_ref})
        else:
            _apply_paid(s, row, now, provider_ref, source)
        out, account_id = _out(row), row.account_id
    # the journal is written after the commit: on SQLite a second writer inside this transaction would wait forever
    repo.audit(account_id, "payment.paid" if ok else "payment.failed", "payment", payment_id,
               {"сумма": out.amount, "что": out.name})
    if not ok:
        return out
    if out.kind == "close":
        _close_paid(out, account_id)
        return out
    if out.kind == "order":
        from . import orders

        orders.on_paid(out.order_id or "", out.id, out.amount)
        return out
    title = "Оплата прошла, пакет включён" if out.kind == "pack" else "Оплата прошла, доступ включён"
    notify.notify(account_id, "listing", title,
                  f"{out.name}, {out.amount} ₸. Действует до {out.period_end:%d.%m.%Y %H:%M} UTC", "/access")
    return out


def _apply_paid(s, row: PaymentRow, now, provider_ref: str, source: str) -> None:
    row.status, row.paid_at, row.provider_ref = "paid", now, provider_ref
    kind = KINDS[row.plan]
    if row.plan == "shop_month":  # tools for a shop; nothing here changes the search
        from .shops import extend

        row.period_start, row.period_end = extend(s, row.account_id, PLANS[row.plan][1].days)
    elif kind == "pack":  # only the daily publication limit; search, moderation and badges stay as they are
        acc = s.get(AccountRow, row.account_id, with_for_update=True)
        daily = pack_daily(row.plan)
        same = acc.package_until and acc.package_until > now and acc.package_daily == daily
        start = acc.package_until if same else now  # another size starts now and replaces the current one
        row.period_start, row.period_end = start, start + PLANS[row.plan][1]
        acc.package_daily, acc.package_until = daily, row.period_end
    elif kind in ("close", "order"):
        row.period_start = row.period_end = now
    else:
        acc = s.get(AccountRow, row.account_id, with_for_update=True)
        start = max(now, acc.access_until) if acc.access_until else now
        row.period_start, row.period_end = start, start + PLANS[row.plan][1]
        acc.access_until = row.period_end
    _event(s, row.id, "paid", {"source": source, "ref": provider_ref, "until": row.period_end.isoformat()})


def _close_paid(out: PaymentOut, account_id: str) -> None:
    """The fee is paid: close the listing now. If it was changed meanwhile (sold, say), the paid closing stays
    on record and the next «В архив» is free."""
    from ..core.models import ListingStatus
    from .listings import change_status

    listing = repo.listing_by_id(out.listing_id or "")
    if listing and listing.owner_id == account_id and listing.status != ListingStatus.archived:
        try:
            change_status(listing, ListingStatus.archived, account_id)
        except HTTPException:
            pass
    notify.notify(account_id, "listing", "Оплата прошла, объявление закрыто", f"{out.name}, {out.amount} ₸",
                  f"/listing/{out.listing_id}")


def history(account_id: str) -> list[PaymentOut]:
    with SessionLocal() as s:
        rows = s.scalars(select(PaymentRow).where(PaymentRow.account_id == account_id)
                         .order_by(PaymentRow.created_at.desc()).limit(100)).all()
        prov = settings.payment_provider
        return [_out(r, f"/pay/test/{r.id}" if prov == "test" else "") for r in rows]


def payment_of(payment_id: str, account_id: str) -> PaymentOut:
    with SessionLocal() as s:
        row = s.get(PaymentRow, payment_id)
        if row is None or row.account_id != account_id:
            raise HTTPException(404, "Платёж не найден")
        return _out(row, f"/pay/test/{row.id}")


PROVIDER_LABELS = {"test": "Тестовая оплата", "kaspi": "Kaspi Pay", "card": "Банковская карта"}


def receipt(payment_id: str, account: Account) -> ReceiptOut:
    out = payment_of(payment_id, account.id)
    if out.status not in ("paid", "refunded"):
        raise HTTPException(409, "Квитанция появится после оплаты")
    phone = account.phone
    payer = f"{phone[:5]} ••• •• {phone[-2:]}" if len(phone) > 8 else phone
    return ReceiptOut(payment=out, payer=(account.name + ", " if account.name else "") + payer,
                      operator_name=settings.operator_name, operator_bin=settings.operator_bin,
                      operator_address=settings.operator_address,
                      provider_label=PROVIDER_LABELS.get(out.provider, out.provider))


# ---------- API ----------

@router.get("/plans")
def get_plans():
    return {"paywall": settings.paywall_enabled, "plans": plans()}


class AccessOut(BaseModel):
    paywall: bool
    active: bool
    until: datetime | None = None
    package_daily: int | None = None  # the active seller package's daily limit
    package_until: datetime | None = None


def package_of(account_id: str) -> tuple[int | None, datetime | None]:
    with SessionLocal() as s:
        acc = s.get(AccountRow, account_id)
        if acc and acc.package_until and acc.package_until > utcnow():
            return acc.package_daily, acc.package_until
    return None, None


@router.get("/access", response_model=AccessOut)
def get_access(account: Account = Depends(current_account)):
    daily, until = package_of(account.id)
    return AccessOut(paywall=settings.paywall_enabled, active=has_access(account), until=access_until(account.id),
                     package_daily=daily, package_until=until)


@router.get("/closing/{listing_id}")
def get_closing(listing_id: str, account: Account = Depends(current_account)):
    """What closing this listing costs: plan and price, or free. «Продано» is always free."""
    from .listings import owned

    plan = closing_plan(owned(listing_id, account))
    return {"plan": plan, "price": price_of(plan) if plan else 0}


@router.get("", response_model=list[PaymentOut])
def list_payments(account: Account = Depends(current_account)):
    return history(account.id)


@router.post("", response_model=PaymentOut, status_code=201)
def create_payment(body: CreateIn, account: Account = Depends(current_account)):
    return create(account, body.plan, body.idempotency_key, body.listing_id)


class WebhookIn(BaseModel):
    payment_id: str
    status: str = Field(pattern="^(paid|failed)$")
    provider_ref: str = ""


@router.get("/{payment_id}/receipt", response_model=ReceiptOut)
def get_receipt(payment_id: str, account: Account = Depends(current_account)):
    """PAY-002: receipt of a paid payment; 409 while the payment is not paid yet."""
    return receipt(payment_id, account)


@router.post("/webhook/{provider_name}")
async def webhook(provider_name: str, request: Request, x_signature: str = Header(default="")):
    """Provider callback. The body must be signed with the shared secret (HMAC-SHA256, hex)."""
    raw = await request.body()
    if not hmac.compare_digest(sign(raw), x_signature):
        raise HTTPException(401, "Неверная подпись")
    body = WebhookIn.model_validate_json(raw)
    with SessionLocal() as s:
        row = s.get(PaymentRow, body.payment_id)
        if row is None or row.provider != provider_name:
            raise HTTPException(404, "Платёж не найден")
    out = confirm(body.payment_id, body.status == "paid", body.provider_ref, source=f"webhook:{provider_name}")
    return {"ok": True, "status": out.status}


class TestAnswerIn(BaseModel):
    answer: str = Field(pattern="^(pay|fail)$")


@router.post("/{payment_id}/test-answer", response_model=PaymentOut)
def test_answer(payment_id: str, body: TestAnswerIn, account: Account = Depends(current_account)):
    """The built-in test checkout for the app (development only; real providers answer by webhook)."""
    if settings.payment_provider != "test" or settings.environment != "development":
        raise HTTPException(404, "Не найдено")
    payment_of(payment_id, account.id)
    return confirm(payment_id, body.answer == "pay", f"test-{payment_id[:8]}", source="test-app")
