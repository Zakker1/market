"""Paid access to "Покупка", "Обмен" and the bot: 50 ₸ for 24 hours or a month (concept 9, ТЗ 12).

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
         "shop_month": ("Подписка магазина на 30 дней", timedelta(days=30))}


def default_price(plan: str) -> int:
    return {"day": settings.price_day, "month": settings.price_month, "shop_month": settings.price_shop_month}[plan]


def price_of(plan: str) -> int:
    """The admin's price from the panel (ADM-002) if one was set, else the one in settings.

    A new price applies to payments created after the change; ones already created keep their amount."""
    return repo.tariff_prices().get(plan, default_price(plan))


def plans() -> list[dict]:
    return [{"id": p, "name": name, "price": price_of(p), "days": d.days or 1}
            for p, (name, d) in PLANS.items() if price_of(p) > 0]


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
    plan: str = Field(pattern="^(day|month|shop_month)$")
    idempotency_key: str = Field(min_length=8, max_length=64)


def _out(r: PaymentRow, url: str = "") -> PaymentOut:
    return PaymentOut(id=r.id, plan=r.plan, name=PLANS[r.plan][0], amount=r.amount, currency=r.currency,
                      status=r.status, created_at=r.created_at, paid_at=r.paid_at, period_start=r.period_start,
                      period_end=r.period_end, checkout_url=url if r.status == "pending" else "", provider=r.provider,
                      provider_ref=r.provider_ref)


def _event(s, payment_id: str, kind: str, data: dict | None = None) -> None:
    s.add(PaymentEventRow(payment_id=payment_id, kind=kind, data=data or {}))


def create(account: Account, plan: str, key: str) -> PaymentOut:
    if price_of(plan) <= 0:
        raise HTTPException(409, "Этот тариф пока недоступен")
    prov = provider()

    def replay(row: PaymentRow) -> PaymentOut:
        """The same button press sent twice gets the first payment; the same key for another payment is a bug."""
        if row.account_id != account.id:
            raise HTTPException(409, "Повторите оплату")
        if row.plan != plan:
            raise HTTPException(422, "Ключ идемпотентности уже использован для другого платежа")
        return _out(row, prov.checkout_url(row))

    with SessionLocal() as s:
        existing = s.scalar(select(PaymentRow).where(PaymentRow.idempotency_key == key))
        if existing is not None:
            return replay(existing)
    try:
        with SessionLocal.begin() as s:
            row = PaymentRow(id=str(uuid.uuid4()), account_id=account.id, plan=plan, amount=price_of(plan),
                             provider=prov.name, idempotency_key=key)
            s.add(row)
            _event(s, row.id, "created", {"plan": plan, "amount": row.amount})
            s.flush()  # the unique key picks the winner when two retries arrive at once
            return _out(row, prov.checkout_url(row))
    except IntegrityError:
        with SessionLocal() as s:
            existing = s.scalar(select(PaymentRow).where(PaymentRow.idempotency_key == key))
            if existing is None:
                raise
            return replay(existing)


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
            return _out(row)
        row.status, row.paid_at, row.provider_ref = "paid", now, provider_ref
        if row.plan == "shop_month":  # tools for a shop; nothing here changes the search
            from .shops import extend

            row.period_start, row.period_end = extend(s, row.account_id, PLANS[row.plan][1].days)
        else:
            acc = s.get(AccountRow, row.account_id, with_for_update=True)
            start = max(now, acc.access_until) if acc.access_until else now
            row.period_start, row.period_end = start, start + PLANS[row.plan][1]
            acc.access_until = row.period_end
        _event(s, row.id, "paid", {"source": source, "ref": provider_ref, "until": row.period_end.isoformat()})
        out, account_id = _out(row), row.account_id
    notify.notify(account_id, "listing", "Оплата прошла, доступ включён",
                  f"{out.name}, {out.amount} ₸. Действует до {out.period_end:%d.%m.%Y %H:%M} UTC", "/access")
    return out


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


@router.get("/access", response_model=AccessOut)
def get_access(account: Account = Depends(current_account)):
    return AccessOut(paywall=settings.paywall_enabled, active=has_access(account), until=access_until(account.id))


@router.get("", response_model=list[PaymentOut])
def list_payments(account: Account = Depends(current_account)):
    return history(account.id)


@router.post("", response_model=PaymentOut, status_code=201)
def create_payment(body: CreateIn, account: Account = Depends(current_account)):
    return create(account, body.plan, body.idempotency_key)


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
